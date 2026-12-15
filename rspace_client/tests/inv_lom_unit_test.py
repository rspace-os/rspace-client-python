import unittest
from unittest import mock

from rspace_client.inv.inv import InventoryClient


class ListOfMaterialsForDocumentTest(unittest.TestCase):
    def setUp(self):
        self.client = InventoryClient("https://rspace.example", "key")
        self.client.retrieve_api_results = mock.Mock(return_value=[])

    def requested(self, document):
        self.client.get_list_of_materials_for_document(document)
        return self.client.retrieve_api_results.call_args.args[0]

    def test_accepts_id_global_id_or_document_dict(self):
        for document in [
            1498,
            "1498",
            "SD1498",
            "sd1498",
            # as returned by ELNClient.create_document / get_document
            {"id": 1498, "globalId": "SD1498", "name": "d"},
            {"id": 1498},
            {"globalId": "SD1498"},
            {"globalId": "", "id": 1498},  # an empty globalId falls back to id
        ]:
            with self.subTest(document=document):
                self.assertEqual(
                    "/listOfMaterials/forDocument/1498", self.requested(document)
                )

    def test_rejects_ids_of_other_record_types(self):
        # A field dict is easy to pass by mistake: create_list_of_materials takes
        # a field id. The server answers 404 "Document with id [n] could not be
        # retrieved", or another document's lists if the ids happen to match.
        for document in [{"id": 1411, "globalId": "FD1411"}, "FD1411", "GL12"]:
            with (
                self.subTest(document=document),
                self.assertRaisesRegex(
                    ValueError,
                    "is not a document: a document's global ID starts with SD",
                ),
            ):
                self.client.get_list_of_materials_for_document(document)
        self.client.retrieve_api_results.assert_not_called()

    def test_a_dict_without_an_id_or_global_id_is_a_type_error(self):
        for document in [{"name": "d"}, {"globalId": None, "id": None}]:
            with (
                self.subTest(document=document),
                self.assertRaisesRegex(TypeError, "no 'globalId' or 'id'"),
            ):
                self.client.get_list_of_materials_for_document(document)
