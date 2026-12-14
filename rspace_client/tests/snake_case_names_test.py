"""The snake_case names send the same requests as the camelCase ones they replace,
and the camelCase names still work but warn."""

import json
import unittest
import warnings

import responses

from rspace_client.eln.eln import ELNClient

RSPACE_URL = "https://example.com"
ELN_API = RSPACE_URL + "/api/v1"


class SnakeCaseNamesTest(unittest.TestCase):
    def setUp(self):
        self.client = ELNClient(RSPACE_URL, "fake-api-key")

    def tearDown(self):
        self.client.close()

    def sent(self):
        return [
            (
                c.request.method,
                c.request.url,
                json.loads(c.request.body) if c.request.body else None,
            )
            for c in responses.calls
        ]

    def assert_no_warning(self, call):
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            call()

    def assert_deprecated(self, old_name, new_name, call):
        with self.assertWarns(DeprecationWarning) as caught:
            call()
        message = str(caught.warning)
        self.assertIn(old_name, message)
        self.assertIn(new_name, message)
        self.assertEqual(__file__, caught.filename)

    @responses.activate
    def test_share_documents(self):
        responses.add(responses.POST, ELN_API + "/share", json={"shareInfos": []})
        self.assert_no_warning(
            lambda: self.client.share_documents(
                [1, 2], 7, shared_folder_id=9, permission="EDIT"
            )
        )
        self.assert_deprecated(
            "shareDocuments",
            "share_documents",
            lambda: self.client.shareDocuments(
                [1, 2], 7, sharedFolderId=9, permission="EDIT"
            ),
        )
        new, old = self.sent()
        self.assertEqual(new, old)
        self.assertEqual(
            {
                "itemsToShare": [1, 2],
                "groups": [{"id": 7, "permission": "EDIT", "sharedFolderId": 9}],
            },
            new[2],
        )

    @responses.activate
    def test_unshare_item(self):
        responses.add(responses.DELETE, ELN_API + "/share/5", status=204)
        self.assert_no_warning(lambda: self.client.unshare_item(5))
        self.assert_deprecated(
            "unshareItem", "unshare_item", lambda: self.client.unshareItem(sharingId=5)
        )
        self.assertEqual([("DELETE", ELN_API + "/share/5", None)] * 2, self.sent())

    @responses.activate
    def test_delete_temp_user(self):
        responses.add(responses.DELETE, ELN_API + "/sysadmin/users/12", status=204)
        self.assert_no_warning(lambda: self.client.delete_temp_user(12))
        self.assert_deprecated(
            "deleteTempUser", "delete_temp_user", lambda: self.client.deleteTempUser(12)
        )
        self.assertEqual(
            [("DELETE", ELN_API + "/sysadmin/users/12", None)] * 2, self.sent()
        )

    @responses.activate
    def test_delete_resource(self):
        responses.add(responses.DELETE, ELN_API + "/forms/3", status=204)
        self.assert_no_warning(lambda: self.client.delete_resource("forms", "FM3"))
        self.assert_deprecated(
            "doDelete", "delete_resource", lambda: self.client.doDelete("/forms", 3)
        )
        self.assertEqual([("DELETE", ELN_API + "/forms/3", None)] * 2, self.sent())

    @responses.activate
    def test_delete_methods_do_not_warn(self):
        responses.add(responses.DELETE, ELN_API + "/documents/5", status=204)
        self.assert_no_warning(lambda: self.client.delete_document(5))

    @responses.activate
    def test_list_folder_tree_types_to_include(self):
        responses.add(responses.GET, ELN_API + "/folders/tree/7", json={"records": []})
        self.assert_no_warning(
            lambda: self.client.list_folder_tree(7, types_to_include=["document"])
        )
        self.assert_no_warning(lambda: self.client.list_folder_tree(7, ["document"]))
        self.assert_deprecated(
            "typesToInclude",
            "types_to_include",
            lambda: self.client.list_folder_tree(7, typesToInclude=["document"]),
        )
        urls = {url for _, url, _ in self.sent()}
        self.assertEqual({ELN_API + "/folders/tree/7?typesToInclude=document"}, urls)

    def test_list_folder_tree_refuses_both_spellings(self):
        with self.assertRaises(TypeError):
            self.client.list_folder_tree(
                7, types_to_include=["document"], typesToInclude=["folder"]
            )
