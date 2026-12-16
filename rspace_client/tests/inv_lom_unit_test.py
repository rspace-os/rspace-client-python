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
                    "is not an ELN document ID",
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


class ListOfMaterialsForFieldTest(unittest.TestCase):
    def setUp(self):
        self.client = InventoryClient("https://rspace.example", "key")
        self.client.retrieve_api_results = mock.Mock(return_value=[])

    def requested(self, field):
        self.client.get_list_of_materials_for_field(field)
        return self.client.retrieve_api_results.call_args.args[0]

    def test_accepts_id_global_id_or_field_dict(self):
        for field in [
            1413,
            "1413",
            "FD1413",
            "fd1413",
            # as in a document's "fields", from ELNClient.get_document
            {"id": 1413, "globalId": "FD1413", "name": "Data", "type": "text"},
            {"id": 1413},
            {"globalId": "FD1413"},
            {"globalId": "", "id": 1413},  # an empty globalId falls back to id
        ]:
            with self.subTest(field=field):
                self.assertEqual(
                    "/listOfMaterials/forField/1413", self.requested(field)
                )

    def test_rejects_ids_of_other_record_types(self):
        # Seen on the dev stack: SD2302 returned field FD2302's lists, with no
        # error, and the document's own id got a 404 for a field of that number.
        for field in [{"id": 1498, "globalId": "SD1498"}, "SD1413", "GL1413"]:
            with (
                self.subTest(field=field),
                self.assertRaisesRegex(ValueError, "is not an ELN field ID"),
            ):
                self.client.get_list_of_materials_for_field(field)
        self.client.retrieve_api_results.assert_not_called()

    def test_a_dict_without_an_id_or_global_id_is_a_type_error(self):
        for field in [{"name": "Data"}, {"globalId": None, "id": None}]:
            with (
                self.subTest(field=field),
                self.assertRaisesRegex(TypeError, "no 'globalId' or 'id'"),
            ):
                self.client.get_list_of_materials_for_field(field)


class ListOfMaterialsMessagesTest(unittest.TestCase):
    def setUp(self):
        self.client = InventoryClient("https://rspace.example", "key")
        self.client.retrieve_api_results = mock.Mock(return_value=[])

    def test_names_the_record_type_and_the_expected_form(self):
        for method, arg, message in [
            (
                self.client.get_list_of_materials_for_field,
                "SD1413",
                "SD1413 is not an ELN field ID (expected FD123 or 123)",
            ),
            (
                self.client.get_list_of_materials_for_document,
                {"globalId": "FD1413"},
                "FD1413 is not an ELN document ID (expected SD123 or 123)",
            ),
            (
                self.client.get_list_of_materials_for_document,
                "SD12x",
                "SD12x is not an ELN document ID (expected SD123 or 123)",
            ),
        ]:
            with self.subTest(arg=arg):
                with self.assertRaises(ValueError) as raised:
                    method(arg)
                self.assertEqual(message, str(raised.exception))


class CreateListOfMaterialsTest(unittest.TestCase):
    def setUp(self):
        self.client = InventoryClient("https://rspace.example", "key")
        self.client.retrieve_api_results = mock.Mock(return_value={})

    def posted_field_id(self, field):
        self.client.create_list_of_materials(field, "LoM", "SS123")
        return self.client.retrieve_api_results.call_args.kwargs["params"]["elnFieldId"]

    def test_accepts_the_same_field_ids_as_the_getter(self):
        # The server only parses a number: "FD1413" or a dict got a 400
        # "Cannot deserialize value of type java.lang.Long" on the dev stack.
        for field in [1413, "1413", "FD1413", {"id": 1413, "globalId": "FD1413"}]:
            with self.subTest(field=field):
                self.assertEqual(1413, self.posted_field_id(field))

    def test_rejects_ids_of_other_record_types(self):
        for field in ["SD1413", {"id": 1498, "globalId": "SD1498"}]:
            with (
                self.subTest(field=field),
                self.assertRaisesRegex(ValueError, "is not an ELN field ID"),
            ):
                self.client.create_list_of_materials(field, "LoM", "SS123")
        self.client.retrieve_api_results.assert_not_called()
