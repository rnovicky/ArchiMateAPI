"""
Linked models (BL-42): a model kept up to date from a file on the server, an
.archimate file or an exchange file (.xml, BL-47). See app/services/model_links.py.
"""

from typing import Optional

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.auth import authorize
from app.database import get_db
from app.models.archimate_model import ArchimateModel
from app.models.model_link import ModelLink
from app.routers._utils import bump_revision, get_or_404, make_response
from app.schemas.model import LinkFiles, LinkRequest, LinkResult, ModelLinkList, ModelLinkRead
from app.services import change_log
from app.services.model_links import link_file, list_link_files, update_linked_model

router = APIRouter(prefix="/models", dependencies=[Depends(authorize)], tags=["Linked models"])


def _result(done: dict, status_code: int = status.HTTP_200_OK) -> JSONResponse:
    return make_response(
        LinkResult(
            status=done["status"], model=done["model"], link=ModelLinkRead.of(done["link"]),
            warnings=done["warnings"], changes=done["changes"],
        ),
        status_code,
    )


# BL-57 (3.16.0)
OVERWRITE = ("Also when the model to link is not linked yet and was changed through the API since its last import: "
             "linking replaces it from the file and undoes those changes; without it 409 with `undoes`")


@router.post(
    "/linked",
    status_code=status.HTTP_201_CREATED,
    summary="Import an .archimate or .xml file on the server and link the model to it",
    description=(
        "Imports the file and links the model to it (an .archimate file is converted by Archi first; an .xml "
        "exchange file needs no Archi): a new model (201), or the "
        "model already linked to the file, else the one with the file's identifier, whose content is "
        "replaced (200). Several models with the identifier: 409 with them as `candidates`; "
        "`PUT …/{modelId}/link` links one of them, `asNew=true` imports a separate model. A file is linked "
        "to one model at most. A linked model is read-only "
        "and is updated from the file by hand (`POST …/link/update`) or every `intervalMinutes`."
    ),
)
def create_linked_model(
    body: LinkRequest,
    as_new: bool = Query(
        False, alias="asNew", description="Import a separate model even when models with the file's identifier exist",
    ),
    overwrite_changes: bool = Query(False, alias="overwriteChanges", description=OVERWRITE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    done = link_file(db, body.path, body.interval_minutes, as_new=as_new, overwrite_changes=overwrite_changes)
    return _result(done, status.HTTP_201_CREATED if done["status"] == "imported" else status.HTTP_200_OK)


@router.get(
    "/links",
    summary="The links of all models to their files",
    description="One item per linked model, by model id; models without a link are not listed.",
)
def list_links(db: Session = Depends(get_db)) -> JSONResponse:
    links = db.query(ModelLink).order_by(ModelLink.model_id).all()
    return make_response(ModelLinkList(items=[ModelLinkRead.of(link) for link in links]))


@router.get(
    "/link-files",
    summary="The files on the server that can be linked, one folder at a time",
    description=(
        "For a picker of the file to link (3.20.0). Without `folder`: the folders `LINKED_FILES_DIRS` allows. "
        "With it: its sub-folders and its `.archimate` and `.xml` files, each with its size, modification time "
        "(UTC) and `linkedTo`, the model already linked to it; `parent` is the folder above while that is still "
        "allowed. Hidden entries are left out; at most 1000 entries (`truncated`). A folder outside the "
        "allowed ones: 403; no such folder: 404; linking off (no `LINKED_FILES_DIRS`): 503. Role admin, as "
        "linking is: it shows the server's files."
    ),
)
def get_link_files(
    folder: Optional[str] = Query(None, description="Absolute path of a folder below an allowed one", max_length=1000),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return make_response(LinkFiles(**list_link_files(db, folder)))


@router.get("/{model_id}/link", summary="The model's link to its file")
def get_link(model_id: int, db: Session = Depends(get_db)) -> JSONResponse:
    get_or_404(db, ArchimateModel, id=model_id)
    link = get_or_404(db, ModelLink, model_id=model_id)
    return make_response(ModelLinkRead.of(link))


@router.put(
    "/{model_id}/link",
    summary="Link the model to an .archimate or .xml file, or change its link",
    description=(
        "With a new path, the file is converted and must hold this model (the same XMI identifier); the "
        "model's content is replaced from it. With the path it already has, only the interval changes."
    ),
)
def put_link(
    model_id: int, body: LinkRequest,
    overwrite_changes: bool = Query(False, alias="overwriteChanges", description=OVERWRITE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, ArchimateModel, id=model_id)
    link = db.get(ModelLink, model_id)
    if link is not None and link.path == body.path:
        link.interval_minutes = body.interval_minutes
        db.commit()
        return make_response(ModelLinkRead.of(link))
    done = link_file(db, body.path, body.interval_minutes, model_id=model_id, overwrite_changes=overwrite_changes)
    return make_response(ModelLinkRead.of(done["link"]))


@router.delete(
    "/{model_id}/link",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Unlink the model; it stays as it is and can be changed again",
)
def delete_link(model_id: int, db: Session = Depends(get_db)) -> None:
    model = get_or_404(db, ArchimateModel, id=model_id)
    link = get_or_404(db, ModelLink, model_id=model_id)
    db.delete(link)
    # 3.17.0: recorded, so that change events (MU-14) tell that the model may be changed now
    change_log.note(db, "unlink", model, before={"path": link.path})
    bump_revision(db, model_id)  # BL-58: its `master` changes, so the model's ETag must too
    db.commit()


@router.post(
    "/{model_id}/link/update",
    summary="Update the model from its file now",
    description=(
        "Does nothing when the file is the one of the last update (`unchanged`), unless `force=true`. "
        "A failure is also recorded in the link (`lastStatus: failed`)."
    ),
)
def update_link(
    model_id: int,
    force: bool = Query(False, description="Convert and import the file even when it has not changed"),
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, ArchimateModel, id=model_id)
    return _result(update_linked_model(db, model_id, force=force))
