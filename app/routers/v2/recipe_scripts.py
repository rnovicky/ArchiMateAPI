"""v2 (3.24.0): recipe scripts, which make the recipes of many diagrams at once (RECIPE_SCRIPTS.md).

3.25.0: the scripts kept with the model (each run keeps its text), and a single recipe edited as the script of one
diagram. 3.26.0: a script kept without running it, as a live template. 3.28.0: deleting all the recipes a script made.
"""

from typing import Optional

from fastapi import APIRouter, Depends, Response, status
from fastapi.responses import JSONResponse
from pydantic import Field
from sqlalchemy.orm import Session

from app.auth import authorize
from app.database import get_db
from app.models.archimate_model import ArchimateModel
from app.routers._utils import get_or_404
from app.schemas.common import AppBaseModel
from app.services.recipe_script import run as scripts
from app.services.recipe_script.decompile import decompile
from app.services.recipe_script.syntax import MAX_SCRIPT

router = APIRouter(prefix="/models", tags=["Recipe scripts"], dependencies=[Depends(authorize)])


class RecipeScriptCheck(AppBaseModel):
    script: str = Field(max_length=MAX_SCRIPT, description="The text of the script")


class RecipeScriptRun(RecipeScriptCheck):
    delete_obsolete: bool = Field(False, description="Also delete the recipes an earlier run made that the script no "
                                                     "longer makes")


class RecipeScriptKeep(RecipeScriptCheck):
    live: bool = Field(True, description="Keep it as a live template (its diagrams worked out whenever asked for, no "
                                         "views); false keeps it as a script to run later")


class RecipeScriptDeleteRecipes(AppBaseModel):
    script: str = Field(min_length=1, max_length=400, description="The script's name (its `script` line)")
    forget: bool = Field(False, description="Also forget the script's kept text")
    expected_revision: Optional[int] = Field(None, description="The model's revision as read; another answers 409 "
                                                               "and nothing is deleted")


class RecipeCheck(AppBaseModel):
    script: str = Field(max_length=MAX_SCRIPT, description="The script of the recipe: one diagram block")
    keep_documentation: bool = Field(False, description="Without a documentation line, keep the recipe's "
                                                        "documentation (true when GET answered "
                                                        "documentationInScript false); otherwise it is cleared")


class RecipeSave(RecipeCheck):
    detach: bool = Field(False, description="For a recipe made by a recipe script: save it all the same and detach it "
                                            "from the script, whose runs then leave it alone")
    expected_version: Optional[str] = Field(None, description="The view's version as read; another answers 412")


@router.post(
    "/{model_id}/recipe-scripts/check",
    summary="Check a recipe script: what running it would make (a dry run)",
)
def check_script(model_id: int, body: RecipeScriptCheck, db: Session = Depends(get_db)) -> JSONResponse:
    get_or_404(db, ArchimateModel, id=model_id)
    return JSONResponse(scripts.check(db, model_id, body.script))


@router.post(
    "/{model_id}/recipe-scripts/run",
    summary="Run a recipe script: make and update its recipes in one transaction, and keep its text",
)
def run_script(model_id: int, body: RecipeScriptRun, db: Session = Depends(get_db)) -> JSONResponse:
    model = get_or_404(db, ArchimateModel, id=model_id)
    return JSONResponse(scripts.run(db, model, body.script, body.delete_obsolete))


@router.get(
    "/{model_id}/recipe-scripts",
    summary="The recipe scripts of a model: those kept, and those that made recipes (3.25.0)",
)
def list_scripts(model_id: int, db: Session = Depends(get_db)) -> JSONResponse:
    get_or_404(db, ArchimateModel, id=model_id)
    return JSONResponse(scripts.list_stored(db, model_id))


@router.post(
    "/{model_id}/recipe-scripts",
    summary="Keep a recipe script without running it: as a live template, or to run later (3.26.0)",
)
def keep_script(model_id: int, body: RecipeScriptKeep, db: Session = Depends(get_db)) -> JSONResponse:
    model = get_or_404(db, ArchimateModel, id=model_id)
    return JSONResponse(scripts.keep(db, model, body.script, body.live))


@router.post(
    "/{model_id}/recipe-scripts/delete-recipes",
    summary="Delete all the recipes a recipe script made, e.g. after running a wrong script (3.28.0)",
)
def delete_script_recipes(model_id: int, body: RecipeScriptDeleteRecipes, db: Session = Depends(get_db)) -> JSONResponse:
    model = get_or_404(db, ArchimateModel, id=model_id)
    return JSONResponse(scripts.delete_recipes(db, model, body.script, forget=body.forget,
                                               expected_revision=body.expected_revision))


@router.get(
    "/{model_id}/recipe-scripts/{script_id}/recipes",
    summary="The diagrams a kept recipe script makes from the model as it is now (3.26.0)",
)
def expand_script(model_id: int, script_id: int, db: Session = Depends(get_db)) -> JSONResponse:
    get_or_404(db, ArchimateModel, id=model_id)
    return JSONResponse(scripts.expand(db, model_id, script_id))


@router.get(
    "/{model_id}/recipe-scripts/{script_id}",
    summary="A kept recipe script, with its text (3.25.0)",
)
def get_script(model_id: int, script_id: int, db: Session = Depends(get_db)) -> JSONResponse:
    get_or_404(db, ArchimateModel, id=model_id)
    return JSONResponse(scripts.get_stored(db, model_id, script_id))


@router.delete(
    "/{model_id}/recipe-scripts/{script_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Forget the text of a recipe script; its recipes stay (3.25.0)",
)
def delete_script(model_id: int, script_id: int, db: Session = Depends(get_db)) -> Response:
    get_or_404(db, ArchimateModel, id=model_id)
    scripts.delete_stored(db, model_id, script_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/{model_id}/views/{view_id}/recipe-script",
    summary="A recipe as the script of one diagram, to edit it (3.25.0)",
)
def get_recipe_script(model_id: int, view_id: int, db: Session = Depends(get_db)) -> JSONResponse:
    get_or_404(db, ArchimateModel, id=model_id)
    return JSONResponse(decompile(db, model_id, scripts.recipe_view(db, model_id, view_id)))


@router.post(
    "/{model_id}/views/{view_id}/recipe-script/check",
    summary="Check the script of one recipe: what saving it would change (3.25.0)",
)
def check_recipe_script(model_id: int, view_id: int, body: RecipeCheck, db: Session = Depends(get_db)) -> JSONResponse:
    get_or_404(db, ArchimateModel, id=model_id)
    view = scripts.recipe_view(db, model_id, view_id)
    return JSONResponse(scripts.check_view(db, view, body.script, body.keep_documentation))


@router.put(
    "/{model_id}/views/{view_id}/recipe-script",
    summary="Save the script of one recipe into it: its name, documentation and recipe (3.25.0)",
)
def save_recipe_script(model_id: int, view_id: int, body: RecipeSave, db: Session = Depends(get_db)) -> JSONResponse:
    model = get_or_404(db, ArchimateModel, id=model_id)
    view = scripts.recipe_view(db, model_id, view_id)
    return JSONResponse(scripts.save_view(db, model, view, body.script, keep_documentation=body.keep_documentation,
                                          detach=body.detach, expected_version=body.expected_version))
