"""
CRUD endpoints for elements within a model, plus the graph-neighbours endpoint.
Path prefix: /models/{model_id}/elements
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session, selectinload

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
    INCLUDE_DESCRIPTION,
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
    wants_degree,
)
from app.schemas import (
    ElementCreate,
    ElementList,
    ElementRead,
    ElementUpdate,
    NeighbourEntry,
    NeighboursResponse,
    RelationshipRead,
)
from app.services import rules, summaries
from app.services.predicates import contains

router = APIRouter(
    prefix="/models",
    tags=["Elements"],
    dependencies=[Depends(authorize)],
)

# ---------------------------------------------------------------------------
# Eager-load chains
# ---------------------------------------------------------------------------

# Loads element.property_values and the property_definition name for each.
_ELEM_LOAD = [
    selectinload(Element.property_values).selectinload(PropertyValue.property_definition)
]

# Loads relationship.property_values + their property_definition name.
_REL_PROP_LOAD = selectinload(Relationship.property_values).selectinload(
    PropertyValue.property_definition
)


# ---------------------------------------------------------------------------
# Private helper
# ---------------------------------------------------------------------------

def _get_element_or_404(db: Session, model_id: int, element_id: int) -> Element:
    """Fetch an Element with eager-loaded property values, or raise HTTP 404."""
    obj = (
        db.query(Element)
        .options(*_ELEM_LOAD)
        .filter_by(id=element_id, model_id=model_id)
        .first()
    )
    if obj is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Element not found.",
        )
    return obj


def _with_degrees(db: Session, model_id: int, content: dict) -> JSONResponse:
    """Add `degree` to an element, or to every element of a page."""
    items = content["items"] if "items" in content else [content]
    degrees = summaries.degrees(db, model_id, [item["id"] for item in items])
    for item in items:
        item["degree"] = degrees[item["id"]]
    return JSONResponse(content)


# ---------------------------------------------------------------------------
# List / create
# ---------------------------------------------------------------------------

@router.get(
    "/{model_id}/elements",
    response_model=ElementList,
    summary="List elements",
    description=(
        "Returns elements for the given model, ordered by `id`. "
        "Optionally filter by `type` (exact ArchiMate element type), "
        "`name` (case-insensitive substring, taken literally), `ids`, and a property "
        "(`property`, `propertyValue`, `propertyOp`). The filters are combined with AND."
    ),
)
def list_elements(
    model_id: int,
    type: Optional[str] = Query(None, description="Exact ArchiMate element type (e.g. BusinessActor)"),
    name: Optional[str] = Query(None, description="Case-insensitive substring match on name"),
    ids: Optional[str] = Query(None, description=IDS_DESCRIPTION),
    property: Optional[str] = Query(
        None, description="Name of a property; keeps the items that have it, or whose value meets `propertyValue`"
    ),
    property_value: Optional[str] = Query(None, alias="propertyValue", description="Value to compare the property with"),
    property_op: Optional[str] = Query(None, alias="propertyOp", description=PROPERTY_OP_DESCRIPTION),
    include: Optional[str] = Query(None, description=INCLUDE_DESCRIPTION),
    p: Paging = Depends(paging),
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, ArchimateModel, id=model_id)
    q = db.query(Element).filter(Element.model_id == model_id)
    if type:
        q = q.filter(Element.type == type)
    if name:
        q = q.filter(contains(Element.name_folded, name, folded=True))
    wanted = csv_ids("ids", ids)
    if wanted is not None:
        q = q.filter(Element.id.in_(wanted))
    condition = property_filter(Element, property, property_value, property_op)
    if condition is not None:
        q = q.filter(condition)
    with_degree = wants_degree(include)
    total = q.count()
    rows = q.options(*_ELEM_LOAD).order_by(Element.id).offset(p.offset).limit(p.limit).all()
    payload = ElementList(
        items=[ElementRead.model_validate(r) for r in rows],
        total=total,
        limit=p.limit,
        offset=p.offset,
    )
    response = make_response(payload)
    if with_degree:
        response = _with_degrees(db, model_id, payload.model_dump(by_alias=True, mode="json"))
    return response


@router.post(
    "/{model_id}/elements",
    response_model=ElementRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create an element",
)
def create_element(
    model_id: int,
    body: ElementCreate,
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, ArchimateModel, id=model_id)
    obj = Element(model_id=model_id, **body.model_dump())
    db.add(obj)
    bump_revision(db, model_id)
    commit_or_409(db, f"An element with xmiIdentifier '{body.xmi_identifier}' already exists in this model.")
    # Re-fetch with eager loads so property_values is present (empty list initially).
    obj = _get_element_or_404(db, model_id, obj.id)
    return make_response(ElementRead.model_validate(obj), status.HTTP_201_CREATED)


# ---------------------------------------------------------------------------
# Single element
# ---------------------------------------------------------------------------

@router.get(
    "/{model_id}/elements/{element_id}",
    response_model=ElementRead,
    summary="Get an element",
)
def get_element(
    model_id: int,
    element_id: int,
    include: Optional[str] = Query(None, description=INCLUDE_DESCRIPTION),
    db: Session = Depends(get_db),
) -> JSONResponse:
    obj = _get_element_or_404(db, model_id, element_id)
    payload = ElementRead.model_validate(obj)
    if wants_degree(include):
        return _with_degrees(db, model_id, payload.model_dump(by_alias=True, mode="json"))
    return make_response(payload)


@router.put(
    "/{model_id}/elements/{element_id}",
    response_model=ElementRead,
    summary="Update an element",
)
def update_element(
    model_id: int,
    element_id: int,
    body: ElementUpdate,
    db: Session = Depends(get_db),
) -> JSONResponse:
    obj = _get_element_or_404(db, model_id, element_id)
    versions.check(db, model_id, "element", lambda: ElementRead.model_validate(obj), row=obj)
    updates = body.model_dump(exclude_unset=True)
    warnings = []
    if updates.get("type") not in (None, obj.type):
        warnings = _check_type_change(db, model_id, element_id, updates["type"])
    for field, value in updates.items():
        setattr(obj, field, value)
    bump_revision(db, model_id)
    commit_or_409(db, "An element with this xmiIdentifier already exists in this model.")
    obj = _get_element_or_404(db, model_id, element_id)
    return make_response(ElementRead.model_validate(obj), warnings=warnings)


def _check_type_change(db: Session, model_id: int, element_id: int, new_type: str) -> list[str]:
    """
    BL-51: the relationships of an element whose type changes, against the table of allowed relationships
    with the new type, as RELATIONSHIP_RULES says: refused (422 RELATIONSHIP_NOT_ALLOWED) or warnings.
    Only relationships that the change makes not allowed count; those that already were stay as they are.
    """
    problems = []
    rels = db.query(Relationship).filter(
        Relationship.model_id == model_id,
        (Relationship.source_element_id == element_id) | (Relationship.target_element_id == element_id),
    ).order_by(Relationship.id)
    for r in rels:
        source = end_type(db, model_id, r.source_element_id, r.source_relationship_id)
        target = end_type(db, model_id, r.target_element_id, r.target_relationship_id)
        new_source = new_type if r.source_element_id == element_id else source
        new_target = new_type if r.target_element_id == element_id else target
        if rules.is_allowed(r.type, source, target) and not rules.is_allowed(r.type, new_source, new_target):
            problems.append(rules.violation(r.type, new_source, new_target, r.xmi_identifier))
    return rules.judge_write(settings.relationship_rules, problems, f"Changing the element's type to {rules.name(new_type)}")


@router.delete(
    "/{model_id}/elements/{element_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an element",
    description=(
        "Deletes the element. Any relationships that use this element as source "
        "or target are also deleted (DB-level CASCADE)."
    ),
)
def delete_element(
    model_id: int,
    element_id: int,
    db: Session = Depends(get_db),
) -> None:
    obj = get_or_404(db, Element, id=element_id, model_id=model_id)
    versions.check(db, model_id, "element", lambda: ElementRead.model_validate(obj), row=obj)
    db.delete(obj)
    bump_revision(db, model_id)
    db.commit()


# ---------------------------------------------------------------------------
# Neighbours
# ---------------------------------------------------------------------------

@router.get(
    "/{model_id}/elements/{element_id}/neighbours",
    response_model=NeighboursResponse,
    summary="Get graph neighbours of an element",
    description=(
        "Returns all relationships where this element is the source (outgoing) "
        "or the target (incoming), together with the element on the other end. "
        "Optionally filter by `relationshipType`, and ask for one `direction` only."
    ),
)
def get_neighbours(
    model_id: int,
    element_id: int,
    relationship_type: Optional[str] = Query(
        None,
        alias="relationshipType",
        description="Filter by ArchiMate relationship type (e.g. Composition)",
    ),
    direction: str = Query(
        "both",
        description="`outgoing` (the element is the source), `incoming` (it is the target) or `both`",
    ),
    db: Session = Depends(get_db),
) -> JSONResponse:
    (direction,) = csv_choices("direction", direction, ("both", "outgoing", "incoming")) or ["both"]
    # Verify the element belongs to this model.
    get_or_404(db, Element, id=element_id, model_id=model_id)

    # ---- outgoing: element is the source ----
    out_q = db.query(Relationship).options(
        _REL_PROP_LOAD,
        selectinload(Relationship.target_element)
        .selectinload(Element.property_values)
        .selectinload(PropertyValue.property_definition),
        selectinload(Relationship.target_relationship),
    ).filter(
        Relationship.source_element_id == element_id,
        Relationship.model_id == model_id,
    )
    if relationship_type:
        out_q = out_q.filter(Relationship.type == relationship_type)

    # ---- incoming: element is the target ----
    in_q = db.query(Relationship).options(
        _REL_PROP_LOAD,
        selectinload(Relationship.source_element)
        .selectinload(Element.property_values)
        .selectinload(PropertyValue.property_definition),
        selectinload(Relationship.source_relationship),
    ).filter(
        Relationship.target_element_id == element_id,
        Relationship.model_id == model_id,
    )
    if relationship_type:
        in_q = in_q.filter(Relationship.type == relationship_type)

    def _entry(r: Relationship, other_element, other_relationship) -> NeighbourEntry:
        # The relationship's OTHER endpoint (not the element this traversal is
        # anchored on) may itself be a relationship rather than an element.
        return NeighbourEntry(
            relationship=RelationshipRead.model_validate(r),
            element=ElementRead.model_validate(other_element) if other_element is not None else None,
            other_relationship=(
                RelationshipRead.model_validate(other_relationship)
                if other_relationship is not None else None
            ),
        )

    outgoing = (
        [_entry(r, r.target_element, r.target_relationship) for r in out_q.all()] if direction != "incoming" else []
    )
    incoming = (
        [_entry(r, r.source_element, r.source_relationship) for r in in_q.all()] if direction != "outgoing" else []
    )

    payload = NeighboursResponse(
        element_id=element_id,
        outgoing=outgoing,
        incoming=incoming,
    )
    return make_response(payload)
