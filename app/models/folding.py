"""
BL-54 (3.13.1): the folded copies of the texts that are searched: names and
documentation of elements, relationships and views, and property values,
each as str.casefold() of the text, set whenever the ORM writes the row.

Why: SQLite folds only ASCII letters, so the predicates (app/services/
predicates.py) called a Python function from SQL for every row they looked
at. Under load each of those calls waits for the interpreter, and a search
over a model of a thousand elements took seconds while others worked. On
the folded columns the search runs inside SQLite. Every write of these rows
goes through the ORM (imports, the changes endpoint, the single endpoints).
"""

from __future__ import annotations

from sqlalchemy import event

from app.models.element import Element
from app.models.property_value import PropertyValue
from app.models.relationship import Relationship
from app.models.view import View

# The folded columns of each class: {folded column: the column it copies}.
FOLDED = {
    Element: {"name_folded": "name", "documentation_folded": "documentation"},
    Relationship: {"name_folded": "name", "documentation_folded": "documentation"},
    View: {"name_folded": "name", "documentation_folded": "documentation"},
    PropertyValue: {"value_folded": "value"},
}
FOLDED_COLUMNS = {column for columns in FOLDED.values() for column in columns}


def fold(text: str | None) -> str | None:
    return text.casefold() if isinstance(text, str) else None


def _keep(columns: dict[str, str]):
    def keep(_mapper, _connection, target) -> None:
        for folded, source in columns.items():
            setattr(target, folded, fold(getattr(target, source)))
    return keep


for _cls, _columns in FOLDED.items():
    event.listen(_cls, "before_insert", _keep(_columns))
    event.listen(_cls, "before_update", _keep(_columns))
