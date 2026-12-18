# Changelog

All notable changes to this project will be documented in this file

## Proposed breaking changes
 - replace naming of classes and methods using 'Workbench' to 'Bench'
 - replace create_sample, create_container long argument lists with new XXXPost objects

## 2.8.0  2026-12-18

Inventory Link fields require RSpace 2.27 or later. Nothing else in this release needs a
newer RSpace server than 2.7.4 did.

- The package is now typed (PEP 561): it ships `py.typed`, so mypy, pyright and IDEs
  check calls against its annotations instead of treating it as `Any`. Every public
  method of `ELNClient`, `InventoryClient` and `rspace_client.fs` has parameter and
  return types, and parameters that default to `None` are typed `X | None`.
  Projects that type-check may see new errors where they pass a wrong type, and
  should no longer need `ignore_missing_imports` for `rspace_client`. Corrected
  return types: `InventoryClient.get_instrument_revisions` returns a dict with
  `revisionsCount` and `revisions`, `add_items_to_list_container` a
  `BulkOperationResult`; the ELN delete methods and `unshareItem` return the
  `requests.Response` they always returned.
- `rspace_client.eln` and `rspace_client.inv` are now regular packages with an
  `__init__.py`, so tools that read the package statically (documentation generators,
  griffe) can find them. Several `ELNClient` docstrings named parameters the methods do
  not have; they now match the signatures.
- snake_case names for the last camelCase methods: `ELNClient.share_documents`
  (parameters `items_to_share`, `group_id`, `shared_folder_id`), `unshare_item`,
  `delete_temp_user`, and `ClientBase.delete_resource`; `list_folder_tree` takes
  `types_to_include`. The old names (`shareDocuments`, `unshareItem`, `deleteTempUser`,
  `doDelete`, `typesToInclude=`) still work and emit a `DeprecationWarning`; they will be
  removed in 3.0.

- New `rspace_client.fs`: RSpace as an [fsspec](https://filesystem-spec.readthedocs.io)
  filesystem. `RSpaceFilesystem` mounts `gallery/`, `inventory/` and `workspace/` (Gallery
  folders and files; Inventory benches, containers, samples, subsamples, templates and
  instruments as folders of their records and attachments, attachment fields as one-file
  folders; ELN folders, notebooks and documents, a document as a folder of its text fields
  and a field as a folder of its linked files). Paths are record names; duplicate names
  and names that read as addresses carry their global ID (`data [GL112].csv`);
  `path_style="labelled"` / `"id"` for stable paths. Read-only by default (`writable=True`,
  `allow_delete=True`). Uploads into Inventory and the Workspace go through the Gallery and
  link; `cp_file` from any Gallery-backed file links instead of copying bytes. Transactions
  defer uploads. `rspace://host` URLs via `fsspec.open`, `fsspec.filesystem("rspace")` and
  `UPath` (registered as an `fsspec.specs` entry point), key from `RSPACE_API_KEY` only. `glob("<dir>/*<text>*")` answers Galaxy's search
  including bracketed names. New dependency `fsspec`. Listings recognise the Gallery root by its `GF`
  id, and refuse a page without its records or a `next` link that loops. A search typed as `*.csv` or
  `data*` works through Galaxy's search box instead of failing on the `**` it produces.
  Linking or copying into an occupied Inventory attachment field is refused like an upload,
  instead of replacing its file. Field edits in the Workspace take a per-document lock and are
  read back and re-applied when another writer overwrote them, so concurrent uploads into one
  field no longer drop links (writers in separate processes can still race; the API has no
  atomic append). A file segment written as a global ID only resolves under the field, record or
  Gallery folder that really holds it, and a missing one is `FileNotFoundError`.
- An error answered with RSpace's HTML error page is reported by the page's title instead of
  the whole page.
- Deprecated `rspace_client.eln.fs.GalleryFilesystem` and
  `rspace_client.inv.attachment_fs.InventoryAttachmentFilesystem` (PyFilesystem2, unmaintained
  upstream). Unchanged in behaviour apart from the fixes below, now emit a `DeprecationWarning`; removal together with
  the `fs` dependency in 3.0, after Galaxy's shipped plugin has moved to `rspace_client.fs`.
- Fix: uploads accept a file object that forwards `read` through `__getattr__`. requests 2.34
  refuses such objects on Python 3.12+, which broke exports from Galaxy 26.1 (it pins requests
  2.34.2) to RSpace through Galaxy's shipped `rspace` file source.
- Fix: `GalleryFilesystem` reports a file's `created` date as `+00:00` instead of RSpace's
  trailing `Z` (the same UTC instant). Galaxy's shipped `rspace` file source parses it with
  `datetime.fromisoformat`, which rejects `Z` before Python 3.11, so on Python 3.10 Galaxy
  failed to list any Gallery folder holding files.
- `rspace_client/tests/galaxy_plugin_contract_test.py` pins what Galaxy's shipped plugin relies
  on; a failure there is a release blocker.
- Tests: the Link-field integration tests always run instead of needing
  `RSPACE_SUPPORTS_LINK_FIELDS=1`; current RSpace releases support Link fields.
- `tools/galaxy/rspace_fsspec_source.py`: the reference Galaxy file source for the new
  filesystem, to be proposed upstream.
- Security: the client never follows an HTTP redirect, since `requests` would carry the
  `apiKey` header to the new host.
- Client-level changes: `_links` URLs are rebased onto the configured base URL, path prefix
  included, so paging and download links work behind a proxy or port-forward; `doDelete` tolerates a leading slash (fixes
  `delete_document`); `upload_file` and `upload_attachment_by_global_id` take an optional
  `filename=`; `list_folder_tree` takes `page_size=`; new `get_workbench_by_id`; Inventory
  CSV import uses the shared session.
- Removed a stray debug print from `InventoryClient.upload_attachment_by_global_id`.
- Added `rspace_client/tests/mock_rspace`, an offline mock of the ELN and Inventory REST
  endpoints the PyFilesystem classes use, shared by the unit suite. Not installed.
- Fixed `rspace_client.eln.fs.GalleryFilesystem` reading only the first page of a folder
  listing: it failed to open (`StopIteration`) when the Gallery folder was not on the first
  page of the Home folder, and `listdir` showed only the newest 20 entries of a Gallery folder.
  Both broke Galaxy's shipped RSpace file source. A missing Gallery now raises `CreateFailed`,
  the Gallery root is matched by its `GF` id as well as its name, and `removedir` refuses a
  malformed listing instead of treating it as empty.
- Fixed `import_tree` importing some hidden files and folders when
  `ignore_hidden_folders=True` (the default): when two hidden entries were next to each
  other in the directory listing, the second was imported.
- Fixed `import_tree` failing with `KeyError` when a folder had the same name as a file
  imported before it (`data/foo.txt` and `data/sub/foo/`): the folder was not created, and
  the import stopped partway.
- Fixed `InventoryClient.get_list_of_materials_for_document` raising `ValueError` when
  given the document as a dict (from `ELNClient.get_document` or `create_document`), as its
  docstring allows. It now raises `ValueError` for another record's id, such as a field
  (`FD123`, or a field dict), instead of asking the server for a document with that number,
  and `TypeError` for a dict with neither `globalId` nor `id`.
- Fixed `InventoryClient.get_list_of_materials_for_field` ignoring a global ID's prefix:
  `SD123` or `GL123` was sent as field 123, so it returned that field's lists with no error,
  or a 404 if there was no such field. It now raises `ValueError` for anything but a field's
  id (`FD123` or a plain number), accepts the field as a dict (from a document's `fields`),
  and raises `TypeError` for a dict with neither `globalId` nor `id`.
  `create_list_of_materials` takes the field the same ways; it used to send `FD123` or a dict
  as is, which the server refused with a 400.
- Fixed `import_tree`'s `path2Id` keying documents by name, which the docstring's "mappings
  of files and folders" never meant. A document named like the folder being imported
  (`import_tree("data")` with `data/data.txt`) replaced that folder's entry, so later files
  were sent to a document and the server refused them with a 401. Files with the same name
  in different folders, and subfolder summaries made at the same time, kept only one entry.
  Documents are now keyed by the path of the file they link (`data/sub/x.txt`), and summary
  documents by their folder's path joined with their name.

  Potentially breaking: code that looks up a document in `path2Id` by its name needs its
  file path instead.
- Fixed `import_tree("data/")` (a trailing slash) failing with `ValueError: Name is a
  required argument` before importing anything: the top folder's name came out empty. The
  top folder is still named as given (a symlinked directory after the link), except that
  `import_tree(".")`, `"./"` and `".."` now use the directory's real name, not `.` or `..`.
  Keys in `path2Id` keep the path as given, without the trailing slash.
- Fixed `inv.SearchFilter`: comparing two filters with `==` raised `AttributeError`, and
  `repr()` raised `KeyError` unless both a deleted-item filter and an owner were set (and
  then quoted the owner twice). Filters with the same settings are now equal, and `repr()`
  shows the constructor call, e.g. `SearchFilter(deleted_item_filter=DeletedItemFilter.EXCLUDE,
  owned_by='user1a')`, or `<SearchFilter data={...}>` when no constructor call would rebuild
  the same filter.
- Fixed classes generated by `sample_builder2.FieldBuilderGenerator.generate_class`:
  - Number fields are now checked when set (a typo meant any value was accepted). They
    take an `int`, `float`, `Decimal`, numpy number, or a string holding a number such
    as `"4.7"`, and post its text unchanged. **Behaviour change:** a value the server
    refuses when the sample is posted now raises `TypeError` when set: `True` or
    `False`, `nan`, infinity, strings such as `"1_000"`, `"1,5"`, `" 4.7 "` or
    `"４.７"` (only ASCII digits), and a leading 0 the server reads as octal but that
    is not, such as `"09"`, `"0128"` or `"07e2"` (`"007"` and `"09.5"` still work).
  - Time fields post `HH:mm`. They posted `9:5` for 09:05, which the server refuses.
  - Date fields set to a `datetime` post `yyyy-MM-dd`. They posted the time as well,
    which the server refuses.
  - A template built by `TemplateBuilder` can be passed straight to `generate_class`: its
    capitalised radio and choice types (`"Radio"`, `"Choice"`) with options under
    `definition` raised `KeyError`. Their docstrings now list the options whatever the case.
  - Reading or deleting a field that was never set raises `AttributeError` (it raised
    `KeyError`, which also broke `hasattr` and `getattr` with a default), and `del` on a
    set field unsets it.
  - Instances no longer share field values, which made a second sample built from the
    same class post the first sample's fields.

- Moved `pyproject.toml` to the standard PEP 621 `[project]` table, built
  with Poetry 2.3 or later. Python 3.14 is now tested and listed as supported.

  Potentially breaking:
  - Python 3.9 is no longer supported. The minimum is now 3.10.

- Added `ruff` for linting and formatting (it replaces `black`), plus
  configuration for `mypy`, `pre-commit` and `pytest-cov`.

- Fixed shared mutable default arguments (`Pagination()`, `tags=[]`,
  `extra_fields=[]`, `TopLevelTargetLocation()`, `item_ids=[]`,
  `typesToInclude=[]`) in several `inv` and `eln` methods. A call that used
  the default could see state left behind by an earlier call. Passing
  `extra_fields=None` to `SamplePost`, `ContainerPost` or `InstrumentPost` now
  sends `"extraFields": []`, the same as leaving it out. It used to leave the
  key out of the request.

- Fixed a search filter carrying over into later calls. The `inv` list and
  stream methods that take a `SearchFilter` (`list_samples`, `stream_samples`,
  `list_instruments`, `list_sample_templates` and others) wrote the filter into
  the `Pagination` they were given, so a later call reusing that `Pagination`
  sent the old filter. They now leave it unchanged.

- Fixed the `ByRow` / `ByColumn` out-of-range error message, which printed the
  literal `{total_columns}, {total_rows}` placeholders and had unbalanced
  parentheses.

- `Workbench.capacity()` returns `sys.maxsize` (unlimited, like
  `ListContainer`). It used to return `None`. On the base `Container` class,
  which `Container.of` never returns, `capacity()` now raises
  `NotImplementedError`.

- `Container.accept_subsamples()` and `accept_containers()` always return a
  `bool`. A `null` `canStoreSamples` or `canStoreContainers` flag now gives
  `False` instead of `None`.

- Fixed `Sample.wherep()` returning a `set` instead of the documented `list`.

  Potentially breaking: code that calls `.add()` on the result, uses set
  operators on it, or compares it with `== {...}` needs updating.

- Fixed `GridContainerPost` sending `cType: "LIST"` instead of `"GRID"`.

  Potentially breaking: the server now creates these as grid containers, not
  list containers.

- Fixed `ListContainer.is_list()` raising `TypeError` when called on an
  instance. The method was missing `self`.

- Fixed the `URL` field validator's error message. It was missing its
  f-string prefix, so it printed the literal placeholders. The validator also
  no longer catches unrelated exceptions with a bare `except`.

- Fixed the error raised when an ELN export job fails. It dropped the
  server's error detail and said only "Export job failed: ". An abandoned
  export job now raises `ApiError` instead of `AttributeError`, and is written
  to the progress log like a failed one. A null or malformed error body, or a
  running job with no `percentComplete`, no longer crashes the export.

- Added a CI lint job that runs `ruff check`, `ruff format --check` and
  `mypy`. Unit tests in CI now report coverage and fail below 70%. ruff also
  checks `tools/`, where the Galaxy files keep Galaxy's 120-character lines.

- Pushing a `v*` tag now builds the package and publishes it to PyPI from a
  GitHub Actions workflow that uses Trusted Publishing. The workflow refuses a
  tag that is not on `main` and runs the lint checks and unit tests first.
  `release.sh` bumps the version with `poetry version`, no longer publishes,
  and only runs on `main` when it is level with `origin/main`.
  The release workflow's actions are pinned to commit SHAs, which Dependabot
  keeps up to date.

- Added Dependabot for pip and GitHub Actions updates. The pre-commit hooks
  run the ruff and mypy pinned in `pyproject.toml`, so they always match CI.

## 2.7.4 2026-08-26

- Added `create_eln_client()` and `create_inventory_client()`, exported from
  `rspace_client`. They take `server` and `api_key` arguments, fall back to
  the `RSPACE_URL` and `RSPACE_API_KEY` environment variables, and pass any
  other keyword arguments (such as `timeout`) to the client. The example
  scripts now use them and read their connection details from those
  variables instead of the command line. This also fixes
  `examples/tree_upload.py`, which failed at startup because it called
  `rspace_client.Client`, a name the package no longer exports. It no longer
  takes the server and API key as positional arguments.
  `examples/download_attachments.py` caught `rspace_client.Client.ApiError`
  for the same reason, and now catches `rspace_client.ApiError`.

  Deprecated: `createELNClient()` and `createInventoryClient()`, which parse
  `sys.argv`, now emit a `DeprecationWarning` and will be removed in 3.0.

- Fixed `notebook_sync` raising `UnboundLocalError` when the notebook name
  could not be calculated. A bare `except:` around the lookup compared the
  name with `None` instead of assigning it.

- Gallery upload routing and section-mismatch handling (PR #56): clearer
  `GallerySectionMismatch` exception, optional `on_mismatch="reroute"`
  policy to auto-reroute uploads into the server-chosen section, `upload()` now
  returns a `Placement` describing where the file landed (including a
  `rerouted` flag), Galaxy compatibility fixes for callers that return `None`,
  and a corrected media-type classifier. See `docs/usage-guide.md` and
  `examples` for usage.

- Added support for importing Inventory CSV files (issue #32 / PR #55): `parse_csv_import_file`,
  `import_csv_files`, `import_samples_csv`, `import_containers_csv` and
  `import_subsamples_csv`, plus a new `ImportRecordType` enum. Supports samples,
  subsamples and LIST containers; Instruments and Instrument Templates cannot be
  imported from CSV. See `examples/import_inventory_csv.py`.

- reliability improvements, more robust error handling, increased test coverage

## 2.7.2 2026-07-13

- Added support for the Inventory "Link" extra-field type (server PR #803 /
  RSDEV-1131): a new `ExtraFieldType.LINK`, a `RelationType` enum of the 40
  DataCite/PIDINST relationship values, and an `InventoryLink` value object.
  `ExtraField` now accepts Link fields, with an `ExtraField.link(...)`
  convenience constructor. `TemplateBuilder`/`InstrumentTemplateBuilder` gain a
  `link()` field with an optional relationship-type whitelist, and the client
  gains `get_link_target_summary()` and `get_referencing_items()`. See
  `examples/inventory_link_field.py`. Requires an RSpace server that supports
  Link fields; integration tests are opt-in via `RSPACE_SUPPORTS_LINK_FIELDS`.

## 2.7.0  2026-07-03

- Added support for Inventory Instruments and Instrument Templates (beta RSpace 2.24
  feature): `create_instrument`, `get_instrument_by_id`, `list_instruments`,
  `delete_instrument`, `restore_instrument`, `transfer_instrument_owner`,
  `update_instrument_to_latest_template_version`, `get_instrument_revisions`,
  `get_instrument_revision`, `create_instrument_template`,
  `get_instrument_template_by_id`, `delete_instrument_template`,
  `list_instrument_templates`, `restore_instrument_template`,
  `transfer_instrument_template_owner`, `set_instrument_template_icon`,
  `get_instrument_template_icon`, `get_instrument_template_version`,
  `update_instrument_template_instruments`, and a new `InstrumentTemplateBuilder`.
  `rename`, `set_image`, `duplicate` and `add_extra_fields` now also work on
  Instruments and Instrument Templates.

## 2.6.0  2025-02-25

- implementing pyfilesystem API methods for browsing RSpace Gallery and RSpace Inventory 

## 2.5.0  2022-06-12

- Deprecated method `download_export()`. Use `export_and_download()` instead.
- ELN: Add optional `progress_log` argument to `export_and_download()`

## 2.4.1  2022-03-19

- ImageContainerPost can take a file object as well as a string path

## 2.4.0  2022-02-18

### Breaking change

- renamed inv.uploadAttachment method to 'upload_attachment'

### Added

 - set_image sets a preview image for a sample,container or subsample
 - add_locations_to_image_container adds new marked locations to an image
 - delete_locations_from_image_container removes marked locations from an image


## 2.3.3  2022-02-11

- Removed print statements from builk_create_sample

## 2.3.2 2022-02-09

### Fixed

- #31 Extra fields ignored in bulk/ sample posts

## 2.3.1 2022-02-09

### Added

- static method Id.is_valid_id() to check if an object can be parsed as an id
- bulk 'createContainer' methods 
- methods 'error_results' and 'success_results' on BulkOperationResult
- methods in Id: is_bench, is_sample
- Classes to  define new Containers: GridContainerPost, ListContainerPost
- Classes to define where new items are placed: ListContainerTargetLocation,
    GridContainerTargetLocation, BenchTargetLocation, TopLevelTargetLocation
- create ImageContainerPost, createInImageContainer,add_items_to_image_container
- create ImageContainer class to wrap dicts of ImageContainers from the server.

### Changed
- BREAKING: altered create_grid_container and create_list_container location arguments

## 2.3.0 2022-02-01
- incorrectly built. Obsolete 

## 2.2.2 2022-02-01

### Added

- Example script 'freezer.py' to set up a -80 freezer for testing
- 'bulk_create_sample' method to create many samples at once.
 
### Fixed
- 'canStoreSamples' flag now set correctly when creating a  grid container

## 2.2.1 2022-01-28

### Fixed

- case-insensitive parsing of sample field types
- enable definition of sample radio field with no selected option
- handle variability in choice/radio field definition

## 2.2.0 2022-01-27

### Added
- Upload directories of files into ELN via import_tree() - #17
- Added str/repr implementations for inventory value objects - #23
- Added eq methods for inventory  value objects - #26

## 2.1.0 2022-01-22

Requires RSpace 1.73 or later

### Added 

- Support for sample templates: create, get/set icon, delete/restore
- Dynamically generated classes from template definitions
- Transfer ownership of samples and templates
- Create samples from a template, and set field content
- export_selection to export specific items
- optionally include revision history in exports

### Changed

- create_sample now accepts sample template ID and an optional list of Fields with values.

### Deprecated

### Removed

### Fixed

### Security
