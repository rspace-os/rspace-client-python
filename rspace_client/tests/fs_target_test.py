import unittest

from rspace_client.fs.base import Target


class TargetRequireTest(unittest.TestCase):
    def test_require_returns_the_field(self):
        target = Target("field", gid="SF1", parent_gid="SD2", field_gid="SF1")
        self.assertEqual("SF1", target.require_gid())
        self.assertEqual("SD2", target.require_parent_gid())
        self.assertEqual("SF1", target.require_field_gid())
        self.assertEqual(
            "samples", Target("section", section="samples").require_section()
        )

    def test_require_names_the_missing_field_and_kind(self):
        with self.assertRaisesRegex(RuntimeError, "a 'root' target has no gid"):
            Target("root").require_gid()
