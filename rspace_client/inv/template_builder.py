"""
Define SampleTemplates and InstrumentTemplates using a Builder pattern
"""

import datetime as dt
import numbers
from typing import Any, TypeVar
from urllib.parse import urlparse

from rspace_client.inv.inv import RelationType
from rspace_client.inv.quantity_unit import QuantityUnit

# Lets the chaining methods return the subclass they were called on, so
# TemplateBuilder(...).string(...).build() type-checks (typing.Self needs 3.11).
_FDB = TypeVar("_FDB", bound="FieldDefinitionBuilder")


class FieldDefinitionBuilder:
    """
    Base class providing methods to define the fields of an Inventory template
    (SampleTemplate or InstrumentTemplate) prior to POSTing to RSpace.
    """

    numeric = int | float

    def __init__(self) -> None:
        self.fields: list[dict[str, Any]] = []

    def _set_name(self, name: str, f_type: str) -> dict[str, Any]:
        if len(name) == 0:
            raise ValueError("Name cannot be empty or None")
        return {"name": name, "type": f_type}

    def radio(
        self: _FDB, name: str, options: list, selected: str | None = None
    ) -> _FDB:
        """
        Parameters
        ----------
        name : str
            The field name.
        options : List
            A list of radio options.
        selected : str, optional
            An optional string indicating a radio option that should be selected
            by default. If this string is not in the 'options' List, it will be ignored

        """
        f = self._set_name(name, "Radio")
        f["definition"] = {"options": options}

        if selected is not None and len(selected) > 0 and selected in options:
            f["selectedOptions"] = [selected]

        self.fields.append(f)
        return self

    def choice(
        self: _FDB, name: str, options: list, selected: list | None = None
    ) -> _FDB:
        """
        Parameters
        ----------
        name : str
            The field name.
        options : List
            A list of choice options.
        selected : List, optional
            An optional list of options that should be selected. If items in
            this list are not in the 'options' List, they will be ignored

        """
        f = self._set_name(name, "Choice")

        f["definition"] = {"options": options}

        if selected is not None and len(selected) > 0:
            selected = [x for x in selected if x in options]
            if len(selected) > 0:
                f["selectedOptions"] = selected

        self.fields.append(f)
        return self

    def string(self: _FDB, name: str, default: str | None = None) -> _FDB:
        f = self._set_name(name, "String")
        if default is not None:
            f["content"] = default
        self.fields.append(f)
        return self

    def text(self: _FDB, name: str, default: str | None = None) -> _FDB:
        f = self._set_name(name, "Text")
        if default is not None:
            f["content"] = default
        self.fields.append(f)
        return self

    def number(self: _FDB, name: str, default: numeric | None = None) -> _FDB:
        """
        Parameters
        ----------
        name : str
            The field's name.
        default : numeric, optional
            A default numeric value for the field.

        Raises
        ------
        ValueError
            if default value is not a number (integer or float).

        Returns
        -------
        This object for chaining

        """
        f = self._set_name(name, "Number")
        if default is not None:
            if isinstance(default, numbers.Number):
                f["content"] = default
            else:
                raise ValueError(f"Numeric field requires number but was '{default}'")
        self.fields.append(f)

        return self

    ## TODO date, time, URI, attachment?

    def date(
        self: _FDB, name: str, isodate: dt.date | dt.datetime | str | None = None
    ) -> _FDB:
        """

        Parameters
        ----------
        name : str
            The field name.
        isodate : Union[dt.date, dt.datetime, str]
            Either a datetime.dateime, a datetime.date, or an ISO-8601 string.
        Raises
        ------
        ValueError
            if string  value is not an ISO8601 date (e.g. 2022-01-27)

        Returns
        -------
        This object for chaining

        """
        f = self._set_name(name, "Date")
        defaultDate = None
        ## these conditions must be in order
        if isodate is not None:
            if isinstance(isodate, dt.datetime):
                defaultDate = isodate.date().isoformat()
            elif isinstance(isodate, dt.date):
                defaultDate = isodate.isoformat()
            elif isinstance(isodate, str):
                defaultDate = (
                    dt.datetime.strptime(isodate, "%Y-%m-%d").date().isoformat()
                )
        if defaultDate is not None:
            f["content"] = defaultDate
        self.fields.append(f)
        return self

    def time(
        self: _FDB, name: str, isotime: dt.date | dt.time | str | None = None
    ) -> _FDB:
        """

        Parameters
        ----------
        name : str
            The field name.
        isodate : Union[dt.time, dt.datetime, str]
            Either a datetime.datetime, a datetime.time, or an ISO-8601 string.
        Raises
        ------
        ValueError
            if string  value is not an ISO8601 time (e.g. 12:05:36)

        Returns
        -------
        This object for chaining

        """
        f = self._set_name(name, "Time")
        defaultTime = None
        if isotime is not None:
            ## these conditions must be in order
            if isinstance(isotime, dt.datetime):
                defaultTime = isotime.time().isoformat()
            elif isinstance(isotime, dt.time):
                defaultTime = isotime.isoformat()
            elif isinstance(isotime, str):
                defaultTime = dt.time.fromisoformat(isotime).isoformat()
        if defaultTime is not None:
            f["content"] = defaultTime
        self.fields.append(f)
        return self

    def attachment(self: _FDB, name: str, desc: str | None = None) -> _FDB:
        """
        Parameters
        ----------
        name : str
            The field name.
        desc : str, optional
           An optional default description of the file to upload.

        Returns
        -------
        This object for chaining

        """
        f = self._set_name(name, "Attachment")
        if desc is not None and len(desc) > 0 and len(str.strip(desc)) > 0:
            f["content"] = desc
        self.fields.append(f)
        return self

    def uri(self: _FDB, name: str, uri: str | None = None) -> _FDB:
        """
        Parameters
        ----------
        name : str
            The field name.
        uri : str, optional
           An optional default URI

        Returns
        -------
        This object for chaining
        Raises
        ------
        ValueError if URI is not parsable into a URI

        """
        f = self._set_name(name, "Uri")
        if uri is not None and len(uri) > 0 and len(str.strip(uri)) > 0:
            try:
                urlparse(uri)
            except ValueError as e:
                raise ValueError(f"{uri!r} could not be parsed as a URI") from e
            f["content"] = uri
        self.fields.append(f)
        return self

    def link(
        self: _FDB,
        name: str,
        allowed_relation_types: list | None = None,
        mandatory: bool = False,
    ) -> _FDB:
        """
        Defines a Link field: samples created from this template hold typed,
        versioned links to other records.

        Parameters
        ----------
        name : str
            The field name.
        allowed_relation_types : List, optional
            An optional whitelist of permitted relationship types, each a
            :class:`RelationType` or a raw string. Empty or None means all
            relationship types are allowed.
        mandatory : bool, optional
            Whether samples created from this template must set this link.
            The default is False.

        Returns
        -------
        This object for chaining

        Raises
        ------
        ValueError if any supplied relationship type is not a known value.
        """
        f = self._set_name(name, "Link")
        if allowed_relation_types:
            whitelist = []
            for rt in allowed_relation_types:
                if isinstance(rt, RelationType):
                    whitelist.append(rt.value)
                elif RelationType.is_valid(rt):
                    whitelist.append(rt)
                else:
                    raise ValueError(f"{rt!r} is not a known relationship type")
            f["allowedRelationTypes"] = whitelist
        f["mandatory"] = mandatory
        self.fields.append(f)
        return self

    def field_count(self) -> int:
        return len(self.fields)

    def _fields(self) -> list[dict[str, Any]]:
        return self.fields


class TemplateBuilder(FieldDefinitionBuilder):
    """
    Define a SampleTemplate prior to POSTing to RSpace.
    A SampleTemplate only  requires a name and a default unit to be defined.
    The default unit is supplied as a String from a permitted list in class QuantityUnit. E.g. 'ml', 'g'.
    """

    def __init__(
        self, name: str, defaultUnit: str, description: str | None = None
    ) -> None:
        super().__init__()
        if not QuantityUnit.is_supported_unit(defaultUnit):
            raise ValueError(
                f"{defaultUnit} must be a label of a supported unit in QuantityUnit"
            )
        self.name = name
        self.qu = QuantityUnit.of(defaultUnit)
        if description is not None:
            self.description = description

    def build(self) -> dict:
        d = {"name": self.name, "defaultUnitId": self.qu["id"], "fields": self.fields}
        if hasattr(self, "description"):
            d["description"] = self.description
        return d


class InstrumentTemplateBuilder(FieldDefinitionBuilder):
    """
    Define an InstrumentTemplate prior to POSTing to RSpace.
    An InstrumentTemplate only requires a name to be defined; unlike a SampleTemplate
    it has no default unit.
    """

    def __init__(self, name: str, description: str | None = None) -> None:
        super().__init__()
        self.name = name
        if description is not None:
            self.description = description

    def build(self) -> dict:
        d = {"name": self.name, "fields": self.fields}
        if hasattr(self, "description"):
            d["description"] = self.description
        return d
