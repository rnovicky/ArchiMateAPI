"""v2: analyses of a whole model. HLP-10, the quality report."""

from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.auth import authorize
from app.database import get_db
from app.models.archimate_model import ArchimateModel
from app.routers._utils import Paging, conditional, csv_choices, get_or_404, paging
from app.services import quality

router = APIRouter(prefix="/models", tags=["Analysis"], dependencies=[Depends(authorize)])


@router.get(
    "/{model_id}/analysis/quality",
    summary="Get the quality report of a model",
    description=(
        "Items that are probably unfinished or wrong, one paged list per check: elements in no "
        "view, elements without relationships, elements, relationships and views filed in no "
        "folder, elements of one type with the same name (without regard to case and to spaces "
        "at the ends), views without nodes, and labels with no text, no concept and no view to "
        "open (what a drill-down link becomes when its view is deleted), and relationships whose type "
        "ArchiMate does not allow between the types of their ends (`relationshipsNotAllowed`, since "
        "3.7.0; see `GET /metamodel/relationships`). `limit` and `offset` "
        "apply to each list; `total` is the number found. Lists are ordered by name without "
        "regard to case, then id (since 3.6.0)."
    ),
)
def get_quality(
    model_id: int,
    request: Request,
    checks: Optional[str] = Query(
        None, description="Comma-separated checks to run, from those listed in the description. Default: all."
    ),
    p: Paging = Depends(paging),
    db: Session = Depends(get_db),
) -> Response:
    model = get_or_404(db, ArchimateModel, id=model_id)
    wanted = csv_choices("checks", checks, quality.CHECKS) or list(quality.CHECKS)

    def build() -> dict:
        result = {}
        for check in quality.CHECKS:
            if check in wanted:
                found = quality.RUN[check](db, model_id)
                result[check] = {
                    "items": found[p.offset : p.offset + p.limit],
                    "total": len(found), "limit": p.limit, "offset": p.offset,
                }
        return {"modelId": model_id, "revision": model.revision, "checks": result}

    params = {"checks": wanted, "limit": p.limit, "offset": p.offset}
    return conditional(request, model, "quality", params, build)
