import datetime
import os
import time
from collections.abc import Iterator, Sequence
from typing import IO, Any

import requests

import rspace_client.eln.filetree_importer as importer
from rspace_client.client_base import ClientBase, Pagination, _warn_renamed
from rspace_client.eln.dcs import DocumentCreationStrategy


class ELNClient(ClientBase):
    """Client for RSpace API v1.
    Most methods return a dictionary with fields described in the API documentation. The documentation can be found at
    https://community.researchspace.com/public/apiDocs (or your own instance's /public/apiDocs).
    For authentication, an API key must be provided. It can be found by logging in and navigating to 'My Profile' page.
    """

    API_VERSION = "v1"

    def _get_api_url(self) -> str:
        """
        Returns an API server URL.
        :return: string URL
        """
        return f"{self.rspace_url}/api/{self.API_VERSION}"

    # Documents methods
    def get_documents(
        self,
        query: str | None = None,
        order_by: str = "lastModified desc",
        page_number: int = 0,
        page_size: int = 20,
    ) -> dict[str, Any]:
        """
        The Documents endpoint returns a paginated list of summary information about Documents in the RSpace workspace.
        These can be individual documents or notebook entries. More information on
        https://community.researchspace.com/public/apiDocs (or your own instance's /public/apiDocs).
        :param (optional) query: Global search for a term, works identically to the simple "All' search in RSpace
        Workspace.
        :param order_by: Sort order for documents.
        :param page_number: For paginated results, this is the number of the page requested, 0 based.
        :param page_size: The maximum number of items to retrieve.
        :return: parsed response as a dictionary
        """
        params = {"orderBy": order_by, "pageSize": page_size, "pageNumber": page_number}
        if query is not None:
            params["query"] = query

        return self.retrieve_api_results("/documents", params)

    def stream_documents(
        self, pagination: Pagination | None = None
    ) -> Iterator[dict[str, Any]]:
        return self._stream("documents", pagination)

    def get_documents_advanced_query(
        self,
        advanced_query: str,
        order_by: str = "lastModified desc",
        page_number: int = 0,
        page_size: int = 20,
    ) -> dict[str, Any]:
        """
        The Documents endpoint returns a paginated list of summary information about Documents in the RSpace workspace.
        These can be individual documents or notebook entries. More information on
        https://community.researchspace.com/public/apiDocs (or your own instance's /public/apiDocs).
        :param advanced_query: JSON representation of a search query. This can be built using AdvancedQueryBuilder.
        :param order_by: Sort order for documents.
        :param page_number: For paginated results, this is the number of the page requested, 0 based.
        :param page_size: The maximum number of items to retrieve.
        :return: parsed response as a dictionary
        """
        params = {
            "advancedQuery": advanced_query,
            "orderBy": order_by,
            "pageSize": page_size,
            "pageNumber": page_number,
        }
        return self.retrieve_api_results("/documents", params)

    def get_document(self, doc_id: int | str) -> dict[str, Any]:
        """
        Gets information about a document. More information on
        https://community.researchspace.com/public/apiDocs (or your own instance's /public/apiDocs).
        :param doc_id: numeric document ID or global ID
        :return: a dictionary that includes: document metadata, field content, metadata about media items belonging to
        this document, links to download the content of media files
        """
        numeric_doc_id = self._get_numeric_record_id(doc_id)
        return self.retrieve_api_results(f"/documents/{numeric_doc_id}")

    def delete_document(self, doc_id: int | str) -> requests.Response:
        """
        Marks document as deleted.
        :param doc_id: numeric document ID or global ID
        """
        return self.delete_resource("/documents", doc_id)

    def get_document_csv(self, doc_id: int | str) -> str:
        """
        Gets information about a document. More information on
        https://community.researchspace.com/public/apiDocs (or your own instance's /public/apiDocs).
        :param doc_id: numeric document ID or global ID
        :return: CSV that includes: document metadata, field content, metadata about media items belonging to
        this document, links to download the content of media files
        """
        numeric_doc_id = self._get_numeric_record_id(doc_id)
        return self.retrieve_api_results(
            f"/documents/{numeric_doc_id}",
            content_type="text/csv",
        )

    def create_document(
        self,
        name: str | None = None,
        parent_folder_id: int | str | None = None,
        tags: list[str] | str | None = None,
        form_id: int | str | None = None,
        fields: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """
        Creates a new document in user's Api Inbox folder. More information on
        https://community.researchspace.com/public/apiDocs (or your own instance's /public/apiDocs).
        :param name: name of the document (can be omitted)
        :param tags: list of tags (['tag1', 'tag2']) or comma separated string of tags ('tag1,tag2'); optional
        :param form_id: numeric document ID or global ID' optional; defaults to BasicDocument
        :param parent_folder_id: ID of workspace folder or subfolder; optional; defaults to ApiInbox folder
        :param fields: list of fields (dictionaries of (optionally) ids and contents). For example,
        [{'content': 'some example text'}] or [{'id': 123, 'content': 'some example text'}].
        :return: parsed response as a dictionary
        """
        data: dict[str, Any] = {}

        if name is not None:
            data["name"] = name

        if parent_folder_id is not None:
            numeric_folder_id = self._get_numeric_record_id(parent_folder_id)
            data["parentFolderId"] = numeric_folder_id

        if tags is not None:
            if isinstance(tags, list):
                tags = ",".join(tags)
            data["tags"] = tags

        if form_id is not None:
            numeric_form_id = self._get_numeric_record_id(form_id)
            data["form"] = {"id": int(numeric_form_id)}

        if fields is not None and len(fields) > 0:
            data["fields"] = fields

        return self.retrieve_api_results("/documents", request_type="POST", params=data)

    def prepend_content(
        self, document_id: int | str, html_content: str, field_index: int = 0
    ) -> dict[str, Any]:
        """
         Prepends content to the beginning of a field. If the field_id is omitted,
         this will prepend content to the first field.

        If field_id is set, this must be a field_id that belongs to  the document.

        Parameters
        ----------
        document_id : Integer
            The id of the document that is being modified.
        htmlContent : String
            HTML snippet.
        field_index : Integer, optional, default = 0
            Index of the field ( 0-based)

        Returns
        -------
        The updated document
        """
        return self._add_content(document_id, html_content, field_index, False)

    def append_content(
        self, document_id: int | str, html_content: str, field_index: int = 0
    ) -> dict[str, Any]:
        """
         Appends content to the end of a field. If the field_id is omitted,
         this will append content to the end of the first field.

        If field_id is set, this must be a field_id that belongs to  the document.

        Parameters
        ----------
        document_id : Integer
            The id of the document that is being modified.
        htmlContent : String
            HTML snippet.
        field_index : Integer, optional - default = 0
            Index of the field ( 0-based)

        Returns
        -------
        The updated document
        """
        return self._add_content(document_id, html_content, field_index, True)

    def _add_content(
        self,
        document_id: int | str,
        html_content: str,
        field_index: int = 0,
        append: bool = True,
    ) -> dict[str, Any]:
        if document_id is None:
            raise ValueError("No document ID was set")
        if html_content is None:
            raise ValueError("No HTML content was set")
        doc = self.get_document(document_id)
        field = None

        if field_index > 0:
            fields = doc["fields"]
            if field_index >= len(fields):
                raise ValueError(
                    f"Field at index {field_index} doesn't exist, document {document_id} has {len(fields)} fields"
                )
            field = fields[field_index]

        else:
            field = doc["fields"][0]
        if append:
            new_content = field["content"] + html_content
        else:
            new_content = html_content + field["content"]
        to_update = [{"id": field["id"], "content": new_content}]
        return self.update_document(
            document_id, form_id=doc["form"]["id"], fields=to_update
        )

    def update_document(
        self,
        document_id: int | str,
        name: str | None = None,
        tags: list[str] | str | None = None,
        form_id: int | str | None = None,
        fields: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """
        Updates a document with a given document id. More information on
        https://community.researchspace.com/public/apiDocs (or your own instance's /public/apiDocs).
        :param document_id: numeric document ID or global ID
        :param name: name of the document (can be omitted)
        :param tags: list of tags (['tag1', 'tag2']) or comma separated string of tags ('tag1,tag2') (can be omitted)
        :param form_id: numeric document ID or global ID (should be left None or otherwise should match the form id
        of the document)
        :param fields: list of fields (dictionaries of (optionally) ids and contents). For example,
        [{'content': 'some example text'}] or [{'id': 123, 'content': 'some example text'}]. (can be omitted)
        :return:
        """
        data: dict[str, Any] = {}

        if name is not None:
            data["name"] = name

        if tags is not None:
            if isinstance(tags, list):
                tags = ",".join(tags)
            data["tags"] = tags

        if form_id is not None:
            numeric_form_id = self._get_numeric_record_id(form_id)
            data["form"] = {"id": int(numeric_form_id)}

        if fields is not None and len(fields) > 0:
            data["fields"] = fields
        numeric_doc_id = self._get_numeric_record_id(document_id)
        return self.retrieve_api_results(
            f"/documents/{numeric_doc_id}",
            request_type="PUT",
            params=data,
        )

    # Sharing methods
    def share_documents(
        self,
        items_to_share: Sequence[int | str],
        group_id: int | str,
        shared_folder_id: int | str | None = None,
        permission: str = "READ",
    ) -> dict[str, Any]:
        """
        Shares 1 or more notebooks or documents with 1 group. You can optionally
        specify the id of a folder to share into. If not set, shares into the
        top level of the group's shared folder.
        :param items_to_share: A list of document/notebook IDs to share
        :param group_id: The ID of a group to share with
        :param shared_folder_id: The ID of a subfolder of the group's shared folder.
        :param permission: The permission to use, default is "READ", or "EDIT"
        """
        if len(items_to_share) == 0:
            raise ValueError("Must be at least 1 item to share")

        group_share: dict[str, Any] = {"id": group_id, "permission": permission}
        if shared_folder_id is not None:
            group_share["sharedFolderId"] = shared_folder_id
        share_post: dict[str, Any] = {
            "itemsToShare": items_to_share,
            "groups": [group_share],
        }
        return self.retrieve_api_results(
            "/share", request_type="POST", params=share_post
        )

    def shareDocuments(
        self,
        itemsToShare: Sequence[int | str],
        groupId: int | str,
        sharedFolderId: int | str | None = None,
        permission: str = "READ",
    ) -> dict[str, Any]:
        """Deprecated: use share_documents(). Will be removed in 3.0."""
        _warn_renamed("shareDocuments()", "share_documents()")
        return self.share_documents(itemsToShare, groupId, sharedFolderId, permission)

    def unshare_item(self, sharing_id: int | str) -> requests.Response:
        """
        Stops one share.
        :param sharing_id: the ID of the share, from get_shared_items or the
         shareInfos returned by share_documents
        """
        return self.delete_resource("share", sharing_id)

    def unshareItem(self, sharingId: int | str) -> requests.Response:
        """Deprecated: use unshare_item(). Will be removed in 3.0."""
        _warn_renamed("unshareItem()", "unshare_item()")
        return self.unshare_item(sharingId)

    def get_shared_items(
        self,
        query: str | None = None,
        order_by: str = "name asc",
        page_number: int = 0,
        page_size: int = 20,
    ) -> dict[str, Any]:
        """
         Paginated listing of shared items; default ordering is by document/notebook name.
        :param page_number: For paginated results, this is the number of the page requested, 0 based.
        :param page_size: The maximum number of items to retrieve.
        :param order_by: Sort order for sharedItems - either 'name' or 'sharee' - the name of user
         or group item is shared with.

        """
        params = {"orderBy": order_by, "pageSize": page_size, "pageNumber": page_number}
        if query is not None:
            params["query"] = query
        return self.retrieve_api_results("/share", params)

    # File methods

    def get_files(
        self,
        page_number: int = 0,
        page_size: int = 20,
        order_by: str = "lastModified desc",
        media_type: str = "image",
    ) -> dict[str, Any]:
        """
        Lists media items - i.e. content shown in the Gallery in RSpace web application. Note that this does not include
        files linked from external file systems or 3rd party providers. More information on
        https://community.researchspace.com/public/apiDocs (or your own instance's /public/apiDocs).
        :param page_number: For paginated results, this is the number of the page requested, 0 based.
        :param page_size: The maximum number of items to retrieve.
        :param order_by: Sort order for documents.
        :param media_type: can be 'image', 'av' (audio or video), 'document' (any other file)
        :return: parsed response as a dictionary
        """
        params = {
            "pageNumber": page_number,
            "pageSize": page_size,
            "orderBy": order_by,
            "mediaType": media_type,
        }
        return self.retrieve_api_results("/files", params)

    def get_file_info(self, file_id: int | str) -> dict[str, Any]:
        """
        Gets metadata of a single file by its id. More information on
        https://community.researchspace.com/public/apiDocs (or your own instance's /public/apiDocs).
        :param file_id: numeric document ID or global ID
        :return: parsed response as a dictionary
        """
        numeric_file_id = self._get_numeric_record_id(file_id)
        return self.retrieve_api_results(f"/files/{numeric_file_id}")

    def download_file(
        self, file_id: int | str, filename: str | IO[bytes], chunk_size: int = 128
    ) -> None:
        """
        Downloads file contents. More information on
        https://community.researchspace.com/public/apiDocs (or your own instance's /public/apiDocs).
        :param file_id: numeric document ID or global ID
        :param filename: file path to save the file to or a file object
        :param chunk_size: size of chunks to download at a time (optional, default is 128 bytes)
        """
        numeric_file_id = self._get_numeric_record_id(file_id)
        url_base = self._get_api_url()
        return self.download_link_to_file(
            f"{url_base}/files/{numeric_file_id}/file", filename, chunk_size
        )

    def upload_file(
        self,
        file: IO[bytes],
        folder_id: int | str | None = None,
        caption: str | None = None,
        filename: str | None = None,
    ) -> dict[str, Any]:
        """
        Upload a file to the gallery. More information on
        https://community.researchspace.com/public/apiDocs (or your own instance's /public/apiDocs).
        :param file: open file object
        :param folder_id: folder id of the destination folder
        :param caption: optional caption
        :param filename: name to store the file under; defaults to the file object's own name
        :return: parsed response as a dictionary
        """
        data: dict[str, Any] = {}

        if folder_id is not None:
            numeric_folder_id = self._get_numeric_record_id(folder_id)
            data["folderId"] = numeric_folder_id

        if caption is not None:
            data["caption"] = caption

        part: IO[bytes] | tuple[str, IO[bytes]] = (
            file if filename is None else (filename, file)
        )
        return self._post_multipart("/files", files={"file": part}, data=data)

    def update_file(
        self, file: IO[bytes] | tuple[str, IO[bytes]], fileId: int | str
    ) -> dict[str, Any]:
        """
        Upload a file to the gallery. More information on
        https://community.researchspace.com/public/apiDocs (or your own instance's /public/apiDocs).
        :param file: open file object
        :param fileId: Id of the file to replace
        :return: updated File response as a dictionary
        """
        return self._post_multipart(f"/files/{fileId}/file", files={"file": file})

    # Activity methods
    def get_activity(
        self,
        page_number: int = 0,
        page_size: int = 100,
        order_by: str | None = None,
        date_from: datetime.date | None = None,
        date_to: datetime.date | None = None,
        actions: list[str] | None = None,
        domains: list[str] | None = None,
        global_id: str | None = None,
        users: list[str] | None = None,
    ) -> dict[str, Any]:
        """
        Returns all activity for a particular document. More information on
        https://community.researchspace.com/public/apiDocs (or your own instance's /public/apiDocs).
        :param page_number: for paginated results, this is the number of the page requested, 0 based.
        :param page_size: the maximum number of items to retrieve.
        :param order_by: sort order for activities.
        :param date_from: yyyy-mm-dd string or datetime.date object. The earliest date to retrieve activity from.
        :param date_to: yyyy-mm-dd string or datetime.date object. The latest date to retrieve activity from.
        :param actions: a comma separated string or list of strings. Actions to restrict the query.
        :param domains: a comma separated string or list of strings. Domains to restrict the query.
        :param global_id: the global ID of a resource, e.g. SD12345
        :param users: a comma separated string or list of strings. Users to restrict the query.
        :return:
        """
        params: dict[str, Any] = {"pageNumber": page_number, "pageSize": page_size}

        if order_by is not None:
            params["orderBy"] = order_by

        if date_from is not None:
            if isinstance(date_from, datetime.date):
                params["dateFrom"] = date_from.isoformat()
            else:
                raise TypeError(f"Unexpected date_from type {type(date_from)}")

        if date_to is not None:
            if isinstance(date_to, datetime.date):
                params["dateTo"] = date_to.isoformat()
            else:
                raise TypeError(f"Unexpected date_from type {type(date_to)}")

        if actions is not None:
            if isinstance(actions, list):
                params["actions"] = ",".join(actions)
            else:
                raise TypeError(f"Unexpected actions type {type(actions)}")

        if domains is not None:
            if isinstance(domains, list):
                params["domains"] = ",".join(domains)
            else:
                raise TypeError(f"Unexpected domains type {type(domains)}")

        if global_id is not None:
            params["oid"] = str(global_id)

        if users is not None:
            if isinstance(users, list):
                params["users"] = ",".join(users)
            else:
                raise TypeError(f"Unexpected users type {type(users)}")

        return self.retrieve_api_results("/activity", params=params)

    # Export selection
    def start_export_selection(
        self,
        export_format: str,
        item_ids: Sequence[int | str] | None = None,
        include_revisions: bool = False,
    ) -> dict[str, Any]:
        """
        Starts an asynchronous of  selection of items.
        :param export_format: 'xml' or 'html'
        :param item_ids: One more IDs of documents, notebooks, folders\
             or attachments
        :param include_revisions: A Boolean as to whether items' previous\
            versions should be included in the export. Default is False
        :return: job id
        """
        self._check_export_format(export_format)
        itemsToExport = ",".join(map(str, item_ids or []))
        request_url = (
            self._get_api_url()
            + f"/export/{export_format}/selection?selections={itemsToExport}&includeRevisionHistory={include_revisions}"
        )

        return self.retrieve_api_results(request_url, request_type="POST")

    # Export
    def start_export(
        self,
        export_format: str,
        scope: str,
        uid: int | str | None = None,
        include_revisions: bool = False,
    ) -> dict[str, Any]:
        """
        Starts an asynchronous export of user's or group's records.
        :param export_format: 'xml' or 'html'
        :param scope: 'user' or 'group'
        :param uid: id of a user or a group depending on the scope (current user or group will be used if not provided)
        :param include_revisions: A Boolean as to whether items' previous\
            versions should be included in the export, default is False
        :return: job id
        """
        self._check_export_format(export_format)

        if scope != "user" and scope != "group":
            raise ValueError(
                f"scope must be either 'user' or 'group', got '{scope}' instead"
            )

        if uid is not None:
            request_url = (
                self._get_api_url()
                + f"/export/{export_format}/{scope}/{uid}?includeRevisionHistory={include_revisions}"
            )

        else:
            request_url = (
                self._get_api_url()
                + f"/export/{export_format}/{scope}?includeRevisionHistory={include_revisions}"
            )

        return self.retrieve_api_results(request_url, request_type="POST")

    def _check_export_format(self, export_format: str) -> None:
        if export_format != "xml" and export_format != "html":
            raise ValueError(
                f" format must be either 'xml' or 'html', got '{export_format}' instead"
            )

    def download_export_selection(
        self,
        export_format: str,
        file_path: str,
        item_ids: Sequence[int | str] | None = None,
        include_revision_history: bool = False,
        wait_between_requests: float = 30,
    ) -> str:
        """
        Exports  record selection and downloads the exported archive to a specified location.
        :param export_format: 'xml' or 'html'
        :param file_path: can be either a directory or a new file in an existing directory
        :param item_ids: ids of the records to export
        :param include_revision_history: whether to include all revisions
        :param wait_between_requests: seconds to wait between job status requests (30 seconds default)
        :return: file path to the downloaded export archive
        """
        job_id = self.start_export_selection(
            export_format, item_ids, include_revision_history
        )["id"]
        return self._wait_till_complete_then_download(
            job_id, file_path, wait_between_requests
        )

    def _wait_till_complete_then_download(
        self,
        job_id: int | str,
        file_path: str,
        wait_between_requests: float = 30,
        progress_log: str | os.PathLike[str] | None = None,
    ) -> str:

        while True:
            status_response = self.get_job_status(job_id)

            if status_response["status"] == "COMPLETED":
                download_url = self.get_link(status_response, "enclosure")
                self._log_progress(
                    progress_log, f"COMPLETED: download url is {download_url}"
                )
                if os.path.isdir(file_path):
                    file_path = os.path.join(file_path, download_url.split("/")[-1])
                self.download_link_to_file(download_url, file_path)
                return file_path
            elif status_response["status"] == "FAILED":
                msg = "Export job failed: " + self._get_formated_error_message(
                    status_response.get("result")
                )
                self._log_progress(progress_log, msg)
                raise ClientBase.ApiError(msg)
            elif status_response["status"] == "ABANDONED":
                msg = "Export job was abandoned: " + self._get_formated_error_message(
                    status_response.get("result")
                )
                self._log_progress(progress_log, msg)
                raise ClientBase.ApiError(msg)
            elif (
                status_response["status"] == "RUNNING"
                or status_response["status"] == "STARTING"
                or status_response["status"] == "STARTED"
            ):
                percent = status_response.get("percentComplete")
                self._log_progress(
                    progress_log,
                    "Running"
                    if percent is None
                    else f"Running - {percent:2.2f}% complete",
                )
                time.sleep(wait_between_requests)
                continue
            else:
                raise ClientBase.ApiError(
                    "Unknown job status: " + status_response["status"]
                )

    def _log_progress(
        self, progress_log: str | os.PathLike[str] | None, msg: str
    ) -> None:
        if progress_log is not None:
            with open(progress_log, "a") as log:
                log.write(msg)
                if not msg.endswith("\n"):
                    log.write("\n")

    def export_and_download(
        self,
        export_format: str,
        scope: str,
        file_path: str,
        uid: int | str | None = None,
        include_revisions: bool = False,
        wait_between_requests: float = 30,
        progress_log: str | os.PathLike[str] | None = None,
    ) -> str:
        """
        Exports user's or group's records and downloads the exported archive to a specified location.
        :param export_format: 'xml' or 'html'
        :param scope: 'user' or 'group'
        :param file_path: can be either a directory or a new file in an existing directory
        :param uid: id of a user or a group depending on the scope (current user or group will be used if not provided)
        :param include_revisions: whether to include all revisions
        :param wait_between_requests: seconds to wait between job status requests (30 seconds default)
        :param progress_log: an optional file-path to a writable log file, to log progress.
        :return: file path to the downloaded export archive.
        """
        return self.download_export(
            export_format,
            scope,
            file_path,
            uid,
            include_revisions,
            wait_between_requests,
            progress_log,
        )

    def download_export(
        self,
        export_format: str,
        scope: str,
        file_path: str,
        uid: int | str | None = None,
        include_revisions: bool = False,
        wait_between_requests: float = 30,
        progress_log: str | os.PathLike[str] | None = None,
    ) -> str:
        """
        DEPRECATED since 2.5.0. Use 'export_and_download' which better describes this method and works in exactly the same way.
        Exports user's or group's records and downloads the exported archive to a specified location.
        :param export_format: 'xml' or 'html'
        :param scope: 'user' or 'group'
        :param file_path: can be either a directory or a new file in an existing directory
        :param uid: id of a user or a group depending on the scope (current user or group will be used if not provided)
        :param include_revisions: whether to include all revisions
        :param wait_between_requests: seconds to wait between job status requests (30 seconds default)
        :param progress_log: an optional file-path to a writable log file, to log progress.
        :return: file path to the downloaded export archive.
        """
        self._log_progress(
            progress_log, f"{datetime.datetime.now()} - Starting export.."
        )
        job_id = self.start_export(
            export_format=export_format,
            scope=scope,
            uid=uid,
            include_revisions=include_revisions,
        )["id"]
        return self._wait_till_complete_then_download(
            job_id, file_path, wait_between_requests, progress_log
        )

    def get_job_status(self, job_id: int | str) -> dict[str, Any]:
        """
        Return a job status.
        :param job_id: job id
        :return: parsed response as a dictionary (most important field is 'status' which is supposed to one of:
        'STARTED', 'STARTING', 'RUNNING', 'COMPLETED', 'FAILED', 'ABANDONED')
        """
        return self.retrieve_api_results(f"/jobs/{job_id}")

    # Form related methods
    def get_forms(
        self,
        query: str | None = None,
        order_by: str = "lastModified desc",
        page_number: int = 0,
        page_size: int = 20,
    ) -> dict[str, Any]:
        """
        Provides a paginated list of Forms. You can use this endpoint to retrieve the IDs of the forms from which you
        want to create documents. More information on
        https://community.researchspace.com/public/apiDocs (or your own instance's /public/apiDocs).
        :param (optional) query: Whole or part of a Form's name or tag.
        :param order_by: Sort order for Forms.
        :param page_number: For paginated results, this is the number of the page requested, 0 based.
        :param page_size: The maximum number of items to retrieve.
        :return: parsed response as a dictionary
        """
        params = {"orderBy": order_by, "pageSize": page_size, "pageNumber": page_number}
        if query is not None:
            params["query"] = query

        return self.retrieve_api_results("/forms", params)

    def create_form(
        self,
        name: str,
        tags: list[str] | str | None = None,
        fields: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """
        Create a new Form, supplying the field definitions. More information on
        https://community.researchspace.com/public/apiDocs (or your own instance's /public/apiDocs).
        :param name: name of the form
        :param tags: list of tags (['tag1', 'tag2']) or comma separated string of tags ('tag1,tag2') (optional)
        :param fields: list of fields (dictionaries of 'name', 'type' and optionally other parameters). Currently,
        supported types of Form fields are: 'String', 'Text', 'Number', 'Radio', 'Date'. More information can be found
        on /public/apiDocs.
        :return: parsed response as a dictionary
        """
        data: dict[str, Any] = {}

        if name is None or len(name) == 0:
            raise ValueError("Name is a required argument")
        data["name"] = name

        if tags is not None:
            if isinstance(tags, list):
                tags = ",".join(tags)
            data["tags"] = tags

        if fields is not None and len(fields) > 0:
            data["fields"] = fields
        else:
            raise ValueError("There has to be at least one field")

        return self.retrieve_api_results("/forms", request_type="POST", params=data)

    def get_form(self, form_id: int | str) -> dict[str, Any]:
        """
        Gets information about a Form. More information on
        https://community.researchspace.com/public/apiDocs (or your own instance's /public/apiDocs).
        :param form_id: numeric form ID or global ID
        :return: a dictionary that includes: form metadata, fields
        """
        numeric_doc_id = self._get_numeric_record_id(form_id)
        return self.retrieve_api_results(f"/forms/{numeric_doc_id}")

    def delete_form(self, form_id: int | str) -> requests.Response:
        """
        Deletes form by its ID, if it is in 'NEW' state or has not been deleted.
        :param form_id: numeric Form ID or global ID
        """
        return self.delete_resource("forms", form_id)

    def publish_form(self, form_id: int | str) -> dict[str, Any]:
        """
        A newly created form is not available to create documents from until it has been published. More information on
        https://community.researchspace.com/public/apiDocs (or your own instance's /public/apiDocs).
        :param form_id: numeric form ID or global ID
        :return: a dictionary that includes: form metadata, fields
        """
        numeric_doc_id = self._get_numeric_record_id(form_id)
        return self.retrieve_api_results(
            f"/forms/{numeric_doc_id}/publish",
            request_type="PUT",
        )

    def unpublish_form(self, form_id: int | str) -> dict[str, Any]:
        """
        Unpublishing a form hides it from being available to create documents. More information on
        https://community.researchspace.com/public/apiDocs (or your own instance's /public/apiDocs).
        :param form_id: numeric form ID or global ID
        :return: a dictionary that includes: form metadata, fields
        """
        numeric_doc_id = self._get_numeric_record_id(form_id)
        return self.retrieve_api_results(
            f"/forms/{numeric_doc_id}/unpublish",
            request_type="PUT",
        )

    def share_form(self, form_id: int | str) -> dict[str, Any]:
        """
        Shares this form with your groups. More information on
        https://community.researchspace.com/public/apiDocs (or your own instance's /public/apiDocs).
        :param form_id: numeric form ID or global ID
        :return: a dictionary that includes: form metadata, fields
        """
        numeric_doc_id = self._get_numeric_record_id(form_id)
        return self.retrieve_api_results(
            f"/forms/{numeric_doc_id}/share",
            request_type="PUT",
        )

    def unshare_form(self, form_id: int | str) -> dict[str, Any]:
        """
        Unshares this form with your groups. Only the owner of the Form (its creator) will be able to read or modify
        this Form after this action is performed. More information on
        https://community.researchspace.com/public/apiDocs (or your own instance's /public/apiDocs).
        :param form_id: numeric form ID or global ID
        :return: a dictionary that includes: form metadata, fields
        """
        numeric_doc_id = self._get_numeric_record_id(form_id)
        return self.retrieve_api_results(
            f"/forms/{numeric_doc_id}/unshare",
            request_type="PUT",
        )

    # Folder / notebook methods

    def create_folder(
        self,
        name: str,
        parent_folder_id: int | str | None = None,
        notebook: bool = False,
    ) -> dict[str, Any]:
        """
        Creates containers to hold RSpace documents and notebook entries. You can create folders in your Workspace and
        Gallery folders, and notebooks in your Workspace. More information on
        https://community.researchspace.com/public/apiDocs (or your own instance's /public/apiDocs).
        :param name: name of the folder or notebook
        :param parent_folder_id: numeric form ID or global ID
        :param notebook: True to create a notebook, False to create a folder
        :return: metadata about the created notebook or folder
        """
        data: dict[str, Any] = {"notebook": notebook}

        if name is None or len(name) == 0:
            raise ValueError("Name is a required argument")
        data["name"] = name

        if parent_folder_id is not None:
            numeric_folder_id = self._get_numeric_record_id(parent_folder_id)
            data["parentFolderId"] = numeric_folder_id

        return self.retrieve_api_results("/folders", request_type="POST", params=data)

    def delete_folder(self, folder_id: int | str) -> requests.Response:
        """
        Deletes a folder or notebook by its ID.
        :param folder_id: numeric Folder/Notebook ID or global ID
        """
        return self.delete_resource("folders", folder_id)

    def get_folder(self, folder_id: int | str) -> dict[str, Any]:
        """
        Getter for a Folder or notebook that you are authorised to view.
        :param folder_id: numeric folder ID or global ID
        :return: metadata about the folder or notebook
        """
        numeric_folder_id = self._get_numeric_record_id(folder_id)
        return self.retrieve_api_results(f"/folders/{numeric_folder_id}")

    def list_folder_tree(
        self,
        folder_id: int | str | None = None,
        types_to_include: list[str] | None = None,
        page_size: int | None = None,
        *,
        typesToInclude: list[str] | None = None,
    ) -> dict[str, Any]:
        """
        Lists contents of a folder by its ID.
        :param folder_id: Optional folderId. If none, will return listing of Home Folder
        :param types_to_include: An optional list of any of 'folder', 'notebook' or 'document'. Results
         will be restricted to these types
        :param page_size: optional number of records per page (the server default applies otherwise);
         follow the response's 'next' link for further pages
        :param typesToInclude: Deprecated spelling of types_to_include; removed in 3.0
        :return: a paginated folder listing
        """
        if typesToInclude is not None:
            if types_to_include is not None:
                raise TypeError("pass types_to_include or typesToInclude, not both")
            _warn_renamed("list_folder_tree(typesToInclude=...)", "types_to_include=")
            types_to_include = typesToInclude
        types_to_include = types_to_include or []
        url = f"/folders/tree/{folder_id}" if folder_id is not None else "/folders/tree"
        params: dict[str, Any] = {}
        if len(types_to_include) > 0:
            if (
                "document" not in types_to_include
                and "notebook" not in types_to_include
                and "folder" not in types_to_include
            ):
                raise ValueError(
                    'types_to_include must contain "document", "notebook" and/or "folder"'
                )
            params["typesToInclude"] = ",".join(types_to_include)
        if page_size is not None:
            params["pageSize"] = int(page_size)
        return self.retrieve_api_results(url, params)

    # Groups methods
    def get_groups(self) -> list[dict[str, Any]]:
        """
        Gets a list of groups that you belong to. May be empty if you are not
        in any groups.
        """
        return self.retrieve_api_results("/groups")

    # Import methods
    def import_word(
        self,
        file: IO[bytes] | tuple[str, IO[bytes]],
        folder_id: int | str | None = None,
        image_folder_id: int | str | None = None,
    ) -> dict[str, Any]:
        """
        Imports a Word file into RSpace and creates an RSpace document from it.
        :param file: The Word file to import
        :param folder_id: Optionally, the ID of a folder in which to create the
         new document
        :param image_folder_id: Optionally, the ID of a folder in the image gallery
         into which images extracted from Word documents will be placed. By default, these
          will be placed in the top-level of the Gallery.
        """
        data: dict[str, Any] = {}
        if folder_id is not None:
            numeric_folder_id = self._get_numeric_record_id(folder_id)
            data["folderId"] = numeric_folder_id
        if image_folder_id is not None:
            numeric_imagefolder_id = self._get_numeric_record_id(image_folder_id)
            data["imageFolderId"] = numeric_imagefolder_id

        return self._post_multipart("/import/word", files={"file": file}, data=data)

    # Miscellaneous methods
    def get_status(self) -> dict[str, Any]:
        """
        Simple API call to check that API service is available. Throws an AuthenticationError if authentication fails.
        More information on https://community.researchspace.com/public/apiDocs (or your own instance's /public/apiDocs).
        :return: parsed response as a dictionary (most important field is 'message' which is supposed to be 'OK')
        """
        return self.retrieve_api_results("/status")

    ##### Non - documented, non public API methods:
    # Sysadmin methods
    def get_users(
        self,
        page_number: int = 0,
        page_size: int = 20,
        tempaccount_only: bool = True,
        created_before: str = "2018-04-30",
        last_login_before: str | None = None,
    ) -> dict[str, Any]:
        """
        Gets list of temporary users
        """
        params: dict[str, Any] = {
            "pageSize": page_size,
            "pageNumber": page_number,
            "createdBefore": created_before,
            "tempAccountsOnly": tempaccount_only,
        }
        if last_login_before is not None:
            params["lastLoginBefore"] = last_login_before

        return self.retrieve_api_results("/sysadmin/users", params)

    def delete_temp_user(self, user_id: int | str) -> requests.Response:
        """
        Deletes a temporary user account. Sysadmin only.
        :param user_id: numeric ID of the user
        """
        return self.delete_resource("sysadmin/users", user_id)

    def deleteTempUser(self, user_id: int | str) -> requests.Response:
        """Deprecated: use delete_temp_user(). Will be removed in 3.0."""
        _warn_renamed("deleteTempUser()", "delete_temp_user()")
        return self.delete_temp_user(user_id)

    def import_tree(
        self,
        data_dir: str,
        parent_folder_id: int | None = None,
        ignore_hidden_folders: bool = True,
        halt_on_error: bool = False,
        doc_creation: DocumentCreationStrategy = DocumentCreationStrategy.DOC_PER_FILE,
    ) -> dict:
        """
        Imports a directory tree into RSpace, recreating the tree in RSpace,
        uploading files and creating documents with links to the files.

        Parameters
        ----------
        data_dir : str
            Path to top-level of directory tree.
        parent_folder_id: int, optional
            The id of the RSpace folder into which the top-level directory is created.
            If not specified will be created in Workspace top-level folder.
        ignore_hidden_folders : bool, optional
            Whether hidden files and folders (names starting with '.') should be
            ignored, at every level of the tree. The default is True.
        halt_on_error : bool, optional
            Whether to halt the process in case of IO error reading files. The default is False.

        Returns
        -------
        dict
            "status" ("OK", "FAILED" or "HALTED_ON_ERROR"), and "path2Id", which
            maps local paths, as joined from data_dir, to RSpace global IDs:
            each folder by its path, each document by the path of the file it
            links, and each summary document by its folder's path joined with the
            summary's name. Summary keys look like paths but are not on disk.

        """
        tree_import = importer.TreeImporter(self)
        return tree_import.import_tree(
            data_dir,
            parent_folder_id,
            ignore_hidden_folders,
            halt_on_error,
            doc_creation,
        )
