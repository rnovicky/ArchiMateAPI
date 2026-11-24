"""
BL-51: which relationships ArchiMate 3.2 allows between two concepts, the
table of Appendix B of the specification. The table is Archi's
(app/data/relationships.xml, copied unchanged; licence in
app/data/LICENSE-relationships.txt). Fixed data, read once.

The concepts are the element types of this API, with two differences: both
junction types are Archi's `Junction`, and `Relationship` stands for a
relationship as the source or target of another (BR-6 of the browser).

What the API does with a relationship the table does not allow is the
setting RELATIONSHIP_RULES (3.8.0):

  strict         refused when created or updated, and an import that has one
                 is refused (also a dry run, a replace, a linked file)
  strict-writes  refused when created or updated; an import keeps it, with a
                 warning (the default)
  lenient        kept everywhere, with a warning

Changing an element's type is checked against its relationships the same way.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from fastapi import HTTPException, status

from app.schemas.enums import ElementType, RelationshipType

TABLE = Path(__file__).resolve().parent.parent / "data" / "relationships.xml"

# A relationship as the end of another one.
RELATIONSHIP = "Relationship"

# The letters of the table (Archi's relationships-keys.xml).
_LETTERS = {
    "a": RelationshipType.Access, "c": RelationshipType.Composition, "f": RelationshipType.Flow,
    "g": RelationshipType.Aggregation, "i": RelationshipType.Assignment, "n": RelationshipType.Influence,
    "o": RelationshipType.Association, "r": RelationshipType.Realization, "s": RelationshipType.Specialization,
    "t": RelationshipType.Triggering, "v": RelationshipType.Serving,
}

# The order relationship types are listed in: that of the API's enumeration.
_ORDER = {t.value: i for i, t in enumerate(RelationshipType)}


def table_concept(concept: str) -> str:
    """This API's type of an end as the table names it: both junctions are `Junction`."""
    return "Junction" if concept in (ElementType.AndJunction.value, ElementType.OrJunction.value) else concept


def _load() -> dict[str, dict[str, tuple[str, ...]]]:
    rules: dict[str, dict[str, tuple[str, ...]]] = {}
    for source in ET.parse(TABLE).getroot().iter("source"):
        targets = rules.setdefault(source.get("concept"), {})
        for target in source.iter("target"):
            types = {_LETTERS[letter].value for letter in target.get("relations", "")}
            targets[target.get("concept")] = tuple(sorted(types, key=_ORDER.__getitem__))
    return rules


RULES = _load()

# The concepts a request may name: the element types of this API and `Relationship`.
CONCEPTS: tuple[str, ...] = tuple(t.value for t in ElementType) + (RELATIONSHIP,)


def allowed(source: str, target: str) -> tuple[str, ...]:
    """The relationship types allowed from `source` to `target` (this API's types, or `Relationship`)."""
    return RULES.get(table_concept(source), {}).get(table_concept(target), ())


def is_allowed(relationship_type: str, source: str, target: str) -> bool:
    return relationship_type in allowed(source, target)


# ---------------------------------------------------------------- RELATIONSHIP_RULES (3.8.0)

MODES: tuple[str, ...] = ("strict", "strict-writes", "lenient")


def name(value) -> str:
    """A type as text: the value of an enumeration member (ElementType.Goal -> "Goal")."""
    return getattr(value, "value", value)


def violation(relationship_type: str, source: str, target: str, label: str | None = None) -> str:
    """One line on a relationship the table does not allow; `label` names it (e.g. its XMI identifier)."""
    relationship_type, source, target = name(relationship_type), name(source), name(target)
    allowed_types = ", ".join(allowed(source, target)) or "none"
    who = f"Relationship '{label}': " if label else ""
    return f"{who}{relationship_type} from {source} to {target} is not allowed by ArchiMate (allowed: {allowed_types})."


class RelationshipNotAllowed(HTTPException):
    """422 RELATIONSHIP_NOT_ALLOWED; `details` lists every relationship concerned."""

    code = "RELATIONSHIP_NOT_ALLOWED"

    def __init__(self, message: str, details: list[str]) -> None:
        super().__init__(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=message)
        self.details = details


def judge_write(mode: str, problems: list[str], what: str) -> list[str]:
    """
    A create or update (`what` says which) that leaves the relationships in `problems` not allowed:
    refused in the strict modes, else the warnings to answer with.
    """
    if problems and mode != "lenient":
        raise RelationshipNotAllowed(
            f"{what} would leave {len(problems)} relationship(s) that ArchiMate does not allow "
            f"(RELATIONSHIP_RULES={mode}).", problems)
    return problems


def judge_import(mode: str, problems: list[str], warnings: list[str]) -> None:
    """An import with relationships the table does not allow: refused when strict, else a warning each."""
    if problems and mode == "strict":
        raise RelationshipNotAllowed(
            f"The file has {len(problems)} relationship(s) that ArchiMate does not allow (RELATIONSHIP_RULES=strict).",
            problems)
    warnings.extend(problems)
