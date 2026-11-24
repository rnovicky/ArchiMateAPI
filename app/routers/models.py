"""
CRUD endpoints for top-level ArchiMate models. Import, export and search are
in app/routers/v2/.
"""

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.auth import authorize
from app.database import get_db
from app.models.archimate_model import ArchimateModel
from app.services import versions
from app.routers._utils import bump_revision, commit_or_409, get_or_404, make_response, paging, Paging
from app.schemas import ModelCreate, ModelList, ModelRead, ModelUpdate
from app.services.model_identity import IdentifierConflict, describe, models_with_identifier

router = APIRouter(
    prefix="/models",
    tags=["Models"],
    dependencies=[Depends(authorize)],
)



# ------------------------------------------------------------------ list / create

@router.get(
    "",
    response_model=ModelList,
    summary="List all models",
    description="Returns a paginated list of all ArchiMate models in the database.",
)
def list_models(
    p: Paging = Depends(paging),
    db: Session = Depends(get_db),
) -> JSONResponse:
    total = db.query(ArchimateModel).count()
    rows = db.query(ArchimateModel).order_by(ArchimateModel.id).offset(p.offset).limit(p.limit).all()
    payload = ModelList(
        items=[ModelRead.model_validate(r) for r in rows],
        total=total,
        limit=p.limit,
        offset=p.offset,
    )
    return make_response(payload)


@router.post(
    "",
    response_model=ModelRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a model",
)
def create_model(
    body: ModelCreate,
    db: Session = Depends(get_db),
) -> JSONResponse:
    _refuse_used_identifier(db, body.xmi_identifier, body.name)
    obj = ArchimateModel(**body.model_dump())
    db.add(obj)
    commit_or_409(db)
    db.refresh(obj)
    return make_response(ModelRead.model_validate(obj), status.HTTP_201_CREATED)


def _refuse_used_identifier(db: Session, identifier: str, name: str) -> None:
    """409 when a model has this identifier: only an import may make a copy (asNew, BL-45)."""
    used = models_with_identifier(db, identifier)
    if used:
        raise IdentifierConflict(f"A model with xmiIdentifier '{identifier}' already exists: {describe(used)}.", used, name)


# ------------------------------------------------------------------ single model

@router.get(
    "/{model_id}",
    response_model=ModelRead,
    summary="Get a model",
)
def get_model(
    model_id: int,
    db: Session = Depends(get_db),
) -> JSONResponse:
    obj = get_or_404(db, ArchimateModel, id=model_id)
    return _with_etag(make_response(ModelRead.model_validate(obj)), obj)


@router.put(
    "/{model_id}",
    response_model=ModelRead,
    summary="Update a model",
)
def update_model(
    model_id: int,
    body: ModelUpdate,
    db: Session = Depends(get_db),
) -> JSONResponse:
    obj = get_or_404(db, ArchimateModel, id=model_id)
    versions.check_model(db, obj)
    changes = body.model_dump(exclude_unset=True)
    if changes.get("xmi_identifier") not in (None, obj.xmi_identifier):
        _refuse_used_identifier(db, changes["xmi_identifier"], changes.get("name") or obj.name)
    for field, value in changes.items():
        setattr(obj, field, value)
    bump_revision(db, model_id)
    commit_or_409(db)
    db.refresh(obj)
    return _with_etag(make_response(ModelRead.model_validate(obj)), obj)


def _with_etag(response: JSONResponse, model: ArchimateModel) -> JSONResponse:
    """MU-7 (3.12.0): the model's ETag is its revision; PUT and DELETE take it as If-Match."""
    response.headers["ETag"] = versions.etag(versions.model_version(model))
    return response


@router.delete(
    "/{model_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a model",
    description="Deletes the model and all owned elements, relationships, properties, and organizations.",
)
def delete_model(
    model_id: int,
    db: Session = Depends(get_db),
) -> None:
    obj = get_or_404(db, ArchimateModel, id=model_id)
    versions.check_model(db, obj)
    db.delete(obj)
    db.commit()
