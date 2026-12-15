import unittest

from rspace_client.client_base import ClientBase


class NumericRecordIdTest(unittest.TestCase):
    def test_numeric_part_of_an_id_or_global_id(self):
        for global_id in [1498, "1498", "SD1498", "sd1498"]:
            with self.subTest(global_id=global_id):
                self.assertEqual(1498, ClientBase._get_numeric_record_id(global_id))

    def test_not_an_id(self):
        for global_id in ["", "SD", "S1498", "SD14x", "1498SD", None]:
            with (
                self.subTest(global_id=global_id),
                self.assertRaisesRegex(ValueError, "is not a valid global ID"),
            ):
                ClientBase._get_numeric_record_id(global_id)

    def test_prefix_accepts_that_prefix_or_a_plain_number(self):
        for global_id in [1498, "1498", "SD1498", "sd1498"]:
            with self.subTest(global_id=global_id):
                self.assertEqual(
                    1498, ClientBase._get_numeric_record_id(global_id, prefix="SD")
                )

    def test_prefix_rejects_other_global_ids(self):
        for global_id in ["FD1498", "fd1498", "GL1498"]:
            with (
                self.subTest(global_id=global_id),
                self.assertRaisesRegex(
                    ValueError, f"{global_id} is not a global ID starting with SD"
                ),
            ):
                ClientBase._get_numeric_record_id(global_id, prefix="SD")
