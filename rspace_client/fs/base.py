"""
Shared base class for the RSpace fsspec filesystems.

Provides, so that every branch (Gallery, Inventory, Workspace) behaves the same:

* a path style: ``name`` shows a record's own name, ``labelled`` shows ``Name [GID]``
  and ``id`` shows bare global IDs. A segment carrying a global ID resolves under
  every style, in one call; a *bare name* resolves only under ``name``, through
  ``_lookup``, which matches it against the parent's listing;
* a write posture: read-only by default, ``writable=True`` enables uploads and
  folder creation, ``allow_delete=True`` enables removals;
* ``entry`` dicts in fsspec's shape (``name`` is the full path without a leading
  slash, ``type`` is ``file`` or ``directory``, ``size``, ``mtime`` and ``created`` are
  epoch seconds) plus ``globalId``, ``rspace`` (the raw RSpace record) and, where RSpace
  tells us, ``writable``;
* ``ls``/``scandir``, which subclasses feed from a single listing call via ``_children``
  instead of one ``info`` request per child, and which keep the segments in a listing
  unique and self-addressing even when two records share a name (see ``_listing``);
* ``stream_pages``, which turns any paginated RSpace response into a lazy stream of
  records by following its ``next`` links only as far as the consumer reads;
* file I/O: reads buffer the whole file (RSpace serves no byte ranges), writes buffer
  until the file is closed or committed and upload in one request, which is what makes
  fsspec transactions work;
* error mapping: RSpace client exceptions become builtin ``OSError`` subclasses at every
  public method, so ``exists``, ``walk``, ``copy`` and Galaxy behave;
* a ``glob`` that understands the ``<dir>/*<text>*`` pattern Galaxy's search sends, with
  the escaping Galaxy applies, so that a segment carrying ``[GL83]`` can be found.
"""

from __future__ import annotations

import errno
import functools
import io
import os
import re
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import (
    Any,
    BinaryIO,
    Literal,
    NoReturn,
    TypeAlias,
    TypeVar,
    cast,
    overload,
)

from fsspec.spec import AbstractBufferedFile, AbstractFileSystem

from rspace_client.client_base import ClientBase
from rspace_client.exceptions import (
    ApiError,
    AuthenticationError,
    RSpaceConnectionError,
)

from . import paths

#: A local file system path, as ``open`` and ``os.makedirs`` take it.
LocalPath: TypeAlias = str | bytes | os.PathLike[str] | os.PathLike[bytes]

_F = TypeVar("_F", bound=Callable[..., Any])
_C = TypeVar("_C")

# ------------------------------------------------------------------ errors
#
# fsspec callers (``exists``, ``walk``, ``copy``, Galaxy's file source) expect ``OSError``
# subclasses: ``FileNotFoundError`` for a missing path, ``PermissionError`` for a refusal,
# ``FileExistsError`` for a clash. The RSpace clients raise their own exceptions, so every
# public filesystem method translates them at the boundary, once, here.


class RemoteApiError(OSError):
    """An RSpace API refusal that is neither "not found" nor "not allowed": a wrong Gallery
    section (422), a refused link (409), a bad request (400). Carries the server's own
    explanation in ``str()`` and the original exception as ``api_error``."""

    def __init__(self, path: str, exc: Exception) -> None:
        super().__init__(errno.EIO, f"{path!r}: {exc}", path)
        self.api_error = exc
        self.status = getattr(exc, "response_status_code", None)


class ReadOnlyError(PermissionError):
    """A write was refused because of the filesystem's posture, not by the server."""


def os_error_for(exc: Exception, path: str) -> OSError | None:
    """The ``OSError`` that stands for a client exception, or None to re-raise as it is."""
    if getattr(
        exc, "fs_passthrough", False
    ):  # e.g. GallerySectionMismatch: already explained
        return None
    if isinstance(exc, RSpaceConnectionError):
        return ConnectionError(f"{path!r}: {exc}")
    if isinstance(exc, AuthenticationError):
        return PermissionError(errno.EACCES, f"{path!r}: {exc}", path)
    status = getattr(exc, "response_status_code", None)
    if status == 404:
        return FileNotFoundError(errno.ENOENT, f"{path!r}: {exc}", path)
    if status in (401, 403):
        return PermissionError(errno.EACCES, f"{path!r}: {exc}", path)
    if status in (
        502,
        503,
        504,
    ):  # the server or a proxy in front of it is not answering
        return ConnectionError(f"{path!r}: {exc}")
    if isinstance(exc, ApiError):
        # a 500 included: RSpace answers one for a request it understood but could not
        # carry out (an invalid image, say), and the message explains why
        return RemoteApiError(path, exc)
    return None


#: Public methods whose first argument is a path and which may call the server.
_TRANSLATED_METHODS = (
    "ls",
    "scandir",
    "info",
    "cat_file",
    "get_file",
    "put_file",
    "_open",
    "download_fileobj",
    "upload_fileobj",
    "mkdir",
    "makedirs",
    "rmdir",
    "rm_file",
    "link",
    "glob",
    "cp_file",
    "mv",
    "created",
    "modified",
)


_CLIENT_ERRORS = (ApiError, AuthenticationError, RSpaceConnectionError)


def _reraise(exc: Exception, path: str) -> NoReturn:
    translated = os_error_for(exc, path)
    if translated is None:
        raise exc
    raise translated from exc


def _translating_iterator(iterator: Iterator, path: str) -> Iterator:
    try:
        yield from iterator
    except _CLIENT_ERRORS as exc:
        _reraise(exc, path)


def translate_api_errors(method: _F) -> _F:
    """Wrap a filesystem method so RSpace client errors surface as ``OSError``."""
    if getattr(method, "_translates_api_errors", False):
        return method

    @functools.wraps(method)
    def wrapper(self: object, path: object, *args: Any, **kwargs: Any) -> Any:
        try:
            result = method(self, path, *args, **kwargs)
        except _CLIENT_ERRORS as exc:
            _reraise(exc, str(path))
        # a lazy listing fetches further pages while it is consumed; a file handle is
        # iterable too but must be returned as it is
        if isinstance(result, Iterator) and not hasattr(result, "read"):
            return _translating_iterator(result, str(path))
        return result

    wrapper._translates_api_errors = True  # type: ignore[attr-defined]
    return cast(_F, wrapper)


def translate_class(cls: type) -> None:
    """Apply ``translate_api_errors`` to the public methods ``cls`` itself defines."""
    for name in _TRANSLATED_METHODS:
        if name in cls.__dict__:
            setattr(cls, name, translate_api_errors(cls.__dict__[name]))


def writes(method: _F) -> _F:
    """Mark a method that changes the server: it is refused unless ``writable=True``."""

    @functools.wraps(method)
    def wrapper(self: RSpaceFSBase, path: str, *args: Any, **kwargs: Any) -> Any:
        self._require_writable(path)
        return method(self, path, *args, **kwargs)

    return cast(_F, wrapper)


def deletes(method: _F) -> _F:
    """Mark a method that removes something: it is refused unless ``allow_delete=True``."""

    @functools.wraps(method)
    def wrapper(self: RSpaceFSBase, path: str, *args: Any, **kwargs: Any) -> Any:
        self._require_delete(path)
        return method(self, path, *args, **kwargs)

    return cast(_F, wrapper)


# ------------------------------------------------------------------ entries


def to_epoch(value: Any) -> float | None:
    """Convert an RSpace timestamp (ISO-8601 string, or epoch millis/seconds) to epoch seconds."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value) / 1000.0 if value > 1e11 else float(value)
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()


def make_entry(
    segment: str,
    is_dir: bool,
    raw: Mapping | None = None,
    size: int | None = None,
    created: Any = None,
    modified: Any = None,
    writable: bool | None = None,
) -> dict:
    """Build an entry dict. ``segment`` is the entry's own path segment; ``ls`` prefixes the
    parent path later.

    ``writable`` is set only where RSpace tells us something specific (a signed ELN document
    is locked). Left None, the key is absent, which means "unknown" rather than a guess: a
    record shared read-only with you is equally unwritable and looks no different from here.
    """
    entry: dict[str, Any] = {
        "name": segment,
        "type": "directory" if is_dir else "file",
        "size": size,
        # Galaxy and most fsspec consumers read mtime; RSpace files carry no lastModified,
        # so created stands in for it there
        "mtime": to_epoch(modified) if modified is not None else to_epoch(created),
        "created": to_epoch(created),
        "globalId": (raw or {}).get("globalId"),
        "rspace": dict(raw) if raw else {},
    }
    if writable is not None:
        entry["writable"] = writable
    return entry


@dataclass
class Target:
    """What a path addresses, as worked out by a branch's ``_resolve``.

    ``kind`` is the branch's own vocabulary (``record``, ``field``, ``document``, ``file``...),
    ``gid`` the global ID of the addressed record, ``parent_gid`` the record a field or file
    belongs to (an Inventory record, an ELN document), ``field_gid`` the field a file was
    reached through, and ``section`` the Inventory root section the path went through.
    """

    kind: str
    gid: str | None = None
    parent_gid: str | None = None
    field_gid: str | None = None
    section: str | None = None

    # Which fields are set depends on ``kind``, and callers check ``kind`` before reading
    # them. These return the field as ``str`` for those callers, and fail loudly if a branch
    # ever builds a Target without it.
    def require_gid(self) -> str:
        return self._required("gid", self.gid)

    def require_parent_gid(self) -> str:
        return self._required("parent_gid", self.parent_gid)

    def require_field_gid(self) -> str:
        return self._required("field_gid", self.field_gid)

    def require_section(self) -> str:
        return self._required("section", self.section)

    def _required(self, name: str, value: str | None) -> str:
        if value is None:
            raise RuntimeError(f"a {self.kind!r} target has no {name}")
        return value


def client_or_new(
    client: _C | None,
    factory: Callable[[str, str], _C],
    server: str | None,
    api_key: str | None,
    what: str,
) -> _C:
    """The client that was passed in, or a new one from ``server`` and ``api_key``."""
    if client is not None:
        return client
    if not server or not api_key:
        raise ValueError(f"{what} needs server and api_key, or a client")
    return factory(server, api_key)


def stream_pages(client: ClientBase, first_page: Mapping, key: str) -> Iterator[dict]:
    """
    Stream the records of a paginated RSpace response.

    ``first_page`` is the first response, ``key`` the name of the collection inside it
    ("records", "containers", "samples", ...). The next API page is fetched only when the
    consumer reaches it, so a caller that stops after a handful of entries never pays for
    the rest of the listing.
    """
    page = first_page
    followed = set()
    while True:
        if key not in page:
            # a page without its collection is malformed, not empty: _is_empty gates rmdir on this
            raise OSError(errno.EIO, f"RSpace listing page carries no {key!r}")
        yield from page[key]
        # not client.link_exists(): that raises when a page carries no _links at all
        if not any(link.get("rel") == "next" for link in page.get("_links") or []):
            return
        next_link = client.get_link(page, "next")
        if next_link in followed:
            raise OSError(
                errno.EIO, f"RSpace listing 'next' links form a loop: {next_link}"
            )
        followed.add(next_link)
        page = client.get_link_contents(page, "next")


# ------------------------------------------------------------------ files


class RSpaceWriteFile(AbstractBufferedFile):
    """A file opened for writing: everything is buffered and sent in one request when the
    file is closed (autocommit) or when the surrounding transaction commits. RSpace takes
    one multipart body per upload, so there is nothing to send chunk by chunk."""

    def _initiate_upload(self) -> None:
        pass

    def _upload_chunk(self, final: bool = False) -> bool:
        if final and self.autocommit:
            self._send()
        return False  # keep the buffer; one body per upload

    def commit(self) -> None:
        self._send()

    def discard(self) -> None:
        self.buffer = io.BytesIO()

    def _send(self) -> None:
        self.buffer.seek(0)
        self.fs.upload_fileobj(self.path, self.buffer)


class RSpaceFSBase(AbstractFileSystem):
    """Common behaviour for all RSpace filesystems. Subclasses implement the RSpace calls.

    Paths are fsspec paths: no protocol, no leading slash, the root is ``""``.
    """

    #: Instances hold an API key: never keep them in fsspec's process-wide instance cache.
    cachable = False
    root_marker = ""
    #: How many resolved name lookups to remember before starting over. Deep trees browsed
    #: top-down reuse the same handful of entries, so a small bound is plenty.
    NAME_CACHE_LIMIT = 4096
    #: ``Target.kind`` values that are files: listing one raises ``NotADirectoryError``.
    FILE_KINDS: tuple[str, ...] = ()
    #: Field types (lower case) that can hold a file; other fields are not browsable.
    FILE_BEARING_FIELD_TYPES: tuple[str, ...] = ()
    #: False where the RSpace API cannot delete a file (the Gallery): a move is then refused
    #: before anything is copied, since the second half could never happen.
    CAN_DELETE_FILES = True
    #: True where a Gallery file can be attached by reference (``link``) instead of copied.
    CAN_LINK = False

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        # every subclass gets the translation on the methods it defines or overrides, so a new
        # branch cannot forget it
        translate_class(cls)

    def __init__(
        self,
        *,
        writable: bool = False,
        allow_delete: bool = False,
        path_style: str = "name",
        **storage_options: Any,
    ) -> None:
        # fsspec caches directory listings by default and never expires them; this
        # filesystem's own name cache is cleared on every write, so leave listings uncached
        # unless the caller (Galaxy's cache options, say) asks for them
        storage_options.setdefault("use_listings_cache", False)
        super().__init__(**storage_options)
        if path_style not in paths.PATH_STYLES:
            raise ValueError(
                f"path_style must be one of {paths.PATH_STYLES}, got {path_style!r}"
            )
        self.writable = writable
        self.allow_delete = allow_delete
        #: "name" -> segments look like 'Images'; "labelled" -> 'Images [GF12]'; "id" -> 'GF12'.
        #: See paths.py.
        self.path_style = path_style
        #: (parent path, segment) -> global ID, for segments written as a plain name. A name
        #: can only be resolved against its parent's listing, so without this every operation
        #: on a deep path would re-list every directory above it.
        self._name_cache: dict[tuple[str, str], str] = {}

    # ------------------------------------------------------------ paths

    @overload
    @classmethod
    def _strip_protocol(cls, path: list[str]) -> list[str]: ...

    @overload
    @classmethod
    def _strip_protocol(cls, path: str) -> str: ...

    @classmethod
    def _strip_protocol(cls, path: Any) -> str | list[str]:
        if isinstance(path, list):
            return [cls._strip_protocol(p) for p in cast(list[str], path)]
        path = super()._strip_protocol(path)
        return path.strip("/")

    @staticmethod
    def _join(parent: str, segment: str) -> str:
        return f"{parent}/{segment}" if parent else segment

    def _segment(self, name: object, gid: str) -> str:
        """Path segment for a record, in this filesystem's path style."""
        return paths.segment_for(self.path_style, name, gid)

    def _upload_target(self, path: str) -> tuple[str, str]:
        """Split an upload path into the container to put the file in and the name to give
        it: the last segment is the name of the file to create and its parent is the
        container (a Gallery folder, an Inventory record, a document field)."""
        name = paths.last_segment(path)
        if not name or paths.is_root(path):
            raise IsADirectoryError(
                errno.EISDIR, f"{path!r}: a file path is needed to upload to", path
            )
        return self._parent(path), name

    @staticmethod
    def _upload_kwargs(name: str) -> dict:
        """Extra keywords for the client's upload call: the name to store the file under."""
        return {"filename": name}

    # ------------------------------------------------------------ write guard

    def _require_writable(self, path: str) -> None:
        if not self.writable:
            raise ReadOnlyError(
                errno.EROFS,
                f"{path!r}: this filesystem was opened read-only; pass writable=True "
                f"to allow writes",
                str(path),
            )

    def _require_delete(self, path: str) -> None:
        if not self.allow_delete:
            raise ReadOnlyError(
                errno.EROFS,
                f"{path!r}: deletion is disabled; pass allow_delete=True to allow it",
                str(path),
            )

    @property
    def read_only(self) -> bool:
        """Read-only means nothing here can change, so a filesystem that may delete is not
        read-only even when it refuses uploads. The two flags are deliberately separate."""
        return not (self.writable or self.allow_delete)

    # ------------------------------------------------------------ listing

    def scandir(self, path: str) -> Iterator[dict]:
        """Yield an entry per child from a single RSpace listing call, lazily: a section or
        folder with thousands of records is fetched a page at a time as the iterator is
        consumed. ``ls`` is this, collected into a list."""
        path = self._strip_protocol(path)
        return self._listing(path)

    @overload
    def ls(
        self,
        path: str,
        detail: Literal[True] = ...,
        refresh: bool = ...,
        **kwargs: Any,
    ) -> list[dict[str, Any]]: ...

    @overload
    def ls(
        self, path: str, detail: Literal[False], refresh: bool = ..., **kwargs: Any
    ) -> list[str]: ...

    @overload
    def ls(
        self, path: str, detail: bool, refresh: bool = ..., **kwargs: Any
    ) -> list[str] | list[dict[str, Any]]: ...

    def ls(
        self, path: str, detail: bool = True, refresh: bool = False, **kwargs: Any
    ) -> list[str] | list[dict[str, Any]]:
        path = self._strip_protocol(path)
        out = None if refresh else self.dircache.get(path)
        if out is None:
            # the directory is resolved before the list is built, so a bad path fails here
            out = list(self._listing(path))
            if self.dircache.use_listings_cache:
                self.dircache[path] = out
        return out if detail else [entry["name"] for entry in out]

    def _listing(self, path: str, names_only: bool = False) -> Iterator[dict]:
        """``_children`` with full names and the guarantee that no two children share a
        segment and that every segment addresses the record it shows.

        RSpace lets siblings share a name, so under the ``name`` path style a plain listing
        could show the same segment twice, which would make one of the two unreachable. The
        first record to use a name keeps it and every later one gains its global ID before
        the extension (``data [GL112].csv``), which matches how ``_lookup`` resolves a bare
        name. A name that itself parses as an address (``report [GL111].txt``) is given its
        real ID the same way, in ``paths.segment_for``, so that a consumer which stores the
        segment and resolves it later (Galaxy stores URIs) always gets the record it saw.
        The rule needs no lookahead, so listings stay lazy.

        ``names_only`` says the listing is read only to resolve a name or to test for
        emptiness, so branches may skip per-entry extras (the Gallery's size fetches).
        """
        # _children resolves the directory before returning its generator, so that a bad
        # path fails on the call rather than on first iteration; keep that by not making
        # this a generator
        target = self._resolve(path)
        if target.kind in self.FILE_KINDS:
            raise NotADirectoryError(errno.ENOTDIR, f"{path!r} is a file", path)
        return self._named(path, self._children(target, names_only))

    def _named(self, parent: str, children: Iterator[dict]) -> Iterator[dict]:
        """Prefix each child with ``parent``, make segments unique under the ``name`` style
        and remember every (parent, segment) -> global ID, so that one listing resolves all
        of its children for later calls."""
        seen = set()
        for entry in children:
            gid = entry.get("globalId")
            if self.path_style == "name" and entry["name"] in seen and gid:
                entry["name"] = paths.disambiguated_segment(entry["name"], gid)
            seen.add(entry["name"])
            if gid:
                self._remember(parent, entry["name"], gid)
            entry["name"] = self._join(parent, entry["name"])
            yield entry

    def _remember(self, parent: str, segment: str, gid: str) -> None:
        if len(self._name_cache) >= self.NAME_CACHE_LIMIT:
            self._name_cache.clear()
        # both spellings, so a path stored before a document was signed still resolves
        self._name_cache[(parent, segment)] = gid
        self._name_cache[(parent, paths.unmarked(segment))] = gid

    def _resolve(self, path: str) -> Target:
        """What ``path`` addresses. Branches implement it with their own vocabulary."""
        raise NotImplementedError(f"{type(self).__name__} does not implement _resolve")

    def _children(self, target: Target, names_only: bool = False) -> Iterator[dict]:
        """The entries inside a directory target, with segment names, from one listing call
        where possible."""
        raise NotImplementedError(f"{type(self).__name__} does not implement _children")

    def _record(self, gid: str) -> dict:
        """The raw RSpace record that owns fields (an Inventory record, an ELN document)."""
        raise NotImplementedError(f"{type(self).__name__} does not implement _record")

    def _file_fields(self, record: Mapping) -> list[dict]:
        """The record's fields that can hold a file. Other field types are not browsable."""
        return [
            f
            for f in record.get("fields") or []
            if str(f.get("type", "")).lower() in self.FILE_BEARING_FIELD_TYPES
            and f.get("globalId")
        ]

    def _field(
        self, owner_gid: str, field_gid: str, record: Mapping | None = None
    ) -> dict:
        record = record if record is not None else self._record(owner_gid)
        return self._find_field(self._file_fields(record), field_gid, owner_gid)

    def _gids(self, segments: list[str], start: int = 0) -> Iterator[tuple[int, str]]:
        """``(index, global id)`` for each segment from ``start`` on. A segment carrying a
        global ID says what it addresses; a bare name is looked up in its parent's listing."""
        for index in range(start, len(segments)):
            gid, _ = paths.parse_segment(segments[index])
            if gid is None:
                gid = self._lookup("/".join(segments[:index]), segments[index])
            yield index, gid

    def _entry(
        self,
        record: Mapping,
        is_dir: bool,
        gid: str | None = None,
        name: str | None = None,
        **extra: Any,
    ) -> dict:
        """The entry for an RSpace record, named after it in this filesystem's path style."""
        gid = gid or record["globalId"]
        return make_entry(
            self._segment(record.get("name") if name is None else name, gid),
            is_dir,
            raw=record,
            size=record.get("size"),
            created=record.get("created"),
            modified=record.get("lastModified"),
            **extra,
        )

    @staticmethod
    def _find_field(fields: Iterable[dict], field_gid: str, owner: str) -> dict:
        for field in fields:
            if field.get("globalId") == field_gid:
                return field
        raise FileNotFoundError(
            errno.ENOENT, f"no field {field_gid} on {owner}", f"{owner}/{field_gid}"
        )

    def _is_empty(self, path: str) -> bool:
        """True if the directory has no children, without listing all of them."""
        return next(self._listing(path, names_only=True), None) is None

    # ------------------------------------------------------------ resolving a segment

    def _lookup(self, parent: str, segment: str) -> str:
        """Global ID of the child of ``parent`` whose path segment is ``segment``.

        Only needed for a segment written as a plain name: one carrying a global ID says
        what it addresses. Costs one listing of the parent, remembered afterwards; the
        listing records every child it passes, so siblings resolve for free.
        """
        key = (parent, segment)
        if key not in self._name_cache:
            for _ in self._listing(parent, names_only=True):
                if key in self._name_cache:
                    break
            else:
                raise FileNotFoundError(
                    errno.ENOENT,
                    f"{self._join(parent, segment)!r} not found",
                    self._join(parent, segment),
                )
        return self._name_cache[key]

    def _gid_at(self, path: str) -> str:
        """Global ID addressed by the last segment of ``path``, whichever style wrote it."""
        segment = paths.last_segment(path)
        gid, _ = paths.parse_segment(segment)
        return gid if gid is not None else self._lookup(self._parent(path), segment)

    def clear_name_cache(self) -> None:
        """Forget resolved name lookups. Called after every change made through this
        filesystem; call it yourself if records are renamed elsewhere while it is open."""
        self._name_cache.clear()

    def invalidate_cache(self, path: str | None = None) -> None:
        """Drop cached listings (fsspec's) and resolved names (ours).

        fsspec's default does nothing to the listings cache, so a write through this
        filesystem would otherwise leave a cached listing showing the old state. Writes are
        rare next to reads, so everything is dropped rather than just the paths involved.
        """
        super().invalidate_cache(path)
        self.dircache.clear()
        self.clear_name_cache()

    # ------------------------------------------------------------ info

    def info(self, path: str, **kwargs: Any) -> dict:
        path = self._strip_protocol(path)
        entry = self._info_of(path, self._resolve(path))
        entry["name"] = path
        return entry

    def _info_of(self, path: str, target: Target) -> dict:
        """The entry for a resolved path. Branches implement it."""
        raise NotImplementedError(f"{type(self).__name__} does not implement _info_of")

    def _stamp(self, path: str, key: str) -> datetime | None:
        stamp = self.info(path).get(key)
        return (
            datetime.fromtimestamp(stamp, tz=timezone.utc)
            if stamp is not None
            else None
        )

    def created(self, path: str) -> datetime | None:
        return self._stamp(path, "created")

    def modified(self, path: str) -> datetime | None:
        return self._stamp(path, "mtime")

    # ------------------------------------------------------------ search

    #: ``<dir>/*<text>*`` with no other wildcard anywhere (a backslash escape inside the text
    #: is allowed, which is how Galaxy sends a ``[``).
    _GALAXY_SEARCH = re.compile(r"^(?P<dir>[^*?]*?)/?\*(?P<text>[^*?/]+)\*$", re.S)

    def glob(
        self, path: str, maxdepth: int | None = None, **kwargs: Any
    ) -> list[str] | dict[str, dict[str, Any]]:
        """fsspec glob, with one special case: the ``<dir>/*<text>*`` pattern a search box
        sends (Galaxy builds exactly this) is answered by one listing of ``<dir>`` and a
        case-insensitive substring match on the last segment, in listing order. fsspec's
        own glob treats ``[`` as a character class and ignores the backslash Galaxy escapes
        it with, so a segment carrying ``[GL83]`` could never be found that way."""
        path = self._strip_protocol(path)
        # Galaxy wraps a query as ``*<query>*``, so a query that itself starts or ends with a
        # star ("*.csv") arrives as ``**.csv*``, which fsspec refuses because ``**`` only means
        # something as a whole path component. Inside a segment the user meant a single star.
        path = "/".join(
            seg if seg == "**" else re.sub(r"\*{2,}", "*", seg)
            for seg in path.split("/")
        )
        match = self._GALAXY_SEARCH.match(path)
        if match and maxdepth in (None, 1):
            needle = re.sub(r"\\(.)", r"\1", match.group("text")).lower()
            found = {
                entry["name"]: entry
                for entry in self._listing(match.group("dir"))
                if needle in paths.last_segment(entry["name"]).lower()
            }
            return found if kwargs.get("detail") else list(found)
        return super().glob(path, maxdepth=maxdepth, **kwargs)

    # ------------------------------------------------------------ files

    def _file_id(self, path: str) -> str:
        """Numeric id of the file at ``path``; ``IsADirectoryError`` for anything else."""
        target = self._resolve(path)
        if target.kind not in self.FILE_KINDS:
            raise IsADirectoryError(errno.EISDIR, f"{path!r} is a directory", path)
        # A plain name was found in its parent's listing, so the parent holds it. A segment
        # carrying a global ID is taken at its word by _resolve, and would otherwise reach
        # any file the key can read, or a server error for one that does not exist.
        if paths.parse_segment(paths.last_segment(path))[0] is not None:
            self._placed_file(path, target)
        return target.require_gid()[2:]

    def _placed_file(self, path: str, target: Target) -> dict:
        """The record of the file ``target`` as the directory ``path`` reaches it through holds
        it; ``FileNotFoundError`` when that directory does not hold it. Branches implement it."""
        raise NotImplementedError(
            f"{type(self).__name__} does not implement _placed_file"
        )

    def _download(self, file_id: str, file: BinaryIO, chunk_size: int) -> None:
        """The client call that streams file ``file_id`` into ``file``. Branches implement it."""
        raise NotImplementedError(f"{type(self).__name__} does not implement _download")

    def download_fileobj(
        self, path: str, file: BinaryIO, chunk_size: int = 128
    ) -> None:
        """Stream the file at ``path`` into the open binary ``file``."""
        self._download(self._file_id(self._strip_protocol(path)), file, chunk_size)

    def upload_fileobj(self, path: str, file: BinaryIO, **options: Any) -> object:
        """Write the open binary ``file`` to the file at ``path``: the last segment is the name
        to give it and its parent is the container to put it in. Branches implement it."""
        raise NotImplementedError(f"{type(self).__name__} cannot upload")

    def cat_file(
        self,
        path: str,
        start: int | None = None,
        end: int | None = None,
        **kwargs: Any,
    ) -> bytes:
        buffer = io.BytesIO()
        self.download_fileobj(path, buffer)
        data = buffer.getvalue()
        return data[start:end] if (start is not None or end is not None) else data

    def get_file(
        self,
        rpath: str,
        lpath: LocalPath | BinaryIO,
        callback: object = None,
        outfile: object = None,
        **kwargs: Any,
    ) -> None:
        """Download straight into the local file, without the whole-file buffer ``open`` needs."""
        if isinstance(lpath, (str, bytes)) or hasattr(lpath, "__fspath__"):
            rpath = self._strip_protocol(rpath)
            if self._resolve(rpath).kind not in self.FILE_KINDS:
                os.makedirs(lpath, exist_ok=True)
                return
            with open(lpath, "wb") as handle:
                self.download_fileobj(rpath, handle)
        else:
            self.download_fileobj(rpath, lpath)

    def put_file(
        self,
        lpath: LocalPath,
        rpath: str,
        callback: object = None,
        mode: str = "overwrite",
        **kwargs: Any,
    ) -> None:
        """Upload the local file as the RSpace file at ``rpath``."""
        if os.path.isdir(lpath):
            # fsspec's put() hands directories through put_file as well, and relies on the
            # backend to create them before their files arrive
            self.makedirs(rpath, exist_ok=True)
            return
        with open(lpath, "rb") as handle:
            self.upload_fileobj(rpath, handle, **kwargs)

    def _open(
        self,
        path: str,
        mode: str = "rb",
        block_size: int | None = None,
        autocommit: bool = True,
        cache_options: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> BinaryIO:
        """Reads buffer the whole file (RSpace serves no byte ranges). Writes buffer until the
        file is closed, or until the transaction commits, and upload in one request."""
        path = self._strip_protocol(path)
        if mode in ("rb", "r"):
            return io.BytesIO(self.cat_file(path))
        if mode in ("wb", "xb", "w", "x"):
            self._require_writable(path)
            if not paths.last_segment(path):
                raise IsADirectoryError(errno.EISDIR, f"{path!r} is a directory", path)
            if mode.startswith("x") and self.exists(path):
                raise FileExistsError(errno.EEXIST, f"{path!r} exists", path)
            return RSpaceWriteFile(
                self, path, mode="wb", block_size=2**62, autocommit=autocommit
            )
        raise ValueError(f"mode {mode!r} is not supported; use 'rb' or 'wb'")

    # ------------------------------------------------------------ folders (templates)

    @staticmethod
    def _new_folder(path: str) -> tuple[str, str]:
        """``(parent path, folder name)`` for mkdir. 'New [GF1]' creates 'New', as does
        'New'; a bare global ID is refused because it names nothing to create."""
        segment = paths.last_segment(path)
        gid, label = paths.parse_segment(segment)
        if gid is None:
            return RSpaceFSBase._parent(path), segment
        if label is None:
            raise ValueError(f"{path!r}: mkdir takes a folder name, not a global ID")
        return RSpaceFSBase._parent(path), label

    def _create_folder(
        self,
        path: str,
        name: str,
        siblings: Iterable[Mapping],
        create: Callable[[], Mapping],
        folder_prefixes: tuple[str, ...],
        exist_ok: bool,
    ) -> str:
        """Create ``name`` unless a folder of that name is already among ``siblings``. RSpace
        would happily make a second folder with the same name; the filesystem contract says
        to refuse instead (or, with ``exist_ok``, to return the existing one). Returns the
        path of the folder, in this filesystem's path style."""
        parent = self._parent(path)
        for record in siblings:
            if record.get("name") == name and record["globalId"][:2] in folder_prefixes:
                if exist_ok:
                    return self._join(parent, self._segment(name, record["globalId"]))
                raise FileExistsError(errno.EEXIST, f"{path!r} exists", path)
        created = create()
        gid = created.get("globalId") or f"{folder_prefixes[0]}{created['id']}"
        self.invalidate_cache()
        return self._join(parent, self._segment(name, gid))

    def _remove_folder(
        self,
        path: str,
        folder_gid: str | None,
        delete: Callable[[str], Any],
        not_a_folder: Exception,
    ) -> None:
        """Delete the empty folder at ``path``. ``folder_gid`` is its global ID, or None when
        the path is not a removable folder, in which case ``not_a_folder`` is raised."""
        if paths.is_root(path):
            raise PermissionError(errno.EPERM, "the root cannot be removed", path)
        if folder_gid is None:
            raise not_a_folder
        if not self._is_empty(path):
            raise OSError(errno.ENOTEMPTY, f"{path!r} is not empty", path)
        delete(folder_gid[2:])
        self.invalidate_cache()

    # ------------------------------------------------------------ mutations (defaults)

    def mkdir(self, path: str, create_parents: bool = True, **kwargs: Any) -> None:
        raise NotImplementedError(f"{type(self).__name__} cannot create directories")

    def makedirs(self, path: str, exist_ok: bool = False) -> None:
        """Only the last segment is created; RSpace folders are not made in bulk here."""
        path = self._strip_protocol(path)
        if exist_ok and self.exists(path):
            if not self.isdir(path):
                raise FileExistsError(
                    errno.EEXIST, f"{path!r} exists and is not a directory", path
                )
            return
        self.mkdir(path, create_parents=False, exist_ok=exist_ok)

    def rmdir(self, path: str) -> None:
        raise NotImplementedError(f"{type(self).__name__} cannot delete directories")

    def rm_file(self, path: str) -> None:
        raise NotImplementedError(f"{type(self).__name__} cannot delete files")

    def rm(
        self,
        path: str | Iterable[str],
        recursive: bool = False,
        maxdepth: int | None = None,
    ) -> None:
        """Remove files and empty directories. Recursive removal is refused: RSpace records
        are not something a filesystem should delete wholesale."""
        if recursive:
            raise NotImplementedError("recursive removal is not supported on RSpace")
        for one in [path] if isinstance(path, str) else path:
            one = self._strip_protocol(one)
            if self._resolve(one).kind in self.FILE_KINDS:
                self.rm_file(one)
            else:
                self.rmdir(one)

    def link(self, path: str, media_file_gid: str) -> dict:
        """Attach a Gallery file by reference. Only the branches with ``CAN_LINK`` can."""
        raise NotImplementedError(
            f"{path!r}: the Gallery holds the files, it cannot link to them"
        )

    def cp_file(self, path1: str, path2: str, **kwargs: Any) -> None:
        """Copy a file within this filesystem by downloading and uploading it."""
        path1, path2 = self._strip_protocol(path1), self._strip_protocol(path2)
        self._require_writable(path2)
        self.upload_fileobj(path2, io.BytesIO(self.cat_file(path1)))

    def _require_movable(self, path1: str, recursive: bool) -> None:
        """A move is a copy followed by a remove, so check that the remove is allowed
        *before* uploading: otherwise the copy succeeds and the caller is left with an
        error and a duplicate the API may not be able to delete."""
        self._require_delete(path1)
        if not self.CAN_DELETE_FILES:
            raise NotImplementedError(
                f"{path1!r} cannot be moved: the RSpace API cannot delete a Gallery file, so only "
                f"a copy is possible"
            )
        if recursive:
            raise NotImplementedError("recursive move is not supported on RSpace")

    def mv(
        self,
        path1: str,
        path2: str,
        recursive: bool = False,
        maxdepth: int | None = None,
        **kwargs: Any,
    ) -> None:
        self._require_writable(path2)
        self._require_movable(path1, recursive)
        self.cp_file(path1, path2)
        self.rm_file(path1)


# ``__init_subclass__`` only sees subclasses; the methods the base defines itself (``ls``,
# ``info``, ``cat_file``...) are translated here, once, so a branch that inherits them
# unchanged still raises ``OSError`` rather than a client exception.
translate_class(RSpaceFSBase)
