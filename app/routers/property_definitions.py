"""
CRUD endpoints for property definitions within a model.
Path prefix: /models/{model_id}/property-definitions
"""

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.auth import authorize
from app.database import get_db
from app.models.archimate_model import ArchimateModel
from app.models.property_definition import PropertyDefinition
from app.services import versions
from app.routers._utils import bump_revision, commit_or_409, get_or_404, make_response, paging, Paging
from app.schemas import (
    PropertyDefinitionCreate,
    PropertyDefinitionRead,
    PropertyDefinitionUpdate,
)
from app.schemas.common import PagedResponse

router = APIRouter(
    prefix="/models",
    tags=["Property Definitions"],
    dependencies=[Depends(authorize)],
)


@router.get(
    "/{model_id}/property-definitions",
    response_model=PagedResponse[PropertyDefinitionRead],
    summary="List property definitions",
)
def list_property_definitions(
    model_id: int,
    p: Paging = Depends(paging),
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, ArchimateModel, id=model_id)
    q = db.query(PropertyDefinition).filter_by(model_id=model_id)
    total = q.count()
    rows = q.order_by(PropertyDefinition.id).offset(p.offset).limit(p.limit).all()
    payload: PagedResponse[PropertyDefinitionRead] = PagedResponse(
        items=[PropertyDefinitionRead.model_validate(r) for r in rows],
        total=total,
        limit=p.limit,
        offset=p.offset,
    )
    return make_response(payload)


@router.post(
    "/{model_id}/property-definitions",
    response_model=PropertyDefinitionRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a property definition",
)
def create_property_definition(
    model_id: int,
    body: PropertyDefinitionCreate,
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, ArchimateModel, id=model_id)
    obj = PropertyDefinition(model_id=model_id, **body.model_dump())
    db.add(obj)
    bump_revision(db, model_id)
    commit_or_409(db, f"A property definition with xmiIdentifier '{body.xmi_identifier}' or name '{body.name}' already "
                      "exists in this model.")
    db.refresh(obj)
    return make_response(PropertyDefinitionRead.model_validate(obj), status.HTTP_201_CREATED)


@router.get(
    "/{model_id}/property-definitions/{propdef_id}",
    response_model=PropertyDefinitionRead,
    summary="Get a property definition",
)
def get_property_definition(
    model_id: int,
    propdef_id: int,
    db: Session = Depends(get_db),
) -> JSONResponse:
    obj = get_or_404(db, PropertyDefinition, id=propdef_id, model_id=model_id)
    return make_response(PropertyDefinitionRead.model_validate(obj))


@router.put(
    "/{model_id}/property-definitions/{propdef_id}",
    response_model=PropertyDefinitionRead,
    summary="Update a property definition",
)
def update_property_definition(
    model_id: int,
    propdef_id: int,
    body: PropertyDefinitionUpdate,
    db: Session = Depends(get_db),
) -> JSONResponse:
    obj = get_or_404(db, PropertyDefinition, id=propdef_id, model_id=model_id)
    versions.check(db, model_id, "propertyDefinition", lambda: PropertyDefinitionRead.model_validate(obj), row=obj)
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(obj, field, value)
    bump_revision(db, model_id)
    commit_or_409(db, "A property definition with this xmiIdentifier or name already exists in this model.")
    db.refresh(obj)
    return make_response(PropertyDefinitionRead.model_validate(obj))


@router.delete(
    "/{model_id}/property-definitions/{propdef_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a property definition",
    description="Deletes the property definition and all associated property values (cascades).",
)
def delete_property_definition(
    model_id: int,
    propdef_id: int,
    db: Session = Depends(get_db),
) -> None:
    obj = get_or_404(db, PropertyDefinition, id=propdef_id, model_id=model_id)
    versions.check(db, model_id, "propertyDefinition", lambda: PropertyDefinitionRead.model_validate(obj), row=obj)
    db.delete(obj)
    bump_revision(db, model_id)
    db.commit()
