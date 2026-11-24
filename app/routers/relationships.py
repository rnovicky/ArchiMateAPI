"""
CRUD endpoints for relationships within a model.
Path prefix: /models/{model_id}/relationships
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session, aliased, selectinload

from app.auth import authorize
from app.config import settings
from app.database import get_db
from app.models.archimate_model import ArchimateModel
from app.models.element import Element
from app.models.property_value import PropertyValue
from app.models.relationship import Relationship
from app.services import versions
from app.routers._utils import (
    IDS_DESCRIPTION,
    PROPERTY_OP_DESCRIPTION,
    Paging,
    bump_revision,
    commit_or_409,
    csv_choices,
    csv_ids,
    end_type,
    get_or_404,
    make_response,
    paging,
    property_filter,
)
from app.schemas import (
    RelationshipCreate,
    RelationshipList,
    RelationshipRead,
    RelationshipUpdate,
)
from app.services import rules
from app.services.predicates import casefold, contains

router = APIRouter(
    prefix="/models",
    tags=["Relationships"],
    dependencies=[Depends(authorize)],
)

# Eager-load chain: relationship property values + their property definition names.
_REL_LOAD = [
    selectinload(Relationship.property_values).selectinload(PropertyValue.property_definition)
]


def _get_relationship_or_404(db: Session, model_id: int, rel_id: int) -> Relationship:
    """Fetch a Relationship with eager-loaded property values, or raise HTTP 404."""
    obj = (
        db.query(Relationship)
        .options(*_REL_LOAD)
        .filter_by(id=rel_id, model_id=model_id)
        .first()
    )
    if obj is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Relationship not found.",
        )
    return obj


def _validate_relationship_refs(db: Session, model_id: int, values: dict) -> None:
    """Validate FK references supplied for a relationship create/update payload."""
    if values.get("source_element_id") is not None:
        get_or_404(db, Element, id=values["source_element_id"], model_id=model_id)
    if values.get("source_relationship_id") is not None:
        get_or_404(db, Relationship, id=values["source_relationship_id"], model_id=model_id)
    if values.get("target_element_id") is not None:
        get_or_404(db, Element, id=values["target_element_id"], model_id=model_id)
    if values.get("target_relationship_id") is not None:
        get_or_404(db, Relationship, id=values["target_relationship_id"], model_id=model_id)


def _check_rules(db: Session, model_id: int, values: dict, what: str) -> list[str]:
    """
    BL-51: a relationship with these values (type and ends) against the table of allowed relationships,
    as RELATIONSHIP_RULES says: refused (422 RELATIONSHIP_NOT_ALLOWED) or the warnings to answer with.
    """
    source = end_type(db, model_id, values.get("source_element_id"), values.get("source_relationship_id"))
    target = end_type(db, model_id, values.get("target_element_id"), values.get("target_relationship_id"))
    problems = []
    if source and target and not rules.is_allowed(values["type"], source, target):
        problems.append(rules.violation(values["type"], source, target, values.get("xmi_identifier")))
    return rules.judge_write(settings.relationship_rules, problems, what)


def _require_exactly_one(a: Optional[int], b: Optional[int], a_label: str, b_label: str) -> None:
    """A relationship's source (and separately its target) must reference
    exactly one of an element or another relationship — never both, never
    neither (mirrors chk_relationships_source/chk_relationships_target)."""
    if (a is None) == (b is None):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Exactly one of {a_label} or {b_label} must be set.",
        )


# ---------------------------------------------------------------------------
# List / create
# ---------------------------------------------------------------------------

@router.get(
    "/{model_id}/relationships",
    response_model=RelationshipList,
    summary="List relationships",
    description=(
        "Returns relationships for the given model, ordered by `id`, or with `sort=ends` by the "
        "names of their ends. Optionally filter by `type`, "
        "`name` (case-insensitive substring, taken literally), "
        "`sourceElementId`/`sourceRelationshipId`/`targetElementId`/`targetRelationshipId`, `ids`, "
        "`onRelationship` and a property (`property`, `propertyValue`, `propertyOp`). "
        "The filters are combined with AND. With `include=ends` the response also has `ends`: "
        "the elements and relationships that the listed relationships start and end on."
    ),
)
def list_relationships(
    model_id: int,
    type: Optional[str] = Query(None, description="Exact ArchiMate relationship type"),
    name: Optional[str] = Query(None, description="Case-insensitive substring match on name"),
    source_element_id: Optional[int] = Query(
        None, alias="sourceElementId", description="Filter by source element ID"
    ),
    source_relationship_id: Optional[int] = Query(
        None, alias="sourceRelationshipId", description="Filter by source relationship ID"
    ),
    target_element_id: Optional[int] = Query(
        None, alias="targetElementId", description="Filter by target element ID"
    ),
    target_relationship_id: Optional[int] = Query(
        None, alias="targetRelationshipId", description="Filter by target relationship ID"
    ),
    ids: Optional[str] = Query(None, description=IDS_DESCRIPTION),
    property: Optional[str] = Query(
        None, description="Name of a property; keeps the items that have it, or whose value meets `propertyValue`"
    ),
    property_value: Optional[str] = Query(None, alias="propertyValue", description="Value to compare the property with"),
    property_op: Optional[str] = Query(None, alias="propertyOp", description=PROPERTY_OP_DESCRIPTION),
    on_relationship: Optional[bool] = Query(
        None,
        alias="onRelationship",
        description=(
            "`true` keeps the relationships whose source or target is another relationship; "
            "`false` keeps those between two elements"
        ),
    ),
    include: Optional[str] = Query(
        None,
        description=(
            "`ends` adds `ends: { elements, relationships }` to the response: summaries of every "
            "element and relationship that a listed relationship starts or ends on. Where an end "
            "is a relationship, its own ends are included as well, as far as that goes."
        ),
    ),
    sort: Optional[str] = Query(
        None,
        description=(
            "`id` (default) or `ends`: by the name of the source element, then of the target "
            "element, without regard to case, then by `id`. An end that is a relationship or has "
            "no name comes last."
        ),
    ),
    p: Paging = Depends(paging),
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, ArchimateModel, id=model_id)
    with_ends = "ends" in csv_choices("include", include, ("ends",))
    (sort,) = csv_choices("sort", sort, ("id", "ends")) or ["id"]
    q = db.query(Relationship).filter(Relationship.model_id == model_id)
    if on_relationship is not None:
        on_one = Relationship.source_relationship_id.is_not(None) | Relationship.target_relationship_id.is_not(None)
        q = q.filter(on_one if on_relationship else ~on_one)
    if type:
        q = q.filter(Relationship.type == type)
    if name:
        q = q.filter(contains(Relationship.name_folded, name, folded=True))
    if source_element_id is not None:
        q = q.filter(Relationship.source_element_id == source_element_id)
    if source_relationship_id is not None:
        q = q.filter(Relationship.source_relationship_id == source_relationship_id)
    if target_element_id is not None:
        q = q.filter(Relationship.target_element_id == target_element_id)
    if target_relationship_id is not None:
        q = q.filter(Relationship.target_relationship_id == target_relationship_id)
    wanted = csv_ids("ids", ids)
    if wanted is not None:
        q = q.filter(Relationship.id.in_(wanted))
    condition = property_filter(Relationship, property, property_value, property_op)
    if condition is not None:
        q = q.filter(condition)
    total = q.count()
    if sort == "ends":
        source, target = aliased(Element), aliased(Element)
        q = q.outerjoin(source, Relationship.source_element_id == source.id).outerjoin(
            target, Relationship.target_element_id == target.id
        )
        order = (
            source.name.is_(None), casefold(source.name), target.name.is_(None), casefold(target.name), Relationship.id,
        )
    else:
        order = (Relationship.id,)
    rows = q.options(*_REL_LOAD).order_by(*order).offset(p.offset).limit(p.limit).all()
    payload = RelationshipList(
        items=[RelationshipRead.model_validate(r) for r in rows],
        total=total,
        limit=p.limit,
        offset=p.offset,
    )
    if not with_ends:
        return make_response(payload)
    content = payload.model_dump(by_alias=True, mode="json")
    content["ends"] = _ends(db, model_id, rows)
    return JSONResponse(content)


def _ends(db: Session, model_id: int, rows: list[Relationship]) -> dict:
    """
    BL-29: summaries of what the given relationships start and end on. A
    relationship that is an end brings its own ends with it, recursively, so
    that a client can name every end without another request.
    """
    from app.services import graph, summaries

    reader = graph.GraphReader(db, model_id)
    relationship_ids = graph.with_attached_to(
        reader,
        [rid for r in rows for rid in (r.source_relationship_id, r.target_relationship_id) if rid is not None],
    )
    element_ids = {eid for r in rows for eid in (r.source_element_id, r.target_element_id) if eid is not None}
    for rid in relationship_ids:
        rel = reader.relationship(rid)
        element_ids.update(e for e in (rel.source_element_id, rel.target_element_id) if e is not None)
    elements = summaries.elements(db, model_id, sorted(element_ids))
    relationships = summaries.relationships(db, model_id, relationship_ids)
    return {
        "elements": [elements[i] for i in sorted(elements)],
        "relationships": [relationships[i] for i in sorted(relationships)],
    }


@router.post(
    "/{model_id}/relationships",
    response_model=RelationshipRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a relationship",
    description=(
        "Source and target each reference exactly one of an element or another "
        "relationship: supply sourceElementId XOR sourceRelationshipId, and "
        "targetElementId XOR targetRelationshipId."
    ),
)
def create_relationship(
    model_id: int,
    body: RelationshipCreate,
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, ArchimateModel, id=model_id)
    _require_exactly_one(
        body.source_element_id, body.source_relationship_id, "sourceElementId", "sourceRelationshipId"
    )
    _require_exactly_one(
        body.target_element_id, body.target_relationship_id, "targetElementId", "targetRelationshipId"
    )
    values = body.model_dump()
    _validate_relationship_refs(db, model_id, values)
    warnings = _check_rules(db, model_id, values, "Creating it")
    obj = Relationship(model_id=model_id, **values)
    db.add(obj)
    bump_revision(db, model_id)
    commit_or_409(db, f"A relationship with xmiIdentifier '{body.xmi_identifier}' already exists in this model.")
    # Re-fetch with eager loads.
    obj = _get_relationship_or_404(db, model_id, obj.id)
    return make_response(RelationshipRead.model_validate(obj), status.HTTP_201_CREATED, warnings)


# ---------------------------------------------------------------------------
# Single relationship
# ---------------------------------------------------------------------------

@router.get(
    "/{model_id}/relationships/{rel_id}",
    response_model=RelationshipRead,
    summary="Get a relationship",
)
def get_relationship(
    model_id: int,
    rel_id: int,
    db: Session = Depends(get_db),
) -> JSONResponse:
    obj = _get_relationship_or_404(db, model_id, rel_id)
    return make_response(RelationshipRead.model_validate(obj))


@router.put(
    "/{model_id}/relationships/{rel_id}",
    response_model=RelationshipRead,
    summary="Update a relationship",
)
def update_relationship(
    model_id: int,
    rel_id: int,
    body: RelationshipUpdate,
    db: Session = Depends(get_db),
) -> JSONResponse:
    obj = _get_relationship_or_404(db, model_id, rel_id)
    versions.check(db, model_id, "relationship", lambda: RelationshipRead.model_validate(obj), row=obj)
    updates = body.model_dump(exclude_unset=True)

    # Switching to one reference kind (e.g. sourceRelationshipId) implicitly
    # clears the other (sourceElementId) unless the caller set both explicitly
    # — otherwise a partial update could never move an endpoint from an
    # element to a relationship without a separate clearing request.
    if "source_element_id" in updates and "source_relationship_id" not in updates:
        updates["source_relationship_id"] = None
    elif "source_relationship_id" in updates and "source_element_id" not in updates:
        updates["source_element_id"] = None
    if "target_element_id" in updates and "target_relationship_id" not in updates:
        updates["target_relationship_id"] = None
    elif "target_relationship_id" in updates and "target_element_id" not in updates:
        updates["target_element_id"] = None

    _validate_relationship_refs(db, model_id, updates)

    final_source_element = updates.get("source_element_id", obj.source_element_id)
    final_source_relationship = updates.get("source_relationship_id", obj.source_relationship_id)
    _require_exactly_one(
        final_source_element, final_source_relationship, "sourceElementId", "sourceRelationshipId"
    )
    final_target_element = updates.get("target_element_id", obj.target_element_id)
    final_target_relationship = updates.get("target_relationship_id", obj.target_relationship_id)
    _require_exactly_one(
        final_target_element, final_target_relationship, "targetElementId", "targetRelationshipId"
    )
    # also when only its name changes: a relationship that breaks the rules is kept as it is only by lenient
    warnings = _check_rules(db, model_id, {
        "type": updates.get("type", obj.type), "xmi_identifier": updates.get("xmi_identifier", obj.xmi_identifier),
        "source_element_id": final_source_element, "source_relationship_id": final_source_relationship,
        "target_element_id": final_target_element, "target_relationship_id": final_target_relationship,
    }, "Updating it")

    for field, value in updates.items():
        setattr(obj, field, value)
    bump_revision(db, model_id)
    commit_or_409(db, "A relationship with this xmiIdentifier already exists in this model.")
    obj = _get_relationship_or_404(db, model_id, rel_id)
    return make_response(RelationshipRead.model_validate(obj), warnings=warnings)


@router.delete(
    "/{model_id}/relationships/{rel_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a relationship",
)
def delete_relationship(
    model_id: int,
    rel_id: int,
    db: Session = Depends(get_db),
) -> None:
    obj = get_or_404(db, Relationship, id=rel_id, model_id=model_id)
    versions.check(db, model_id, "relationship", lambda: RelationshipRead.model_validate(obj), row=obj)
    db.delete(obj)
    bump_revision(db, model_id)
    db.commit()
