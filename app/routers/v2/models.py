"""Import and export of a whole model, and what an export would warn about."""

from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, Response, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.auth import authorize
from app.config import settings
from app.database import get_db
from app.models.archimate_model import ArchimateModel
from app.models.organization import Organization
from app.models.view import View
from app.routers._utils import conditional, csv_choices, get_or_404, make_response
from app.schemas import ImportResult
from app.schemas.model import ExportCheck, ImportedModel
from app.services.archi_cli import (
    ArchiError, archimate_bytes_to_exchange, exchange_to_archimate, is_archimate, require_archi,
)
from app.services import snapshot
from app.services.sqlite_export import export_to_sqlite
from app.services.xmi_export import export_to_bytes, open_lines_report
from app.services.xmi_import import import_from_bytes

router = APIRouter(prefix="/models", dependencies=[Depends(authorize)])


@router.post(
    "/import",
    status_code=status.HTTP_201_CREATED,
    summary="Import model from XMI file",
    description=(
        "Accepts a multipart/form-data XMI file (field name: `file`) in ArchiMate 3 "
        "Open Exchange Format and imports it in a single transaction. Returns the "
        "created model and a list of warnings: one for every item the import "
        "skipped and every reference it dropped because it could not be resolved. "
        "With `replace=true`, a model with the file's xmiIdentifier is replaced by "
        "the file's content in the same transaction (200, with `changes`). Models may share an "
        "xmiIdentifier, e.g. when a model was copied by copying its file: a plain import of a file "
        "whose model is already there is refused (409, the models as `candidates`) unless "
        "`asNew=true` asks for a separate model, and when several models have the identifier, "
        "`modelId` says which one to replace. With "
        "`dryRun=true`, the import runs and is rolled back: the answer (200) says what it "
        "would do, and nothing is stored. Since 3.16.0 (BL-57) a model that is not linked and was changed "
        "through the API since its last import is replaced only with `overwriteChanges=true`; without it the "
        "answer is 409 with `undoes`: how many changes, by whom, the newest ones. `changes.undoes` says the same "
        "in a dry run and in the answer of a replace that undid them. An .archimate file (Archi's own format) is converted "
        "by Archi first, when the server has it (else 503)."
    ),
    tags=["Import / Export"],
)
async def import_model(
    file: UploadFile = File(..., description="ArchiMate 3 XMI file (.xml)"),
    replace: bool = Query(False, description="Replace the model with the file's xmiIdentifier, if there is one"),
    expected_revision: int | None = Query(
        None, alias="expectedRevision", ge=0,
        description="With replace: refuse (412) unless the model exists at this revision",
    ),
    dry_run: bool = Query(False, alias="dryRun", description="Run the import and roll it back: say what it would do, store nothing"),
    model_id: int | None = Query(
        None, alias="modelId", ge=1,
        description="With replace: the model to replace; it must have the file's xmiIdentifier",
    ),
    as_new: bool = Query(
        False, alias="asNew",
        description="Import a separate model even when models with the file's xmiIdentifier exist (not with replace)",
    ),
    overwrite_changes: bool = Query(
        False, alias="overwriteChanges",
        description=("BL-57 (3.16.0): with replace, also a model changed through the API since its last import; "
                     "without it such a replace is refused (409, with `undoes`)"),
    ),
    db: Session = Depends(get_db),
) -> JSONResponse:
    warnings: list[str] = []
    changes: dict = {}
    data = await file.read()
    if is_archimate(data):
        require_archi()
        try:
            data = await run_in_threadpool(archimate_bytes_to_exchange, data)
        except ArchiError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Archi could not convert the file: {exc}") from exc
    try:
        model_obj = import_from_bytes(
            data, db, xsd_dir=settings.xsd_dir, warnings=warnings,
            replace=replace, expected_revision=expected_revision, changes=changes, dry_run=dry_run,
            model_id=model_id, as_new=as_new, overwrite_changes=overwrite_changes,
        )
    except Exception:
        # A replacing import has deleted the old version by now: undo that too.
        db.rollback()
        raise
    result = ImportResult(
        model=ImportedModel.model_validate(model_obj), warnings=warnings, changes=changes or None, dry_run=dry_run,
    )
    return make_response(result, status.HTTP_200_OK if changes or dry_run else status.HTTP_201_CREATED)


@router.get(
    "/{model_id}/export",
    summary="Export model as XMI file",
    description=(
        "Returns the model serialised as an ArchiMate 3 Open Exchange Format XMI file "
        "(UTF-8 encoded XML). The response Content-Type is `application/xml` and the "
        "Content-Disposition header suggests a filename. `X-Open-Lines` gives the number "
        "of lines without ends in the model's views: the XSD allows them, Archi refuses "
        "to import them. With `omitOpenLines=true` they are left out, with the connections "
        "that end on them. `GET …/export/check` lists them. `format=archimate` gives Archi's own "
        "format, converted by Archi (else 503); lines without ends are always left out there. "
        "`format=sqlite` (3.13.0) gives an SQLite database with the API's schema holding this model only, "
        "with its ids; users, keys, the record of changes and file links are left out. "
        "Since 3.15.0 (BL-56) the `xml` and `archimate` exports hold the views of the model's source only; "
        "`include=created` adds the created views, in a folder 'Views created in ArchiMate Tools' and with "
        "the property 'ArchiMate Tools origin' = created. The `sqlite` copy always holds both."
    ),
    tags=["Import / Export"],
    response_class=Response,
    responses={200: {"content": {"application/xml": {}}, "description": "ArchiMate 3 XMI file"}},
)
def export_model(
    model_id: int,
    omit_open_lines: bool = Query(
        False, alias="omitOpenLines",
        description="Leave out lines without ends, and the connections that end on them",
    ),
    format: Literal["xml", "archimate", "sqlite"] = Query(
        "xml", description="`xml`: the exchange format; `archimate`: Archi's own; `sqlite`: an SQLite database (3.13.0)"),
    include: str | None = Query(
        None, description="`created` (3.15.0, BL-56): also the created views; without it the source's views only"),
    db: Session = Depends(get_db),
) -> Response:
    include_created = "created" in csv_choices("include", include, ("created",))
    if format == "sqlite":
        get_or_404(db, ArchimateModel, id=model_id)
        return Response(content=export_to_sqlite(model_id, db), media_type="application/vnd.sqlite3",
                        headers={"Content-Disposition": f'attachment; filename="model_{model_id}.sqlite"'})
    open_lines: list = []
    archimate = format == "archimate"
    if archimate:
        require_archi()
    content = export_to_bytes(model_id, db, omit_open_lines=omit_open_lines or archimate, open_lines=open_lines,
                              include_created=include_created)
    if archimate:
        try:
            content = exchange_to_archimate(content)
        except ArchiError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Archi could not convert the model: {exc}") from exc
    extension = "archimate" if archimate else "xml"
    return Response(
        content=content,
        media_type="application/xml",
        headers={
            "Content-Disposition": f'attachment; filename="model_{model_id}.{extension}"',
            "X-Open-Lines": str(len(open_lines)),
        },
    )


@router.get(
    "/{model_id}/export/check",
    response_model=ExportCheck,
    summary="What an export would warn about",
    description=(
        "Lists the lines without ends in the model's views, with what each lacks, "
        "and says how many connections `omitOpenLines=true` would leave out of the "
        "export. An empty `openLines` means the export has nothing to warn about."
    ),
    tags=["Import / Export"],
)
def check_export(model_id: int, db: Session = Depends(get_db)) -> JSONResponse:
    return make_response(ExportCheck.model_validate(open_lines_report(model_id, db)))


@router.get(
    "/{model_id}/snapshot",
    summary="Get everything about a model in one answer",
    description=(
        "The model with all of its elements and relationships (complete, with properties), its views with "
        "their nodes and connections, its folder tree, property definitions, model properties, metadata, "
        "statistics, property index and quality report, read from one state of the database (3.14.0). Each part is what its "
        "own endpoint returns. Meant for a copy of the model that is browsed without the API, such as the "
        "ArchiMate Browser's offline copy; `exportedAt` and `exportedBy` say when and by whom it was taken. "
        "With `folder` and/or `view` (3.19.0), a part of the model: what is filed in the folder and below it, "
        "the views, what they show, the ends of the relationships and the relationships among the elements; "
        "its statistics and property index are the part's, its quality report the model's for the part, and "
        "`scope` says what was asked for."
    ),
    tags=["Import / Export"],
)
def get_snapshot(
    model_id: int, request: Request,
    folder: int | None = Query(None, description="Only what is filed in this folder and below it (3.19.0)"),
    view: list[int] | None = Query(None, description="Only these views and what they show (repeatable; 3.19.0)"),
    db: Session = Depends(get_db),
) -> Response:
    model = get_or_404(db, ArchimateModel, id=model_id)
    if folder is None and not view:
        return conditional(request, model, "snapshot", {}, lambda: snapshot.build(db, model))
    if folder is not None:
        get_or_404(db, Organization, id=folder, model_id=model_id)
    for view_id in view or []:
        get_or_404(db, View, id=view_id, model_id=model_id)
    params = {"folder": folder, "view": ",".join(map(str, sorted(view or [])))}
    return conditional(request, model, "snapshot", params,
                       lambda: snapshot.scoped(snapshot.build(db, model), folder, sorted(set(view or []))))
