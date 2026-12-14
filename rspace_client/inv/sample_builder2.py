#!/usr/bin/env python3
"""
Created on Fri Jan 14 21:43:11 2022

@author: richard
"""

import datetime as dt
import pprint as p
import re
from collections.abc import Callable
from typing import Any

import rspace_client.validators as v


class AbsFieldBuilder:
    """
    Base class of dynamically generated SampleTemplate classes
    """

    # set on each generated class by FieldBuilderGenerator.generate_class
    _fields: list[str]
    _san2field: dict[str, dict[str, Any]]

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}

    def to_field_post(self) -> list[dict[str, Any]]:
        """
         Generates a list of Fields to include in a create_sample POST.

        Returns
        -------
        toPost : list
        An array of FieldPost

        """
        toPost = []
        for f in self._fields:
            if f in self._data:
                f_def = self._san2field[f]
                if f_def["type"].lower() == "choice":
                    toPost.append({"selectedOptions": self._data[f]})
                elif f_def["type"].lower() == "radio":
                    toPost.append({"selectedOptions": [self._data[f]]})
                elif f_def["type"].lower() == "time":
                    toPost.append({"content": self._data[f].strftime("%H:%M")})
                elif f_def["type"].lower() == "date":
                    d = self._data[f]  # not strftime: it drops a year's leading zeros
                    toPost.append(
                        {"content": f"{d.year:04d}-{d.month:02d}-{d.day:02d}"}
                    )

                else:
                    toPost.append({"content": str(self._data[f])})
            else:
                toPost.append({})

        return toPost


def _options(f_def: dict[str, Any]) -> list[Any]:
    """A radio or choice field's options: top-level in API 1.73, under "definition" from 1.74."""
    if "options" in f_def:
        return f_def["options"]
    return (f_def.get("definition") or {}).get("options", [])


class FieldBuilderGenerator:
    """
    Helper class for creating Python classes from SampleTemplates, to help with
    setting field information into Samples.
    """

    def generate_class(self, sample_template: dict[str, Any]) -> type[Any]:
        """
        Generates a Python class where attributes and validation is generated
        from the supplied SampleTemplate dict. The SampleTemplate should be the response from a
        POST to create a new sampleTemplate or a GET to retrieve SampleTemplate by its Id.

        Use of this class helps to provide type-saety and argument validation before submitting
        a create_sample POST to the RSpace server.

        Property names are generated from template field names, converting all characters to lower-case and
        replacing groups of non-alphanumeric characters with '_'.
        Leaing numbers are prefixed with 'n', e.g.

        Sample Template Field Name     ->    Python property name

        pH  -> ph
        Notes and Queries -> notes_and_queries
        5' sequence -> n5_sequence

        Validators and documentation for each property are generated from the fied definition , e.g:
        """

        st_name = sample_template["name"]
        class_atts: dict[str, Any] = {}
        _san2field: dict[str, dict[str, Any]] = {}
        _fields: list[str] = []

        defs = sample_template["fields"]
        for f_def in defs:
            field_name = f_def["name"]

            sanitized_name = FieldBuilderGenerator._sanitize_name(field_name)
            handlers = self._build_handlers(f_def, sanitized_name)

            class_atts[sanitized_name] = property(*handlers)
            _san2field[sanitized_name] = f_def
            _fields.append(sanitized_name)
        self.clazz: type[Any] = type(st_name, (AbsFieldBuilder,), class_atts)
        self.clazz._fields = _fields
        self.clazz._san2field = _san2field
        return self.clazz

    @staticmethod
    def _sanitize_name(name: str) -> str:

        s1 = re.sub(r"[^\w]+", "_", name).lower()
        return re.sub(r"(^\d+)", r"n\1", s1)

    def _get_validator_for_type(self, f_def: dict[str, Any]) -> v.AbsValidator:
        t = f_def["type"].lower()
        if t == "string" or t == "text" or t == "attachment":
            return v.String()
        elif t == "number":
            return v.Number()
        elif t == "radio":
            return v.OneOf(_options(f_def))
        elif t == "choice":
            return v.AllOf(_options(f_def))
        elif t == "date":
            return v.Date()
        elif t == "time":
            return v.Time()
        else:
            return v.AbsValidator()  ## allows anything

    def _get_doc_for_type(self, f_def: dict[str, Any], sanitized_name: str) -> str:
        def basic_doc(n: str, t: str) -> str:
            if f_def["name"] == sanitized_name:
                return f"Property {sanitized_name} of type {t}"
            else:
                return f"Property {sanitized_name} matching sample template field {f_def['name']}"

        n = f_def["name"]
        t = f_def["type"]
        doc = basic_doc(n, t)
        if t.lower() in ("radio", "choice"):
            return doc + f" Options: {', '.join(_options(f_def))}"
        else:
            return doc

    def _build_handlers(
        self, f_def: dict[str, Any], sanitized_name: str
    ) -> tuple[
        Callable[[AbsFieldBuilder], Any],
        Callable[[AbsFieldBuilder, Any], None],
        Callable[[AbsFieldBuilder], None],
        str,
    ]:

        validator = self._get_validator_for_type(f_def)

        def setter(self: AbsFieldBuilder, value: Any) -> None:
            validator.validate(value)
            self._data[sanitized_name] = value

        def getter(self: AbsFieldBuilder) -> Any:
            try:
                return self._data[sanitized_name]
            except KeyError:
                raise AttributeError(sanitized_name) from None

        def deleter(self: AbsFieldBuilder) -> None:
            try:
                del self._data[sanitized_name]
            except KeyError:
                raise AttributeError(sanitized_name) from None

        return (getter, setter, deleter, self._get_doc_for_type(f_def, sanitized_name))


if __name__ == "__main__":
    st = {
        "name": "Enzyme",
        "fields": [
            {"name": "comment", "type": "String"},
            {"name": "pH", "type": "Number"},
            {"name": "source", "type": "Radio", "options": ["Commercial", "Academic"]},
            {"name": "supplier", "type": "Choice", "options": ["NEB", "BM", "Sigma"]},
            {"name": "5' manufacture Date", "type": "Date"},
            {"name": "manufacture Time", "type": "Time"},
            {"name": "Safety Data", "type": "Attachment"},
        ],
    }
    b = FieldBuilderGenerator()
    Enzyme = b.generate_class(st)
    inst = Enzyme()
    inst.source = "Academic"
    inst.ph = 4.3
    inst.comment = "some comment about the enzyme"
    inst.supplier = ["Sigma", "BM"]
    inst.n5_manufacture_date = dt.date(2001, 2, 3)
    inst.manufacture_time = dt.time(12, 34)
    inst.safety_data = "MyPdf"  # a description of the file. Upload the file separately

    p.pprint(inst.to_field_post())
