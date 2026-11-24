"""
CRUD endpoints for model-level <metadata> / <schemaInfo> blocks.
Path prefix: /models/{model_id}/metadata
"""

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.auth import authorize
from app.database import get_db
from app.models.archimate_model import ArchimateModel
from app.models.model_metadata import ModelMetadata
from app.services import versions
from app.routers._utils import bump_revision, get_or_404, make_response
from app.schemas import ModelMetadataCreate, ModelMetadataRead, ModelMetadataUpdate

router = APIRouter(
    prefix="/models",
    tags=["Metadata"],
    dependencies=[Depends(authorize)],
)


@router.get(
    "/{model_id}/metadata",
    response_model=list[ModelMetadataRead],
    summary="List model metadata blocks",
    description=(
        "Returns all <schemaInfo> blocks for the model's <metadata> element. "
        "The XSD's inline (single-block) form is normalized to one implicit row on import."
    ),
)
def list_model_metadata(
    model_id: int,
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, ArchimateModel, id=model_id)
    rows = (
        db.query(ModelMetadata)
        .filter_by(model_id=model_id)
        .order_by(ModelMetadata.sort_order)
        .all()
    )
    content = [ModelMetadataRead.model_validate(r).model_dump(by_alias=True, mode="json") for r in rows]
    return JSONResponse(content=content)


@router.post(
    "/{model_id}/metadata",
    response_model=ModelMetadataRead,
    status_code=status.HTTP_201_CREATED,
    summary="Add a metadata block",
)
def create_model_metadata(
    model_id: int,
    body: ModelMetadataCreate,
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, ArchimateModel, id=model_id)
    obj = ModelMetadata(model_id=model_id, **body.model_dump())
    db.add(obj)
    bump_revision(db, model_id)
    db.commit()
    db.refresh(obj)
    return make_response(ModelMetadataRead.model_validate(obj), status.HTTP_201_CREATED)


@router.get(
    "/{model_id}/metadata/{metadata_id}",
    response_model=ModelMetadataRead,
    summary="Get a metadata block",
)
def get_model_metadata(
    model_id: int,
    metadata_id: int,
    db: Session = Depends(get_db),
) -> JSONResponse:
    obj = get_or_404(db, ModelMetadata, id=metadata_id, model_id=model_id)
    return make_response(ModelMetadataRead.model_validate(obj))


@router.put(
    "/{model_id}/metadata/{metadata_id}",
    response_model=ModelMetadataRead,
    summary="Update a metadata block",
)
def update_model_metadata(
    model_id: int,
    metadata_id: int,
    body: ModelMetadataUpdate,
    db: Session = Depends(get_db),
) -> JSONResponse:
    obj = get_or_404(db, ModelMetadata, id=metadata_id, model_id=model_id)
    versions.check(db, model_id, "metadata", lambda: ModelMetadataRead.model_validate(obj), row=obj)
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(obj, field, value)
    bump_revision(db, model_id)
    db.commit()
    db.refresh(obj)
    return make_response(ModelMetadataRead.model_validate(obj))


@router.delete(
    "/{model_id}/metadata/{metadata_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a metadata block",
)
def delete_model_metadata(
    model_id: int,
    metadata_id: int,
    db: Session = Depends(get_db),
) -> None:
    obj = get_or_404(db, ModelMetadata, id=metadata_id, model_id=model_id)
    versions.check(db, model_id, "metadata", lambda: ModelMetadataRead.model_validate(obj), row=obj)
    db.delete(obj)
    bump_revision(db, model_id)
    db.commit()
