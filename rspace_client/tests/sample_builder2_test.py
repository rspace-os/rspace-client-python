import unittest

from rspace_client.inv.sample_builder2 import FieldBuilderGenerator

# Field types as the server returns them (lower case), from a template made with
# TemplateBuilder("T", "ml").number("pH").string("comment").
TEMPLATE = {
    "name": "T",
    "fields": [
        {"name": "pH", "type": "number"},
        {"name": "comment", "type": "string"},
    ],
}


class SampleBuilder2Test(unittest.TestCase):
    def setUp(self):
        self.Builder = FieldBuilderGenerator().generate_class(TEMPLATE)

    def test_number_field_rejects_non_numbers(self):
        sample = self.Builder()
        with self.assertRaises(TypeError):
            sample.ph = "not a number"

    def test_number_field_accepts_int_and_float(self):
        sample = self.Builder()
        sample.ph = 7
        sample.ph = 4.7
        self.assertEqual([{"content": "4.7"}, {}], sample.to_field_post())

    def test_deleting_a_field_unsets_it(self):
        sample = self.Builder()
        sample.comment = "x"
        del sample.comment
        self.assertEqual([{}, {}], sample.to_field_post())

    def test_instances_do_not_share_field_values(self):
        first, second = self.Builder(), self.Builder()
        first.comment = "only on first"
        self.assertEqual([{}, {}], second.to_field_post())
        self.assertEqual([{}, {"content": "only on first"}], first.to_field_post())
