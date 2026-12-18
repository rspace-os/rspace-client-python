#!/usr/bin/env python3
"""
Unit tests for the ELN and Inventory client methods added or changed for the filesystems:
the URLs, query parameters, bodies and multipart parts they send. No server needed; requests
are intercepted by responses or by mocking the shared session.
"""

import json
import os
import tempfile
import unittest
from io import BytesIO
from unittest import mock
from urllib.parse import parse_qs, urlparse

import responses

from rspace_client.client_base import Pagination
from rspace_client.eln.eln import ELNClient
from rspace_client.inv.inv import InventoryClient, SearchFilter
from rspace_client.tests.exceptions_test import make_response

RSPACE_URL = "https://example.com"
ELN_API = RSPACE_URL + "/api/v1"
INV_API = RSPACE_URL + "/api/inventory/v1"


def named_file(name, content=b"content"):
    f = BytesIO(content)
    f.name = name
    return f


def sent_body(call):
    body = call.request.body
    return body if isinstance(body, bytes) else body.encode()


class ELNClientMethodsTest(unittest.TestCase):
    def setUp(self):
        self.client = ELNClient(RSPACE_URL, "fake-api-key")

    def tearDown(self):
        self.client.close()

    @responses.activate
    def test_delete_document_requests_a_single_slash_url(self):
        # regression: delete_resource (then doDelete) used to build //documents/5
        responses.add(responses.DELETE, ELN_API + "/documents/5", status=204)
        self.client.delete_document(5)
        self.assertEqual(ELN_API + "/documents/5", responses.calls[0].request.url)

    @responses.activate
    def test_delete_resource_tolerates_a_leading_slash_on_the_path(self):
        responses.add(responses.DELETE, ELN_API + "/forms/3", status=204)
        self.client.delete_resource("/forms", 3)
        self.client.delete_resource("forms", "FM3")
        self.assertEqual(
            [ELN_API + "/forms/3"] * 2, [c.request.url for c in responses.calls]
        )

    @responses.activate
    def test_upload_file_uses_the_given_filename(self):
        responses.add(responses.POST, ELN_API + "/files", json={"id": 1})
        self.client.upload_file(named_file("/tmp/original.bin"), filename="x.txt")
        body = sent_body(responses.calls[0])
        self.assertIn(b'filename="x.txt"', body)
        self.assertNotIn(b"original.bin", body)

    @responses.activate
    def test_upload_file_defaults_to_the_file_objects_name(self):
        responses.add(responses.POST, ELN_API + "/files", json={"id": 1})
        self.client.upload_file(named_file("/tmp/original.bin"))
        self.assertIn(b'filename="original.bin"', sent_body(responses.calls[0]))

    @responses.activate
    def test_list_folder_tree_sends_page_size_only_when_given(self):
        responses.add(responses.GET, ELN_API + "/folders/tree/7", json={})
        self.client.list_folder_tree(7, page_size=5)
        self.client.list_folder_tree(7)
        with_size, without = (c.request.url for c in responses.calls)
        self.assertIn("pageSize=5", with_size)
        self.assertNotIn("pageSize", without)

    def test_failed_export_job_reports_the_servers_error_details(self):
        # regression: the FAILED branch used to drop the message and errors list
        failed = {
            "status": "FAILED",
            "result": {"message": "disk full", "errors": ["e1", "e2"]},
        }
        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.object(self.client, "get_job_status", return_value=failed),
        ):
            log = os.path.join(tmp, "progress.log")
            with self.assertRaises(ELNClient.ApiError) as ctx:
                self.client._wait_till_complete_then_download(
                    1, tmp, wait_between_requests=0, progress_log=log
                )
            with open(log) as f:
                logged = f.read()
        for text in (str(ctx.exception), logged):
            self.assertIn("Export job failed", text)
            self.assertIn("disk full", text)
            self.assertIn("e1, e2", text)

    def _run_export_job(self, *statuses):
        """
        Polls an export job that reports the given statuses in turn, and
        returns the raised ApiError and the progress log's contents.
        """
        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.object(self.client, "get_job_status", side_effect=statuses),
        ):
            log = os.path.join(tmp, "progress.log")
            with self.assertRaises(ELNClient.ApiError) as ctx:
                self.client._wait_till_complete_then_download(
                    1, tmp, wait_between_requests=0, progress_log=log
                )
            with open(log) as f:
                return ctx.exception, f.read()

    def test_abandoned_export_job_without_a_result_raises_api_error(self):
        # the server sets no result for ABANDONED jobs
        error, logged = self._run_export_job({"status": "ABANDONED", "result": None})
        for text in (str(error), logged):
            self.assertIn("Export job was abandoned", text)

    def test_failed_export_job_with_a_null_error_list(self):
        error, logged = self._run_export_job(
            {"status": "FAILED", "result": {"message": "disk full", "errors": None}}
        )
        for text in (str(error), logged):
            self.assertIn("disk full", text)
            self.assertIn("no error list", text)

    def test_failed_export_job_with_a_non_object_result(self):
        error, _ = self._run_export_job({"status": "FAILED", "result": "disk full"})
        self.assertIn("disk full", str(error))

    def test_running_export_job_without_a_percentage_keeps_polling(self):
        error, logged = self._run_export_job(
            {"status": "STARTING"},
            {"status": "RUNNING", "percentComplete": None},
            {"status": "RUNNING", "percentComplete": 40.0},
            {"status": "FAILED", "result": {"message": "disk full"}},
        )
        self.assertEqual(
            ["Running", "Running", "Running - 40.00% complete"],
            logged.splitlines()[:3],
        )
        self.assertIn("disk full", str(error))


class InventoryClientMethodsTest(unittest.TestCase):
    def setUp(self):
        self.client = InventoryClient(RSPACE_URL, "fake-api-key")

    def tearDown(self):
        self.client.close()

    def _sent_params(self, call_index):
        return parse_qs(urlparse(responses.calls[call_index].request.url).query)

    @responses.activate
    def test_list_samples_filter_does_not_leak_into_later_calls(self):
        # regression: the filter used to be merged into a shared default Pagination
        responses.add(responses.GET, INV_API + "/samples", json={"samples": []})
        self.client.list_samples(sample_filter=SearchFilter(owned_by="alice"))
        self.client.list_samples()
        self.assertEqual(["alice"], self._sent_params(0)["ownedBy"])
        self.assertNotIn("ownedBy", self._sent_params(1))
        self.assertNotIn("deletedItems", self._sent_params(1))

    @responses.activate
    def test_stream_samples_filter_does_not_leak_into_later_calls(self):
        responses.add(
            responses.GET, INV_API + "/samples", json={"samples": [], "_links": []}
        )
        list(self.client.stream_samples(sample_filter=SearchFilter(owned_by="bob")))
        list(self.client.stream_samples())
        self.assertEqual(["bob"], self._sent_params(0)["ownedBy"])
        self.assertNotIn("ownedBy", self._sent_params(1))
        self.assertNotIn("deletedItems", self._sent_params(1))

    @responses.activate
    def test_filter_does_not_leak_into_a_callers_pagination(self):
        responses.add(responses.GET, INV_API + "/samples", json={"samples": []})
        responses.add(
            responses.GET,
            INV_API + "/containers",
            json={"containers": [], "_links": []},
        )
        p = Pagination(page_size=50)
        self.client.list_samples(p, SearchFilter(owned_by="alice"))
        self.client.list_samples(p)
        list(self.client.stream_top_level_containers(p, SearchFilter(owned_by="bob")))
        list(self.client.stream_top_level_containers(p))
        self.assertEqual({"pageNumber": 0, "pageSize": 50}, p.data)
        self.assertEqual(["alice"], self._sent_params(0)["ownedBy"])
        self.assertEqual(["bob"], self._sent_params(2)["ownedBy"])
        for call in (1, 3):
            self.assertEqual(["50"], self._sent_params(call)["pageSize"])
            self.assertNotIn("ownedBy", self._sent_params(call))
            self.assertNotIn("deletedItems", self._sent_params(call))

    @responses.activate
    def test_upload_attachment_uses_the_given_filename_and_names_the_parent(self):
        responses.add(responses.POST, INV_API + "/files", json={"id": 1})
        self.client.upload_attachment_by_global_id(
            "SA1", named_file("/tmp/original.bin"), filename="x.txt"
        )
        body = sent_body(responses.calls[0])
        self.assertIn(b'filename="x.txt"', body)
        self.assertIn(json.dumps({"parentGlobalId": "SA1"}).encode(), body)

    @responses.activate
    def test_get_workbench_by_id_accepts_global_and_numeric_ids(self):
        url = INV_API + "/workbenches/64"
        responses.add(responses.GET, url, json={})
        self.client.get_workbench_by_id("BE64")
        self.client.get_workbench_by_id(64)
        self.client.get_workbench_by_id(64, include_content=True)
        self.assertEqual(
            [
                url + "?includeContent=false",
                url + "?includeContent=false",
                url + "?includeContent=true",
            ],
            [c.request.url for c in responses.calls],
        )

    @responses.activate
    def test_attach_gallery_file_posts_both_global_ids(self):
        responses.add(responses.POST, INV_API + "/attachments", json={"id": 1})
        self.client.attach_gallery_file_by_global_id("SA1", "GL2")
        self.assertEqual(
            {"parentGlobalId": "SA1", "mediaFileGlobalId": "GL2"},
            json.loads(responses.calls[0].request.body),
        )

    def test_csv_parse_goes_through_the_shared_session(self):
        ok = make_response(200, json_body={})
        with (
            mock.patch.object(self.client._session, "post", return_value=ok) as post,
            mock.patch("requests.post") as bare_post,
        ):
            self.client.parse_csv_import_file(named_file("samples.csv"), "SAMPLES")
        post.assert_called_once()
        self.assertEqual(INV_API + "/import/parseFile", post.call_args.args[0])
        self.assertFalse(post.call_args.kwargs["allow_redirects"])
        self.assertEqual(self.client.timeout, post.call_args.kwargs["timeout"])
        bare_post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
