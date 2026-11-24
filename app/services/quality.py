"""
HLP-10: the model quality report. Each check finds the items of a model that
are probably unfinished or wrong; none of them is an error by the exchange
format. The checks read ids and names only, and sort in Python, so that the
order (by name without regard to case, then id) is the same on SQLite and
MariaDB.
"""

from __future__ import annotations

from typing import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.element import Element
from app.models.node import Node
from app.models.organization import Organization
from app.models.relationship import Relationship
from app.models.view import View
from app.services import rules
from app.services.summaries import element_summary, relationship_summary

# The checks, in the order they are answered (RUN below holds what each does).
CHECKS = (
    "elementsInNoView",
    "elementsWithoutRelationships",
    "unfiledElements",
    "unfiledRelationships",
    "unfiledViews",
    "duplicateNames",
    "emptyViews",
    "emptyLabels",
    "relationshipsNotAllowed",
)


def _name_key(item: dict) -> tuple:
    name = item.get("name")
    return (name is None or not name.strip(), (name or "").strip().casefold(), item["id"])


def _view_summary(row) -> dict:
    return {"id": row.id, "xmiIdentifier": row.xmi_identifier, "name": row.name, "viewpoint": row.viewpoint}


def _elements_where(db: Session, model_id: int, *conditions) -> list[dict]:
    rows = db.execute(
        select(Element.id, Element.xmi_identifier, Element.type, Element.name)
        .where(Element.model_id == model_id, *conditions)
    ).all()
    return sorted((element_summary(r) for r in rows), key=_name_key)


def elements_in_no_view(db: Session, model_id: int) -> list[dict]:
    """Elements that no node of any view shows, as its element or as the concept of a label."""
    shown = select(Node.element_ref_id).where(Node.model_id == model_id, Node.element_ref_id.is_not(None))
    named = select(Node.concept_ref_element_id).where(
        Node.model_id == model_id, Node.concept_ref_element_id.is_not(None)
    )
    return _elements_where(db, model_id, Element.id.not_in(shown), Element.id.not_in(named))


def elements_without_relationships(db: Session, model_id: int) -> list[dict]:
    """Elements that are neither the source nor the target of any relationship."""
    sources = select(Relationship.source_element_id).where(
        Relationship.model_id == model_id, Relationship.source_element_id.is_not(None)
    )
    targets = select(Relationship.target_element_id).where(
        Relationship.model_id == model_id, Relationship.target_element_id.is_not(None)
    )
    return _elements_where(db, model_id, Element.id.not_in(sources), Element.id.not_in(targets))


def _filed(model_id: int, column):
    return select(column).where(Organization.model_id == model_id, column.is_not(None))


def unfiled_elements(db: Session, model_id: int) -> list[dict]:
    return _elements_where(db, model_id, Element.id.not_in(_filed(model_id, Organization.ref_element_id)))


def unfiled_relationships(db: Session, model_id: int) -> list[dict]:
    rows = db.query(Relationship).filter(
        Relationship.model_id == model_id,
        Relationship.id.not_in(_filed(model_id, Organization.ref_relationship_id)),
    ).all()
    return sorted((relationship_summary(r) for r in rows), key=_name_key)


def unfiled_views(db: Session, model_id: int) -> list[dict]:
    rows = db.query(View).filter(
        View.model_id == model_id, View.id.not_in(_filed(model_id, Organization.ref_view_id))
    ).all()
    return sorted((_view_summary(r) for r in rows), key=_name_key)


def duplicate_names(db: Session, model_id: int) -> list[dict]:
    """
    Groups of elements of one type whose names are equal without regard to case and to spaces at
    the ends. Elements without a name (junctions, mostly) are left out.
    """
    groups: dict[tuple[str, str], list[dict]] = {}
    for item in _elements_where(db, model_id):
        name = (item.get("name") or "").strip()
        if name:
            groups.setdefault((item["type"], name.casefold()), []).append(item)
    found = [
        {"type": key[0], "name": members[0]["name"].strip(), "elements": members}
        for key, members in groups.items() if len(members) > 1
    ]
    return sorted(found, key=lambda g: (g["name"].casefold(), g["type"]))


def empty_views(db: Session, model_id: int) -> list[dict]:
    """Views without a single node."""
    rows = db.query(View).filter(
        View.model_id == model_id, View.id.not_in(select(Node.view_id).where(Node.model_id == model_id))
    ).all()
    return sorted((_view_summary(r) for r in rows), key=_name_key)


def empty_labels(db: Session, model_id: int) -> list[dict]:
    """
    Label nodes with no text, no concept and no view to open. A drill-down link whose target view
    was deleted ends up so: the reference is set to null with the view.
    """
    rows = db.execute(
        select(Node.id, Node.xmi_identifier, Node.label, Node.view_id, View.name)
        .join(View, View.id == Node.view_id)
        .where(
            Node.model_id == model_id, Node.type == "Label",
            Node.view_ref_id.is_(None), Node.concept_ref_element_id.is_(None),
            Node.concept_ref_relationship_id.is_(None),
        )
    ).all()
    found = [
        {"nodeId": r.id, "xmiIdentifier": r.xmi_identifier, "view": {"id": r.view_id, "name": r.name}}
        for r in rows if not (r.label or "").strip()
    ]
    return sorted(found, key=lambda x: ((x["view"]["name"] or "").casefold(), x["view"]["id"], x["nodeId"]))


def relationships_not_allowed(db: Session, model_id: int) -> list[dict]:
    """
    BL-51: relationships whose type ArchiMate does not allow between the types of their ends
    (Appendix B of the specification, see rules.py). An end that is a relationship counts as
    `Relationship`; each item names both types (`sourceType`, `targetType`).
    """
    types = dict(db.execute(select(Element.id, Element.type).where(Element.model_id == model_id)).all())
    found = []
    for r in db.query(Relationship).filter(Relationship.model_id == model_id):
        source = types.get(r.source_element_id) if r.source_element_id is not None else rules.RELATIONSHIP
        target = types.get(r.target_element_id) if r.target_element_id is not None else rules.RELATIONSHIP
        if source and target and not rules.is_allowed(r.type, source, target):
            found.append({**relationship_summary(r), "sourceType": source, "targetType": target})
    return sorted(found, key=_name_key)


RUN: dict[str, Callable[[Session, int], list[dict]]] = {
    "elementsInNoView": elements_in_no_view,
    "elementsWithoutRelationships": elements_without_relationships,
    "unfiledElements": unfiled_elements,
    "unfiledRelationships": unfiled_relationships,
    "unfiledViews": unfiled_views,
    "duplicateNames": duplicate_names,
    "emptyViews": empty_views,
    "emptyLabels": empty_labels,
    "relationshipsNotAllowed": relationships_not_allowed,
}
