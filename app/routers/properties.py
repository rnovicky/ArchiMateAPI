"""
CRUD endpoints for property values across the four owner types:
  - model-level        : /models/{model_id}/properties
  - element-level       : /models/{model_id}/elements/{element_id}/properties
  - relationship-level   : /models/{model_id}/relationships/{rel_id}/properties
  - view-level          : /models/{model_id}/views/{view_id}/properties

Altogether 20 endpoints (5 operations × 4 owner scopes).
"""

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session, selectinload

from app.auth import authorize
from app.database import get_db
from app.models.archimate_model import ArchimateModel
from app.models.element import Element
from app.models.property_definition import PropertyDefinition
from app.models.property_value import PropertyValue
from app.models.relationship import Relationship
from app.models.view import View
from app.services import versions
from app.routers._utils import bump_revision, get_or_404, make_response, paging, Paging
from app.schemas import PropertyValueCreate, PropertyValueRead, PropertyValueUpdate
from app.schemas.common import PagedResponse

router = APIRouter(
    prefix="/models",
    tags=["Property Values"],
    dependencies=[Depends(authorize)],
)

# Eager-load needed to populate `property_definition_name` in the Read schema.
_PROP_LOAD = [selectinload(PropertyValue.property_definition)]


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _get_propval_or_404(
    db: Session,
    prop_id: int,
    *,
    model_id: int | None = None,
    element_id: int | None = None,
    relationship_id: int | None = None,
    view_id: int | None = None,
) -> PropertyValue:
    """
    Fetch a PropertyValue by id and verify it belongs to the expected owner.
    Raises HTTP 404 if not found or owner mismatch.
    """
    obj = (
        db.query(PropertyValue)
        .options(*_PROP_LOAD)
        .filter(PropertyValue.id == prop_id)
        .first()
    )
    if obj is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="PropertyValue not found.")
    # Owner verification
    if model_id is not None and obj.model_id != model_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="PropertyValue not found.")
    if element_id is not None and obj.element_id != element_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="PropertyValue not found.")
    if relationship_id is not None and obj.relationship_id != relationship_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="PropertyValue not found.")
    if view_id is not None and obj.view_id != view_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="PropertyValue not found.")
    return obj


def _create_prop(
    db: Session,
    body: PropertyValueCreate,
    *,
    model_id: int | None = None,
    element_id: int | None = None,
    relationship_id: int | None = None,
    view_id: int | None = None,
) -> PropertyValue:
    """
    Validate the property_definition belongs to the model, then create and
    persist a PropertyValue row.
    """
    # Resolve the owning model_id for the constraint check.
    owning_model_id: int
    if model_id is not None:
        owning_model_id = model_id
    elif element_id is not None:
        el = db.query(Element).filter_by(id=element_id).first()
        if el is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Element not found.")
        owning_model_id = el.model_id
    elif relationship_id is not None:
        rel = db.query(Relationship).filter_by(id=relationship_id).first()
        if rel is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Relationship not found.")
        owning_model_id = rel.model_id
    else:
        view = db.query(View).filter_by(id=view_id).first()
        if view is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="View not found.")
        owning_model_id = view.model_id

    # The property definition must belong to the same model.
    propdef = db.query(PropertyDefinition).filter_by(
        id=body.property_definition_id, model_id=owning_model_id
    ).first()
    if propdef is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"PropertyDefinition {body.property_definition_id} not found "
                f"in model {owning_model_id}."
            ),
        )

    obj = PropertyValue(
        property_definition_id=body.property_definition_id,
        value=body.value,
        lang=body.lang,
        model_id=model_id,
        element_id=element_id,
        relationship_id=relationship_id,
        view_id=view_id,
    )
    db.add(obj)
    bump_revision(db, owning_model_id)
    db.commit()
    # Re-fetch with eager load so property_definition_name is populated.
    obj = (
        db.query(PropertyValue)
        .options(*_PROP_LOAD)
        .filter_by(id=obj.id)
        .one()
    )
    return obj


def _update_prop(db: Session, model_id: int, obj: PropertyValue, body: PropertyValueUpdate) -> None:
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(obj, field, value)
    bump_revision(db, model_id)
    db.commit()


def _list_props(
    db: Session,
    p: Paging,
    **owner_filters,
) -> PagedResponse[PropertyValueRead]:
    q = db.query(PropertyValue).filter_by(**owner_filters)
    total = q.count()
    rows = q.options(*_PROP_LOAD).order_by(PropertyValue.id).offset(p.offset).limit(p.limit).all()
    return PagedResponse(
        items=[PropertyValueRead.model_validate(r) for r in rows],
        total=total,
        limit=p.limit,
        offset=p.offset,
    )


# ===========================================================================
# Model-level properties
# ===========================================================================

@router.get(
    "/{model_id}/properties",
    response_model=PagedResponse[PropertyValueRead],
    summary="List model-level property values",
)
def list_model_properties(
    model_id: int,
    p: Paging = Depends(paging),
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, ArchimateModel, id=model_id)
    payload = _list_props(db, p, model_id=model_id)
    return make_response(payload)


@router.post(
    "/{model_id}/properties",
    response_model=PropertyValueRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a model-level property value",
)
def create_model_property(
    model_id: int,
    body: PropertyValueCreate,
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, ArchimateModel, id=model_id)
    obj = _create_prop(db, body, model_id=model_id)
    return make_response(PropertyValueRead.model_validate(obj), status.HTTP_201_CREATED)


@router.get(
    "/{model_id}/properties/{prop_id}",
    response_model=PropertyValueRead,
    summary="Get a model-level property value",
)
def get_model_property(
    model_id: int,
    prop_id: int,
    db: Session = Depends(get_db),
) -> JSONResponse:
    obj = _get_propval_or_404(db, prop_id, model_id=model_id)
    return make_response(PropertyValueRead.model_validate(obj))


@router.put(
    "/{model_id}/properties/{prop_id}",
    response_model=PropertyValueRead,
    summary="Update a model-level property value",
)
def update_model_property(
    model_id: int,
    prop_id: int,
    body: PropertyValueUpdate,
    db: Session = Depends(get_db),
) -> JSONResponse:
    obj = _get_propval_or_404(db, prop_id, model_id=model_id)
    versions.check(db, model_id, "property", lambda: PropertyValueRead.model_validate(obj), row=obj)
    _update_prop(db, model_id, obj, body)
    obj = _get_propval_or_404(db, prop_id, model_id=model_id)
    return make_response(PropertyValueRead.model_validate(obj))


@router.delete(
    "/{model_id}/properties/{prop_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a model-level property value",
)
def delete_model_property(
    model_id: int,
    prop_id: int,
    db: Session = Depends(get_db),
) -> None:
    obj = _get_propval_or_404(db, prop_id, model_id=model_id)
    versions.check(db, model_id, "property", lambda: PropertyValueRead.model_validate(obj), row=obj)
    db.delete(obj)
    bump_revision(db, model_id)
    db.commit()


# ===========================================================================
# Element-level properties
# ===========================================================================

@router.get(
    "/{model_id}/elements/{element_id}/properties",
    response_model=PagedResponse[PropertyValueRead],
    summary="List element-level property values",
)
def list_element_properties(
    model_id: int,
    element_id: int,
    p: Paging = Depends(paging),
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, Element, id=element_id, model_id=model_id)
    payload = _list_props(db, p, element_id=element_id)
    return make_response(payload)


@router.post(
    "/{model_id}/elements/{element_id}/properties",
    response_model=PropertyValueRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create an element-level property value",
)
def create_element_property(
    model_id: int,
    element_id: int,
    body: PropertyValueCreate,
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, Element, id=element_id, model_id=model_id)
    obj = _create_prop(db, body, element_id=element_id)
    return make_response(PropertyValueRead.model_validate(obj), status.HTTP_201_CREATED)


@router.get(
    "/{model_id}/elements/{element_id}/properties/{prop_id}",
    response_model=PropertyValueRead,
    summary="Get an element-level property value",
)
def get_element_property(
    model_id: int,
    element_id: int,
    prop_id: int,
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, Element, id=element_id, model_id=model_id)
    obj = _get_propval_or_404(db, prop_id, element_id=element_id)
    return make_response(PropertyValueRead.model_validate(obj))


@router.put(
    "/{model_id}/elements/{element_id}/properties/{prop_id}",
    response_model=PropertyValueRead,
    summary="Update an element-level property value",
)
def update_element_property(
    model_id: int,
    element_id: int,
    prop_id: int,
    body: PropertyValueUpdate,
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, Element, id=element_id, model_id=model_id)
    obj = _get_propval_or_404(db, prop_id, element_id=element_id)
    versions.check(db, model_id, "property", lambda: PropertyValueRead.model_validate(obj), row=obj)
    _update_prop(db, model_id, obj, body)
    obj = _get_propval_or_404(db, prop_id, element_id=element_id)
    return make_response(PropertyValueRead.model_validate(obj))


@router.delete(
    "/{model_id}/elements/{element_id}/properties/{prop_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an element-level property value",
)
def delete_element_property(
    model_id: int,
    element_id: int,
    prop_id: int,
    db: Session = Depends(get_db),
) -> None:
    get_or_404(db, Element, id=element_id, model_id=model_id)
    obj = _get_propval_or_404(db, prop_id, element_id=element_id)
    versions.check(db, model_id, "property", lambda: PropertyValueRead.model_validate(obj), row=obj)
    db.delete(obj)
    bump_revision(db, model_id)
    db.commit()


# ===========================================================================
# Relationship-level properties
# ===========================================================================

@router.get(
    "/{model_id}/relationships/{rel_id}/properties",
    response_model=PagedResponse[PropertyValueRead],
    summary="List relationship-level property values",
)
def list_relationship_properties(
    model_id: int,
    rel_id: int,
    p: Paging = Depends(paging),
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, Relationship, id=rel_id, model_id=model_id)
    payload = _list_props(db, p, relationship_id=rel_id)
    return make_response(payload)


@router.post(
    "/{model_id}/relationships/{rel_id}/properties",
    response_model=PropertyValueRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a relationship-level property value",
)
def create_relationship_property(
    model_id: int,
    rel_id: int,
    body: PropertyValueCreate,
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, Relationship, id=rel_id, model_id=model_id)
    obj = _create_prop(db, body, relationship_id=rel_id)
    return make_response(PropertyValueRead.model_validate(obj), status.HTTP_201_CREATED)


@router.get(
    "/{model_id}/relationships/{rel_id}/properties/{prop_id}",
    response_model=PropertyValueRead,
    summary="Get a relationship-level property value",
)
def get_relationship_property(
    model_id: int,
    rel_id: int,
    prop_id: int,
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, Relationship, id=rel_id, model_id=model_id)
    obj = _get_propval_or_404(db, prop_id, relationship_id=rel_id)
    return make_response(PropertyValueRead.model_validate(obj))


@router.put(
    "/{model_id}/relationships/{rel_id}/properties/{prop_id}",
    response_model=PropertyValueRead,
    summary="Update a relationship-level property value",
)
def update_relationship_property(
    model_id: int,
    rel_id: int,
    prop_id: int,
    body: PropertyValueUpdate,
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, Relationship, id=rel_id, model_id=model_id)
    obj = _get_propval_or_404(db, prop_id, relationship_id=rel_id)
    versions.check(db, model_id, "property", lambda: PropertyValueRead.model_validate(obj), row=obj)
    _update_prop(db, model_id, obj, body)
    obj = _get_propval_or_404(db, prop_id, relationship_id=rel_id)
    return make_response(PropertyValueRead.model_validate(obj))


@router.delete(
    "/{model_id}/relationships/{rel_id}/properties/{prop_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a relationship-level property value",
)
def delete_relationship_property(
    model_id: int,
    rel_id: int,
    prop_id: int,
    db: Session = Depends(get_db),
) -> None:
    get_or_404(db, Relationship, id=rel_id, model_id=model_id)
    obj = _get_propval_or_404(db, prop_id, relationship_id=rel_id)
    versions.check(db, model_id, "property", lambda: PropertyValueRead.model_validate(obj), row=obj)
    db.delete(obj)
    bump_revision(db, model_id)
    db.commit()


# ===========================================================================
# View-level properties
# ===========================================================================

@router.get(
    "/{model_id}/views/{view_id}/properties",
    response_model=PagedResponse[PropertyValueRead],
    summary="List view-level property values",
)
def list_view_properties(
    model_id: int,
    view_id: int,
    p: Paging = Depends(paging),
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, View, id=view_id, model_id=model_id)
    payload = _list_props(db, p, view_id=view_id)
    return make_response(payload)


@router.post(
    "/{model_id}/views/{view_id}/properties",
    response_model=PropertyValueRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a view-level property value",
)
def create_view_property(
    model_id: int,
    view_id: int,
    body: PropertyValueCreate,
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, View, id=view_id, model_id=model_id)
    obj = _create_prop(db, body, view_id=view_id)
    return make_response(PropertyValueRead.model_validate(obj), status.HTTP_201_CREATED)


@router.get(
    "/{model_id}/views/{view_id}/properties/{prop_id}",
    response_model=PropertyValueRead,
    summary="Get a view-level property value",
)
def get_view_property(
    model_id: int,
    view_id: int,
    prop_id: int,
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, View, id=view_id, model_id=model_id)
    obj = _get_propval_or_404(db, prop_id, view_id=view_id)
    return make_response(PropertyValueRead.model_validate(obj))


@router.put(
    "/{model_id}/views/{view_id}/properties/{prop_id}",
    response_model=PropertyValueRead,
    summary="Update a view-level property value",
)
def update_view_property(
    model_id: int,
    view_id: int,
    prop_id: int,
    body: PropertyValueUpdate,
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, View, id=view_id, model_id=model_id)
    obj = _get_propval_or_404(db, prop_id, view_id=view_id)
    versions.check(db, model_id, "property", lambda: PropertyValueRead.model_validate(obj), row=obj)
    _update_prop(db, model_id, obj, body)
    obj = _get_propval_or_404(db, prop_id, view_id=view_id)
    return make_response(PropertyValueRead.model_validate(obj))


@router.delete(
    "/{model_id}/views/{view_id}/properties/{prop_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a view-level property value",
)
def delete_view_property(
    model_id: int,
    view_id: int,
    prop_id: int,
    db: Session = Depends(get_db),
) -> None:
    get_or_404(db, View, id=view_id, model_id=model_id)
    obj = _get_propval_or_404(db, prop_id, view_id=view_id)
    versions.check(db, model_id, "property", lambda: PropertyValueRead.model_validate(obj), row=obj)
    db.delete(obj)
    bump_revision(db, model_id)
    db.commit()
