import inspect
import logging
import re
import warnings
from collections.abc import Iterator, Mapping
from types import TracebackType
from typing import IO, Any, TypeVar
from urllib.parse import urlparse, urlunparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from rspace_client.exceptions import (
    ApiError,
    AuthenticationError,
    NoSuchLinkRel,
    RSpaceConnectionError,
    RSpaceError,  # noqa: F401  re-exported: importable from here since 2.7.4
)

logger = logging.getLogger("rspace_client")

DEFAULT_TIMEOUT = (3.05, 30)  # (connect, read) seconds
DEFAULT_MAX_RETRIES = 3
DEFAULT_BACKOFF_FACTOR = 0.5
RETRY_STATUSES = (429, 500, 502, 503, 504)
REDIRECT_STATUSES = (301, 302, 303, 307, 308)

_ClientT = TypeVar("_ClientT", bound="ClientBase")


class _ReadForwarder:
    """
    Gives requests a file object it recognises. Since requests 2.34, a multipart file part
    must define ``read`` on its class: on Python 3.12+ the check skips ``__getattr__``, so
    a wrapper that forwards ``read`` dynamically (Galaxy's ``FakedNameIO``, which Galaxy's
    RSpace file source passes to ``ELNClient.upload_file``) is refused with a TypeError.
    """

    def __init__(self, file: Any) -> None:
        self._file = file
        self.name = getattr(file, "name", None)  # requests names the part after it

    def read(self, *args: Any) -> Any:
        return self._file.read(*args)


def _readable_part(part: Any) -> Any:
    """A multipart file part, with a file object that only reads dynamically wrapped."""
    if isinstance(part, (tuple, list)) and len(part) >= 2:
        return (part[0], _readable_part(part[1])) + tuple(part[2:])
    if (
        not isinstance(part, (str, bytes, bytearray))
        and inspect.getattr_static(part, "read", None) is None
        and callable(getattr(part, "read", None))
    ):
        return _ReadForwarder(part)
    return part


class _RSpaceRetry(Retry):
    """
    Retry policy that additionally retries POST requests, but only on
    statuses where the server rejected the request before processing it
    (rate limiting / unavailable), so a replay cannot create duplicates.
    """

    POST_RETRYABLE_STATUSES = frozenset({429, 503})

    def is_retry(
        self, method: str, status_code: int, has_retry_after: bool = False
    ) -> bool:
        if method and method.upper() == "POST":
            return status_code in self.POST_RETRYABLE_STATUSES
        return super().is_retry(method, status_code, has_retry_after)


def _warn_renamed(old: str, new: str) -> None:
    """Warn that `old` is a deprecated name for `new`, pointing at the caller's line."""
    warnings.warn(
        f"{old} is deprecated; use {new}. It will be removed in rspace-client 3.0",
        DeprecationWarning,
        stacklevel=3,
    )


class Pagination:
    """
    For setting page size, number and orderby/ sort fields of listings
    """

    def __init__(
        self,
        page_number: int = 0,
        page_size: int = 10,
        order_by: str | None = None,
        sort_order: str = "asc",
    ) -> None:
        self.data: dict[str, Any] = {
            "pageNumber": page_number,
            "pageSize": page_size,
        }
        if order_by is not None:
            self.data["orderBy"] = f"{order_by} {sort_order}"


class ClientBase:
    """Base class of common methods for all API clients"""

    def __init__(
        self,
        rspace_url: str,
        api_key: str,
        timeout: float | tuple[float, float] | None = DEFAULT_TIMEOUT,
        max_retries: int = DEFAULT_MAX_RETRIES,
        backoff_factor: float = DEFAULT_BACKOFF_FACTOR,
    ) -> None:
        """
        Initializes RSpace client.
        :param api_key: RSpace API key of a user can be found on 'My Profile' page
        :param timeout: seconds to wait for the server, either a single number
            or a (connect, read) tuple, applied to every request
        :param max_retries: how many times to retry a request that failed with
            a retryable status (429/5xx) or a connection error. Set to 0 to
            disable retries.
        :param backoff_factor: multiplier for exponential backoff between
            retries; the Retry-After header is honored when the server sends it
        """
        self.rspace_url = rspace_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self._session = self._build_session(max_retries, backoff_factor)

    def _get_api_url(self) -> str:
        """Implemented by each API-specific subclass (ELNClient, InventoryClient)."""
        raise NotImplementedError

    def _build_session(
        self, max_retries: int, backoff_factor: float
    ) -> requests.Session:
        session = requests.Session()
        retry = _RSpaceRetry(
            total=max_retries,
            backoff_factor=backoff_factor,
            status_forcelist=RETRY_STATUSES,
            allowed_methods=("GET", "PUT", "DELETE"),
            respect_retry_after_header=True,
            # once retries are exhausted, return the last response so it is
            # mapped to ApiError as usual instead of raising RetryError
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry)
        session.mount("https://", adapter)
        session.mount("http://", adapter)
        session.headers["apiKey"] = self.api_key
        return session

    def close(self) -> None:
        """
        Closes the underlying HTTP session and its pooled connections.
        """
        self._session.close()

    def __enter__(self: _ClientT) -> _ClientT:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    @staticmethod
    def _is_absolute_url(url: str) -> bool:
        return url.startswith("http://") or url.startswith("https://")

    def _rebase_url(self, url: str) -> str:
        """
        Point an absolute URL at the server this client was configured with.

        RSpace builds the ``_links`` in its responses from its own configured base URL, which
        is not necessarily the address the client used: behind a reverse proxy, in a container,
        or through a port-forward the advertised host is unreachable. Following such a link
        verbatim fails with a connection error, so keep the path and query and substitute our
        own scheme and host.

        Either side may also sit under a path prefix (a proxy serving RSpace at ``/rspace``), so
        the part of the path from ``/api/`` on is re-anchored under our own base path, the same
        base every relative request is built from. A link without ``/api/`` keeps its path.
        """
        link = urlparse(url)
        ours = urlparse(self.rspace_url)
        api_at = link.path.find("/api/")
        path = link.path if api_at < 0 else ours.path.rstrip("/") + link.path[api_at:]
        return urlunparse(
            (ours.scheme, ours.netloc, path, link.params, link.query, link.fragment)
        )

    def _get_headers(
        self, content_type: str | None = "application/json"
    ) -> dict[str, str]:
        headers = {"apiKey": self.api_key}
        if content_type is not None:
            headers["Accept"] = content_type
        return headers

    @staticmethod
    def _get_numeric_record_id(global_id: int | str, prefix: str | None = None) -> int:
        """
        Gets numeric part of a global ID.
        :param global_id: global ID (for example, SD123 or FM12) or a plain number
        :param prefix: if given, the only global ID prefix accepted (for example, SD);
            a plain number is still accepted
        :return: numeric record id
        """
        match = re.match(r"([a-zA-Z]{2})?(\d+)$", str(global_id))
        if match is None:
            raise ValueError(f"{global_id} is not a valid global ID")
        found_prefix, number = match.groups()
        if prefix and found_prefix and found_prefix.upper() != prefix:
            raise ValueError(f"{global_id} is not a global ID starting with {prefix}")
        return int(number)

    @staticmethod
    def _get_formated_error_message(json_error: Any) -> str:
        if not isinstance(json_error, dict):
            # a null or non-object error body must not hide the real failure
            json_error = {"message": json_error} if json_error else {}
        message = json_error.get("message") or ""
        errors = json_error.get("errors") or []
        if not isinstance(errors, list):
            errors = [errors]
        return "error message: {}, errors: {}".format(
            message,
            ", ".join(str(e) for e in errors) or "no error list",
        )

    @staticmethod
    def _responseContainsJson(response: requests.Response) -> bool:
        return (
            "Content-Type" in response.headers
            and "application/json" in response.headers["Content-Type"]
        )

    @staticmethod
    def _get_error_detail(response: requests.Response) -> str:
        """
        Builds an error description from a response body, tolerating bodies
        whose Content-Type claims JSON but do not parse.
        """
        if ClientBase._responseContainsJson(response):
            try:
                return ClientBase._get_formated_error_message(response.json())
            except ValueError:
                pass
        text = response.text or ""
        if text.lstrip()[:15].lower().startswith(("<!doctype html", "<html")):
            # RSpace answers some failures (a download of a file that does not exist, say)
            # with its whole web error page, scripts and all. Keep what a person can read:
            # a proxy's short page as it is, otherwise the page title.
            visible = re.sub(r"<(script|style)\b.*?</\1>", " ", text, flags=re.I | re.S)
            visible = " ".join(re.sub(r"<[^>]+>", " ", visible).split())
            if len(visible) <= 200:
                return "error message: {}".format(visible or "an empty HTML page")
            found = re.search(r"<title[^>]*>(.*?)</title>", text, re.I | re.S)
            title = " ".join(found.group(1).split()) if found else ""
            return (
                "error message: the server answered with an HTML error page{}".format(
                    f" ({title})" if title else ""
                )
            )
        return f"error message: {text}"

    @staticmethod
    def _check_status(response: requests.Response) -> None:
        """
        Raises AuthenticationError on 401 and ApiError on any other HTTP
        error status; returns None for successful responses.
        """
        if response.status_code == 401:
            raise AuthenticationError(
                f"Error code: 401, {ClientBase._get_error_detail(response)}"
            )
        if response.status_code in REDIRECT_STATUSES:
            # Redirects are never followed: requests keeps custom headers such as apiKey
            # across a redirect to another host, which would hand the key to that host.
            raise ApiError(
                "Error code: {}, the server redirected to {!r}; rspace-client does not follow "
                "redirects, so point the client at the final RSpace URL".format(
                    response.status_code, response.headers.get("Location")
                ),
                response_status_code=response.status_code,
                response=response,
            )

        try:
            response.raise_for_status()
        except requests.HTTPError as e:
            raise ApiError(
                f"Error code: {response.status_code}, {ClientBase._get_error_detail(response)}",
                response_status_code=response.status_code,
                response=response,
            ) from e

    @staticmethod
    def _handle_response(response: requests.Response) -> Any:
        ClientBase._check_status(response)

        if ClientBase._responseContainsJson(response):
            return response.json()
        elif response.text:
            return response.text
        else:
            return response

    def delete_resource(self, path: str, resource_id: int | str) -> Any:
        """
        Deletes one resource: sends DELETE to /<path>/<numeric id>.
        :param path: the collection, for example "documents" or "/forms"
        :param resource_id: numeric ID or global ID
        """
        numeric_id = self._get_numeric_record_id(resource_id)
        return self.retrieve_api_results(
            "/{}/{}".format(
                path.strip("/"), numeric_id
            ),  # tolerate callers passing "/documents"
            content_type=None,
            request_type="DELETE",
        )

    def doDelete(self, path: str, resource_id: int | str) -> Any:
        """Deprecated: use delete_resource(). Will be removed in 3.0."""
        _warn_renamed("doDelete()", "delete_resource()")
        return self.delete_resource(path, resource_id)

    def retrieve_api_results(
        self,
        endpoint: str,
        params: Any = None,
        content_type: str | None = "application/json",
        request_type: str = "GET",
    ) -> Any:
        """
        Makes the requested API call and returns either an exception or a parsed JSON response as a dictionary.
        Authentication header is automatically added. In most cases, a specialised method can be used instead.
        :endpoint url: API endpoint
        :param request_type: 'GET', 'POST', 'PUT', 'DELETE'
        :param params: arguments to be added to the API request
        :param content_type: content type
        :return: parsed JSON response as a dictionary
        """
        url = (
            self._rebase_url(endpoint)
            if self._is_absolute_url(endpoint)
            else self._get_api_url() + endpoint
        )

        headers = self._get_headers(content_type)
        try:
            if request_type == "GET":
                response = self._session.get(
                    url,
                    params=params,
                    headers=headers,
                    timeout=self.timeout,
                    allow_redirects=False,
                )
            elif (
                request_type == "PUT"
                or request_type == "POST"
                or request_type == "DELETE"
            ):
                response = self._session.request(
                    request_type,
                    url,
                    json=params,
                    headers=headers,
                    timeout=self.timeout,
                    allow_redirects=False,
                )
            else:
                raise ValueError(
                    f"Expected GET / PUT / POST / DELETE request type, received {request_type} instead"
                )

            return self._handle_response(response)
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as e:
            raise RSpaceConnectionError(e) from e

    def _post_multipart(
        self,
        endpoint: str,
        files: Mapping[str, Any] | None = None,
        data: Mapping[str, Any] | None = None,
    ) -> Any:
        """
        POSTs a multipart/form-data request (typically a file upload) through
        the shared session, so timeout, retries and error handling behave the
        same as for JSON API calls.
        :param endpoint: full URL or path relative to the API root
        :param files: dict of multipart file parts, passed to requests
        :param data: dict of additional form fields
        :return: parsed response, as for retrieve_api_results
        """
        url = endpoint
        if not self._is_absolute_url(endpoint):
            url = self._get_api_url() + endpoint
        if files:
            files = {key: _readable_part(part) for key, part in files.items()}
        try:
            response = self._session.post(
                url,
                files=files,
                data=data,
                headers=self._get_headers(),
                timeout=self.timeout,
                allow_redirects=False,
            )
            return self._handle_response(response)
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as e:
            raise RSpaceConnectionError(e) from e

    def _get_raw_response(
        self, url: str, params: Any = None, accept: str = "application/octet-stream"
    ) -> requests.Response:
        """
        GETs a URL through the shared session and returns the raw response,
        for binary content such as images. Raises AuthenticationError or
        ApiError on HTTP error statuses, like retrieve_api_results.
        """
        try:
            response = self._session.get(
                url,
                params=params,
                headers={"apiKey": self.api_key, "Accept": accept},
                timeout=self.timeout,
                allow_redirects=False,
            )
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as e:
            raise RSpaceConnectionError(e) from e
        self._check_status(response)
        return response

    @staticmethod
    def _get_links(response: Mapping[str, Any]) -> list[dict[str, Any]]:
        """
        Finds links part of the response. Most responses contain links section with URLs that might be useful to query
        for further information.
        :param response: response from the API server
        :return: links section of the response
        """
        try:
            return response["_links"]
        except KeyError:
            raise NoSuchLinkRel("There are no links!") from None

    def get_link_contents(self, response: Mapping[str, Any], link_rel: str) -> Any:
        """
        Finds a link with rel attribute equal to link_rel and retrieves its contents.
        :param response: response from the API server
        :param link_rel: rel attribute value to look for
        :return: parsed response from the found URL
        """
        return self.retrieve_api_results(self.get_link(response, link_rel))

    def get_link(self, response: Mapping[str, Any], link_rel: str) -> str:
        """
        Finds a link with rel attribute equal to link_rel.
        :param response: response from the API server.
        :param link_rel: rel attribute value to look for
        :return: string URL
        """
        for link in self._get_links(response):
            if link["rel"] == link_rel:
                return link["link"]
        raise NoSuchLinkRel(
            'Requested link rel "{}", available rel(s): {}'.format(
                link_rel, (", ".join(x["rel"] for x in self._get_links(response)))
            )
        )

    def download_link_to_file(
        self, url: str, filename: str | IO[bytes], chunk_size: int = 8192
    ) -> None:
        """
        Downloads a file from the API server, streaming it to disk in chunks
        so large files are not buffered in memory.
        :param url: URL of the file to be downloaded
        :param filename: file path to save the file to or an already opened file object
        :param chunk_size: size of the chunks to download at a time, default is 8192
        """
        url = self._rebase_url(url) if self._is_absolute_url(url) else url
        headers = {"apiKey": self.api_key, "Accept": "application/octet-stream"}
        try:
            with self._session.get(
                url,
                headers=headers,
                stream=True,
                timeout=self.timeout,
                allow_redirects=False,
            ) as response:
                self._check_status(response)
                if isinstance(filename, str):
                    with open(filename, "wb") as fd:
                        for chunk in response.iter_content(chunk_size=chunk_size):
                            fd.write(chunk)
                else:
                    for chunk in response.iter_content(chunk_size=chunk_size):
                        filename.write(chunk)
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as e:
            raise RSpaceConnectionError(e) from e

    def link_exists(self, response: Mapping[str, Any], link_rel: str) -> bool:
        """
        Checks whether there is a link with rel attribute equal to link_rel in the links section of the response.
        :param response: response from the API server
        :param link_rel: rel attribute value to look for
        :return: True, if the link exists
        """
        return link_rel in [x["rel"] for x in self._get_links(response)]

    def serr(self, msg: str) -> None:
        """
        Deprecated: logs a warning through the 'rspace_client' logger instead
        of printing to stderr. Use the logging module directly; this method
        will be removed in 3.0.
        """
        logger.warning(msg)

    def _stream(
        self,
        endpoint: str,
        pagination: Pagination | None = None,
    ) -> Iterator[Any]:
        """
        Yields items, making paginated requests to the server as each page
        is consumed by the calling code.

        Note this method assumes that the name of the collection of items in the
        response matches the endpoint name. For example 'samples' returns a response
        with a dictionary entry 'samples'.
        Parameters
        ----------
        endpoint : str
            An endpoint with a GET request that makes paginated listings
        pagination : Pagination, optional
            The pagination control. The default is Pagination().

        Yields
        ------
        item : A stream of items, depending on the endpoint called
        """
        if pagination is None:
            pagination = Pagination()

        urlStr = f"{self._get_api_url()}/{endpoint}"

        next_link = requests.Request(url=urlStr, params=pagination.data).prepare().url
        while next_link is not None:
            items = self.retrieve_api_results(next_link)
            yield from items[endpoint]
            if self.link_exists(items, "next"):
                next_link = self.get_link(items, "next")
            else:
                next_link = None

    # Deprecated aliases of the module-level classes in rspace_client.exceptions,
    # kept so existing `except ClientBase.ApiError:` code works. Remove in 3.0.
    ConnectionError = RSpaceConnectionError
    AuthenticationError = AuthenticationError
    NoSuchLinkRel = NoSuchLinkRel
    ApiError = ApiError
