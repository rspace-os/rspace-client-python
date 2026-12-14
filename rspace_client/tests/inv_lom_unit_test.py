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
        expected = "/listOfMaterials/forDocument/1498"
        self.assertEqual(expected, self.requested(1498))
        self.assertEqual(expected, self.requested("1498"))
        self.assertEqual(expected, self.requested("SD1498"))
        # as returned by ELNClient.create_document / get_document
        self.assertEqual(
            expected, self.requested({"id": 1498, "globalId": "SD1498", "name": "d"})
        )
