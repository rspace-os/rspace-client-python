import datetime as dt
import decimal
import numbers
import re
import sys
from collections.abc import Collection
from typing import Any, NoReturn
from urllib.parse import urlparse


class AbsValidator:
    def validate(self, item: Any) -> None:
        pass

    def raise_type_error(self, value: Any, expected_type: str) -> NoReturn:
        raise TypeError(f"Expected {value!r} to be {expected_type}")


# The number text RSpace accepts in a number field (checked against the server):
# optional sign, digits with an optional decimal point, optional exponent, or ""
# for an empty field. It rejects nan, inf, "True", "1_000", "1,5" and surrounding spaces.
# The point and its digits are one group: "\d+\.?\d*" splits a digit run many ways
# and backtracks quadratically on long malformed text.
_NUMBER_TEXT = re.compile(r"([+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?)?", re.ASCII)
# The server parses number text with commons-lang's NumberUtils.isCreatable,
# which reads a leading 0 followed by a digit, with no ".", as octal: then only
# the digits 0-7 may follow, so "09", "0128" and "07e2" are refused while "007",
# "0127", "09.5" and "0e1" are not (checked on the dev stack).
_READ_AS_OCTAL = re.compile(r"[+-]?0\d[^.]*", re.ASCII)
_OCTAL = re.compile(r"[+-]?0[0-7]*", re.ASCII)


class Number(AbsValidator):
    """
    Accepts a real number (int, float, Decimal, numpy numbers) or a string
    holding one, as long as its text, which is what gets posted, is a number
    the server accepts. Rejects bool, nan and infinity.
    """

    def validate(self, value: Any) -> None:
        if isinstance(value, bool) or not isinstance(
            value, (numbers.Real, decimal.Decimal, str)
        ):
            self.raise_type_error(value, "a finite number or a string holding one")
        try:
            text = str(value)
        except ValueError:  # an int longer than Python will print
            limit = sys.get_int_max_str_digits()
            raise TypeError(f"Expected a number of at most {limit} digits") from None
        if not _NUMBER_TEXT.fullmatch(text):
            self.raise_type_error(value, "a finite number or a string holding one")
        if _READ_AS_OCTAL.fullmatch(text) and not _OCTAL.fullmatch(text):
            self.raise_type_error(
                value,
                "a number the server accepts: a leading 0 followed by a digit is "
                "read as octal, so only 0-7 may follow (add a '.' or drop the 0)",
            )


class String(AbsValidator):
    def validate(self, value: Any) -> None:
        if not isinstance(value, str):
            self.raise_type_error(value, "a string")


class Date(AbsValidator):
    def validate(self, value: Any) -> None:
        if not isinstance(value, dt.date) and not isinstance(value, dt.datetime):
            self.raise_type_error(value, "a datetime or date")


class Time(AbsValidator):
    def validate(self, value: Any) -> None:
        if not isinstance(value, dt.datetime) and not isinstance(value, dt.time):
            self.raise_type_error(value, "a datetime or time")


class URL(AbsValidator):
    def validate(self, item: Any) -> None:
        if isinstance(item, str):
            try:
                urlparse(item)
            except ValueError as e:
                raise TypeError(f"{type(item)} {item!r} could not be parsed") from e

        else:
            self.raise_type_error(item, "a URI string")


class OneOf(AbsValidator):
    """
    Validates that argument is one of a list of items passed into constructor
    """

    def __init__(self, options: Collection[str]) -> None:
        self.options = options

    def validate(self, value: Any) -> None:
        if not isinstance(value, str) or value not in self.options:
            self.raise_type_error(value, f"to be one of [{', '.join(self.options)}]")


class AllOf(AbsValidator):
    """
    Validates that all items in the argument  are in the list of items passed into constructor
    """

    def __init__(self, options: Collection[str]) -> None:
        self.options = options

    def validate(self, chosen: Any) -> None:
        if not isinstance(chosen, list) or not all([c in self.options for c in chosen]):
            raise TypeError(
                f"Expected all chosen items {chosen!r} to be in [{', '.join(self.options)}]"
            )  # -*- coding: utf-8 -*-
