"""
Elements, relationships and views as the helper endpoints return them: as
short summaries by default, or complete (`fields=full`), read in batches.
"""

from __future__ import annotations

from typing import Iterable

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models.element import Element
from app.models.property_value import PropertyValue
from app.models.relationship import Relationship
from app.schemas import ElementRead, RelationshipRead
from app.services.graph import chunks

FIELDS = ("summary", "full")


def degrees(db: Session, model_id: int, element_ids: Iterable[int]) -> dict[int, dict[str, int]]:
    """
    {element id: {"outgoing": n, "incoming": m}} over all relationship types.
    A relationship counts for the element at its end, whatever is at the
    other end, an element or a relationship.
    """
    ids = list(dict.fromkeys(element_ids))
    result = {i: {"outgoing": 0, "incoming": 0} for i in ids}
    for chunk in chunks(ids):
        for column, key in ((Relationship.source_element_id, "outgoing"), (Relationship.target_element_id, "incoming")):
            rows = db.execute(
                select(column, func.count())
                .where(Relationship.model_id == model_id, column.in_(chunk))
                .group_by(column)
            ).all()
            for element_id, count in rows:
                result[element_id][key] = count
    return result


def element_summary(row) -> dict:
    return {"id": row.id, "xmiIdentifier": row.xmi_identifier, "type": row.type, "name": row.name}


def elements(db: Session, model_id: int, ids: Iterable[int], fields: str = "summary", degree: bool = False) -> dict[int, dict]:
    """{element id: JSON-ready element} for the ids that exist in the model."""
    ids = list(dict.fromkeys(ids))
    found: dict[int, dict] = {}
    for chunk in chunks(ids):
        if fields == "full":
            rows = (
                db.query(Element)
                .options(selectinload(Element.property_values).selectinload(PropertyValue.property_definition))
                .filter(Element.model_id == model_id, Element.id.in_(chunk))
            )
            for row in rows:
                found[row.id] = ElementRead.model_validate(row).model_dump(by_alias=True, mode="json")
        else:
            rows = db.execute(
                select(Element.id, Element.xmi_identifier, Element.type, Element.name).where(
                    Element.model_id == model_id, Element.id.in_(chunk)
                )
            )
            for row in rows:
                found[row.id] = element_summary(row)
    if degree:
        for element_id, value in degrees(db, model_id, found).items():
            found[element_id]["degree"] = value
    return found


def relationship_summary(row) -> dict:
    return {
        "id": row.id,
        "xmiIdentifier": row.xmi_identifier,
        "type": row.type,
        "name": row.name,
        "sourceElementId": row.source_element_id,
        "sourceRelationshipId": row.source_relationship_id,
        "targetElementId": row.target_element_id,
        "targetRelationshipId": row.target_relationship_id,
        "accessType": row.access_type,
        "isDirected": row.is_directed,
    }


def relationships(db: Session, model_id: int, ids: Iterable[int], fields: str = "summary") -> dict[int, dict]:
    """{relationship id: JSON-ready relationship} for the ids that exist in the model."""
    ids = list(dict.fromkeys(ids))
    found: dict[int, dict] = {}
    for chunk in chunks(ids):
        query = db.query(Relationship).filter(Relationship.model_id == model_id, Relationship.id.in_(chunk))
        if fields == "full":
            query = query.options(
                selectinload(Relationship.property_values).selectinload(PropertyValue.property_definition)
            )
            for row in query:
                found[row.id] = RelationshipRead.model_validate(row).model_dump(by_alias=True, mode="json")
        else:
            for row in query:
                found[row.id] = relationship_summary(row)
    return found
