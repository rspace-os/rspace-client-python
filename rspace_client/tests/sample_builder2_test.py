import datetime as dt
import decimal
import fractions
import numbers
import sys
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


class NumberFieldServerFormatTest(unittest.TestCase):
    """Number fields take what the server accepts (checked on the dev stack:
    '+5', '.5', '5.', '-1.5e-3', '1E+3', '007', '' accepted; 'True', 'nan', 'inf',
    'NaN', 'Infinity', '1_000', '1,5', ' 4.7 ' rejected) and post it unchanged."""

    def setUp(self):
        self.sample = FieldBuilderGenerator().generate_class(TEMPLATE)()

    def test_accepts_numbers_and_numeric_strings_the_server_accepts(self):

        for value, posted in [
            (7, "7"),
            (4.7, "4.7"),
            (-0.0015, "-0.0015"),
            (decimal.Decimal("1.5"), "1.5"),
            (decimal.Decimal("1E+3"), "1E+3"),
            ("4.7", "4.7"),
            ("+5", "+5"),
            (".5", ".5"),
            ("5.", "5."),
            ("-1.5e-3", "-1.5e-3"),
            ("007", "007"),
            ("", ""),
        ]:
            with self.subTest(value=value):
                self.sample.ph = value
                self.assertEqual({"content": posted}, self.sample.to_field_post()[0])

    def test_rejects_values_the_server_rejects(self):

        for value in [
            True,
            False,
            float("nan"),
            float("inf"),
            decimal.Decimal("NaN"),
            fractions.Fraction(1, 2),
            "True",
            "nan",
            "NaN",
            "Infinity",
            "1_000",
            "1,5",
            " 4.7 ",
            "٤",  # Arabic-Indic 4: the server reads ASCII digits only
            "４.７",  # fullwidth 4.7
            "abc",
            None,
            [4.7],
        ]:
            with self.subTest(value=value), self.assertRaises(TypeError):
                self.sample.ph = value

    def test_accepts_types_registered_as_numbers(self):
        # numpy registers its scalar types with the numbers ABCs; this stands in
        # for np.int64 so the test runs without numpy.
        class RegisteredInt:
            def __str__(self):
                return "3"

        numbers.Integral.register(RegisteredInt)
        self.sample.ph = RegisteredInt()
        self.assertEqual({"content": "3"}, self.sample.to_field_post()[0])

    @unittest.skipUnless(
        hasattr(sys, "set_int_max_str_digits"), "no limit before Python 3.10.7"
    )
    def test_rejects_an_int_too_long_to_print(self):
        self.addCleanup(sys.set_int_max_str_digits, sys.get_int_max_str_digits())
        sys.set_int_max_str_digits(640)
        with self.assertRaisesRegex(TypeError, "at most 640 digits"):
            self.sample.ph = 10**700


class UnsetFieldTest(unittest.TestCase):
    def setUp(self):
        self.sample = FieldBuilderGenerator().generate_class(TEMPLATE)()

    def test_reading_or_deleting_an_unset_field_raises_attribute_error(self):
        with self.assertRaises(AttributeError):
            _ = self.sample.ph
        with self.assertRaises(AttributeError):
            del self.sample.ph
        self.assertIsNone(getattr(self.sample, "ph", None))
        self.assertFalse(hasattr(self.sample, "ph"))
        self.sample.ph = 7
        self.assertTrue(hasattr(self.sample, "ph"))


class TimeFieldTest(unittest.TestCase):
    def test_time_posts_as_two_digit_hours_and_minutes(self):
        # The server accepts only HH:mm: it rejects "9:5" and "9:05" (checked on the dev stack).

        Builder = FieldBuilderGenerator().generate_class(
            {"name": "T", "fields": [{"name": "t", "type": "time"}]}
        )
        sample = Builder()
        for value in [dt.time(9, 5), dt.datetime(2026, 1, 2, 9, 5)]:
            with self.subTest(value=value):
                sample.t = value
                self.assertEqual([{"content": "09:05"}], sample.to_field_post())


class DateFieldTest(unittest.TestCase):
    def test_date_posts_as_year_month_day(self):
        # The server accepts only yyyy-MM-dd: it rejects "2026-01-02 09:05:00".
        Builder = FieldBuilderGenerator().generate_class(
            {"name": "T", "fields": [{"name": "d", "type": "date"}]}
        )
        sample = Builder()
        for value, posted in [
            (dt.date(2026, 1, 2), "2026-01-02"),
            (dt.datetime(2026, 1, 2, 9, 5), "2026-01-02"),
            (dt.date(5, 1, 2), "0005-01-02"),  # the server refuses "5-01-02"
        ]:
            with self.subTest(value=value):
                sample.d = value
                self.assertEqual([{"content": posted}], sample.to_field_post())


class OptionFieldLayoutTest(unittest.TestCase):
    """Radio and choice options come in two layouts: top-level "options" (API 1.73)
    or "definition": {"options": ...} (1.74 on, what the server returns today)."""

    LAYOUTS = {
        "options": lambda opts: {"options": opts},
        "definition": lambda opts: {"definition": {"options": opts}},
    }

    def build(self, layout, radio="radio", choice="choice"):
        make = self.LAYOUTS[layout]
        return FieldBuilderGenerator().generate_class(
            {
                "name": "T",
                "fields": [
                    {"name": "r", "type": radio, **make(["a", "b"])},
                    {"name": "c", "type": choice, **make(["x", "y"])},
                ],
            }
        )()

    def test_null_definition_means_no_options(self):
        # The server sends "definition": null on fields that have no options.
        for field_type in ["radio", "choice"]:
            with self.subTest(type=field_type):
                Builder = FieldBuilderGenerator().generate_class(
                    {
                        "name": "T",
                        "fields": [
                            {"name": "f", "type": field_type, "definition": None}
                        ],
                    }
                )
                self.assertIn("Options: ", Builder.f.__doc__)

    def test_options_are_read_from_either_layout_and_either_case(self):
        # The server sends lower case; hand-written definitions often capitalise.
        cases = [
            (lay, r, c)
            for lay in self.LAYOUTS
            for r, c in [("radio", "choice"), ("Radio", "Choice")]
        ]
        for layout, radio, choice in cases:
            with self.subTest(layout=layout, type=radio):
                sample = self.build(layout, radio, choice)
                self.assertIn("Options: a, b", type(sample).r.__doc__)
                self.assertIn("Options: x, y", type(sample).c.__doc__)
                sample.r = "b"
                sample.c = ["x", "y"]
                self.assertEqual(
                    [{"selectedOptions": ["b"]}, {"selectedOptions": ["x", "y"]}],
                    sample.to_field_post(),
                )
                with self.assertRaises(TypeError):
                    sample.r = "z"
                with self.assertRaises(TypeError):
                    sample.c = ["x", "z"]


class TemplateBuilderRoundTripTest(unittest.TestCase):
    def test_a_template_builder_template_generates_a_class(self):
        from rspace_client.inv.template_builder import TemplateBuilder

        template = (
            TemplateBuilder("T", "ml")
            .radio("r", ["a", "b"])
            .choice("c", ["x", "y"])
            .build()
        )
        sample = FieldBuilderGenerator().generate_class(template)()
        sample.r = "a"
        sample.c = ["y"]
        self.assertEqual(
            [{"selectedOptions": ["a"]}, {"selectedOptions": ["y"]}],
            sample.to_field_post(),
        )
