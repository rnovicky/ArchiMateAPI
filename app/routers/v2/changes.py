"""v2: BL-13, changes to a model's content in one request and one transaction (see app/services/changes.py)."""

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.auth import authorize
from app.database import get_db
from app.models.archimate_model import ArchimateModel
from app.routers._utils import get_or_404
from app.schemas.changes import MAX_OPERATIONS, ChangesRequest
from app.services import changes

router = APIRouter(prefix="/models", tags=["Changes"], dependencies=[Depends(authorize)])


@router.post(
    "/{model_id}/changes",
    summary="Apply changes to a model in one transaction",
    description=(
        f"Up to {MAX_OPERATIONS} operations on the content of a model, applied in order and in one transaction: "
        "createElement, updateElement, deleteElement, createRelationship, updateRelationship, deleteRelationship, "
        "setProperty, removeProperty, fileItem, createFolder, updateFolder, deleteFolder (3.10.0). An operation names an existing item by `id`, or one made by an "
        "earlier operation by the `ref` that operation gave it. The first operation that fails rolls everything "
        "back; the error names it. `expectedRevision` applies the changes only to that revision of the model "
        "(412 otherwise). The relationships ArchiMate allows are checked as by the single endpoints "
        "(RELATIONSHIP_RULES); what lenient keeps is in `warnings`. Needs the role editor."
    ),
)
def apply_changes(model_id: int, body: ChangesRequest, db: Session = Depends(get_db)) -> JSONResponse:
    model = get_or_404(db, ArchimateModel, id=model_id)
    return JSONResponse(changes.apply(db, model, body))
