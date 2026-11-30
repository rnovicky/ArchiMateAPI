"""
SQL predicates for text matching and for property filters, shared by the
search and by the list filters.

Text is compared without regard to case, for every letter and not for ASCII
only, and the search text is taken literally: `%` and `_` in it are not
wildcards.

* SQLite's own LIKE and lower() fold ASCII letters only. app/database.py
  registers a `casefold` function (Python's str.casefold) on every SQLite
  connection, and the predicates here call it on both sides.
* On MariaDB the same expression is written with LOWER(). Its default
  collations already ignore case, and most of them ignore accents as well, so
  `ucet` finds `Účet` there and does not on SQLite.
"""

from __future__ import annotations

from typing import Optional

from sqlalchemy import Float, String, and_, exists, false, or_
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.sql.elements import ColumnElement
from sqlalchemy.sql.functions import GenericFunction

from app.models.element import Element
from app.models.property_definition import PropertyDefinition
from app.models.property_value import PropertyValue
from app.models.relationship import Relationship
from app.models.view import View

_ESCAPE = "\\"

# A word in a name starts after one of these characters.
WORD_SEPARATORS = (" ", "-", "_", ".", "(", "[")


class casefold(GenericFunction):
    """casefold(text): rendered as it is on SQLite, as LOWER(text) elsewhere."""

    type = String()
    inherit_cache = True


@compiles(casefold)
def _casefold_default(element, compiler, **kw):
    return f"LOWER({compiler.process(element.clauses, **kw)})"


@compiles(casefold, "sqlite")
def _casefold_sqlite(element, compiler, **kw):
    return f"casefold({compiler.process(element.clauses, **kw)})"


class as_number(GenericFunction):
    """
    as_number(text): the text as a number, or NULL when it is not written as
    one (digits, optionally a minus sign and a decimal point). A registered
    function on SQLite (app/database.py), an expression elsewhere.
    """

    type = Float()
    inherit_cache = True


@compiles(as_number)
def _as_number_default(element, compiler, **kw):
    text = compiler.process(element.clauses, **kw)
    return f"(CASE WHEN {text} REGEXP '^-?[0-9]+([.][0-9]+)?$' THEN CAST({text} AS DECIMAL(38,10)) END)"


@compiles(as_number, "sqlite")
def _as_number_sqlite(element, compiler, **kw):
    return f"as_number({compiler.process(element.clauses, **kw)})"


def escape_like(text: str) -> str:
    """`text` as a LIKE pattern that matches exactly these characters."""
    return (
        text.replace(_ESCAPE, _ESCAPE * 2)
        .replace("%", _ESCAPE + "%")
        .replace("_", _ESCAPE + "_")
    )


# `folded=True` (3.13.1, BL-54): the column holds casefold() of the text already (app/models/folding.py), so
# SQLite compares inside the database, without calling Python for each row. The search text is folded here,
# in SQL: a constant, which SQLite works out once per statement.

def _fold(column, folded: bool):
    return column if folded else casefold(column)


def _like(column, pattern: str, folded: bool = False) -> ColumnElement[bool]:
    return _fold(column, folded).like(casefold(pattern), escape=_ESCAPE)


def equals(column, text: str, folded: bool = False) -> ColumnElement[bool]:
    return _fold(column, folded) == casefold(text)


def contains(column, text: str, folded: bool = False) -> ColumnElement[bool]:
    return _like(column, f"%{escape_like(text)}%", folded)


def starts_with(column, text: str, folded: bool = False) -> ColumnElement[bool]:
    return _like(column, f"{escape_like(text)}%", folded)


def word_starts_with(column, text: str, folded: bool = False) -> ColumnElement[bool]:
    """A word of the column's text, other than the first, starts with `text`."""
    escaped = escape_like(text)
    return or_(*(_like(column, f"%{escape_like(sep)}{escaped}%", folded) for sep in WORD_SEPARATORS))


# Which column of `properties` names the owner, per kind of owner.
_OWNER_COLUMN = {
    Element: PropertyValue.element_id,
    Relationship: PropertyValue.relationship_id,
    View: PropertyValue.view_id,
}


def has_property(
    owner,
    *,
    name: str | None = None,
    value_equals: str | None = None,
    value_contains: str | None = None,
) -> ColumnElement[bool]:
    """
    True for a row of `owner` (Element, Relationship or View) that has a
    property value meeting every condition given: the definition's name, the
    whole value, a part of the value. An EXISTS, so a row with several
    matching values is still one row.
    """
    conditions = [_OWNER_COLUMN[owner] == owner.id]
    if name is not None:
        conditions.append(PropertyValue.property_definition_id == PropertyDefinition.id)
        conditions.append(equals(PropertyDefinition.name, name))
    if value_equals is not None:
        conditions.append(equals(PropertyValue.value_folded, value_equals, folded=True))
    if value_contains is not None:
        conditions.append(contains(PropertyValue.value_folded, value_contains, folded=True))
    return exists().where(and_(*conditions))


PROPERTY_OPS = ("eq", "ne", "contains", "gt", "lt", "exists", "missing")
# The operations that compare with nothing.
PROPERTY_OPS_WITHOUT_VALUE = ("exists", "missing")
_NUMERIC_TYPES = ("number", "currency")


def _to_float(text: str) -> Optional[float]:
    try:
        return float(text)
    except ValueError:
        return None


def element_property_condition(owner, body) -> Optional[ColumnElement[bool]]:
    """
    3.29.0: the condition of a request's `property` (one condition) and `properties` (groups: every condition of at
    least one group), both when both are given; None when neither is.
    """
    from sqlalchemy import and_, or_

    parts = []
    single = getattr(body, "property", None)
    if single is not None:
        parts.append(property_condition(owner, single.name, single.op, single.value))
    groups = getattr(body, "properties", None)
    if groups:
        parts.append(or_(*[and_(*[property_condition(owner, c.name, c.op, c.value) for c in group])
                           for group in groups if group]))
    if not parts:
        return None
    return parts[0] if len(parts) == 1 else and_(*parts)


def property_condition(owner, name: str, op: str = "eq", value: Optional[str] = None) -> ColumnElement[bool]:
    """
    True for a row of `owner` whose property `name` meets the condition:

    * `exists`: it has a value;
    * `missing`: it has no value; the opposite of `exists`;
    * `eq`: a value equals `value`, without regard to case;
    * `ne`: no value equals `value`; the opposite of `eq`, so it is also
      true for a row that does not have the property;
    * `contains`: a value contains `value`, without regard to case;
    * `gt`, `lt`: a value is greater or less than `value`. For a property
      of type number or currency both are compared as numbers, and a value
      that is not a number does not match. For any other type they are
      compared as text, which orders ISO dates and times correctly.
    """
    conditions = [
        _OWNER_COLUMN[owner] == owner.id,
        PropertyValue.property_definition_id == PropertyDefinition.id,
        equals(PropertyDefinition.name, name),
    ]
    if op in ("eq", "ne"):
        conditions.append(equals(PropertyValue.value_folded, value, folded=True))
    elif op == "contains":
        conditions.append(contains(PropertyValue.value_folded, value, folded=True))
    elif op in ("gt", "lt"):
        def compare(left, right):
            return left > right if op == "gt" else left < right

        number = _to_float(value)
        numeric = PropertyDefinition.data_type.in_(_NUMERIC_TYPES)
        as_numbers = and_(numeric, compare(as_number(PropertyValue.value), number)) if number is not None else false()
        as_text = and_(~numeric, compare(casefold(PropertyValue.value), casefold(value)))
        conditions.append(or_(as_numbers, as_text))
    found = exists().where(and_(*conditions))
    return ~found if op in ("ne", "missing") else found
