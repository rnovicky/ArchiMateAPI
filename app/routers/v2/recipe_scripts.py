"""v2 (3.24.0): recipe scripts, which make the recipes of many diagrams at once (RECIPE_SCRIPTS.md)."""

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import Field
from sqlalchemy.orm import Session

from app.auth import authorize
from app.database import get_db
from app.models.archimate_model import ArchimateModel
from app.routers._utils import get_or_404
from app.schemas.common import AppBaseModel
from app.services.recipe_script import run as scripts
from app.services.recipe_script.syntax import MAX_SCRIPT

router = APIRouter(prefix="/models", tags=["Recipe scripts"], dependencies=[Depends(authorize)])


class RecipeScriptCheck(AppBaseModel):
    script: str = Field(max_length=MAX_SCRIPT, description="The text of the script")


class RecipeScriptRun(RecipeScriptCheck):
    delete_obsolete: bool = Field(False, description="Also delete the recipes an earlier run made that the script no "
                                                     "longer makes")


@router.post(
    "/{model_id}/recipe-scripts/check",
    summary="Check a recipe script: what running it would make (a dry run)",
)
def check_script(model_id: int, body: RecipeScriptCheck, db: Session = Depends(get_db)) -> JSONResponse:
    get_or_404(db, ArchimateModel, id=model_id)
    return JSONResponse(scripts.check(db, model_id, body.script))


@router.post(
    "/{model_id}/recipe-scripts/run",
    summary="Run a recipe script: make and update its recipes in one transaction",
)
def run_script(model_id: int, body: RecipeScriptRun, db: Session = Depends(get_db)) -> JSONResponse:
    model = get_or_404(db, ArchimateModel, id=model_id)
    return JSONResponse(scripts.run(db, model, body.script, body.delete_obsolete))
