#!/usr/bin/env python3
"""
Created on Mon Oct  4 19:10:42 2021

@author: richard
"""

import datetime as dt
import time
import unittest

import rspace_client.validators as v


class ValidatorTest(unittest.TestCase):
    def test_validate_string(self):
        validator = v.String()
        validator.validate("hello")
        validator.validate("")
        validator.validate("")
        self.assertRaises(TypeError, validator.validate, 22)
        self.assertRaises(TypeError, validator.validate, dict())

    def test_validate_number(self):
        validator = v.Number()
        validator.validate(12)
        validator.validate(-3.4)
        validator.validate(3.2e10)
        self.assertRaises(TypeError, validator.validate, "Hello")
        self.assertRaises(TypeError, validator.validate, dict())

    def test_number_text_with_a_leading_zero_follows_the_servers_octal_rule(self):
        # The server reads a leading 0 followed by a digit, with no ".", as
        # octal. Every value here was posted to a number field on the dev stack.
        refused = ["08", "09", "0128", "-09", "+09", "09e2", "07e2", "0127e1"]
        accepted = [
            "0",
            "00",
            "007",
            "0127",
            "-07",
            "-0127",
            "09.5",
            "00.0",
            "007.0",
            "0e1",
            "0.5",
            ".5",
        ]
        for text in refused:
            with self.subTest(text=text):
                self.assertRaisesRegex(
                    TypeError, "read as octal", v.Number().validate, text
                )
        for text in accepted:
            with self.subTest(text=text):
                v.Number().validate(text)

    def test_long_malformed_number_text_is_rejected_quickly(self):
        # Backtracking that grows with the square of the length took seconds here.
        start = time.perf_counter()
        self.assertRaises(TypeError, v.Number().validate, "1" * 20000 + "x")
        self.assertLess(time.perf_counter() - start, 0.5)

    def test_validate_all_of(self):
        validator = v.AllOf(["a", "b", "c"])
        validator.validate(["a"])
        validator.validate(["a", "c"])
        validator.validate(["a", "b", "c"])
        validator.validate([])  # no choice is fine

        self.assertRaises(TypeError, validator.validate, 2.3)
        self.assertRaises(TypeError, validator.validate, {})

    def test_validate_one_of(self):
        validator = v.OneOf(["a", "b", "c"])
        validator.validate("a")
        self.assertRaises(TypeError, validator.validate, 2.3)
        self.assertRaises(TypeError, validator.validate, ["a"])
        self.assertRaises(TypeError, validator.validate, [])
        self.assertRaises(TypeError, validator.validate, "x")

    def test_validate_date(self):
        validator = v.Date()
        dtime = dt.datetime(2011, 1, 22, 2, 30)
        validator.validate(dtime)
        validator.validate(dt.date(2011, 1, 22))

    def test_validate_time(self):
        validator = v.Time()
        dtime = dt.datetime(2011, 1, 22, 2, 30)
        validator.validate(dtime)
        validator.validate(dt.time(11, 30))
        with self.assertRaisesRegex(TypeError, "a datetime or time"):
            validator.validate(dt.date(2011, 1, 22))

    def test_validate_uri(self):
        validator = v.URL()
        validator.validate("https://www.google.com")

        self.assertRaises(TypeError, validator.validate, "aa://www.goog[le.com:XXXX")

    def test_unparseable_uri_error_names_the_value(self):
        with self.assertRaisesRegex(TypeError, r"'http://\[::1' could not be parsed"):
            v.URL().validate("http://[::1")
