"""v2: MU-16, MU-17 (3.11.0), the record of changes of a model. Role editor (app/auth.py)."""

import datetime

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.auth import authorize
from app.database import get_db
from app.models.archimate_model import ArchimateModel
from app.models.change_entry import ChangeEntry
from app.routers._utils import Paging, paging
from app.services.change_log import entry_json

router = APIRouter(prefix="/models", tags=["History"], dependencies=[Depends(authorize)])


@router.get(
    "/{model_id}/history",
    summary="The record of changes of a model",
    description=(
        "Who changed what in the model, and when: one entry per item changed (create, update, delete), "
        "with the fields before and after, the user, the key's label, the client and the request's id; "
        "one entry for an import or replace, and for deleting the model. Newest first. Also for a model "
        "that has been deleted; a model created later under the same id has a record of its own. Needs the "
        "role editor. Since 3.11.0."
    ),
)
def history(
    model_id: int,
    kind: str | None = Query(None, description="element, relationship, view, node, connection, folder, filing, "
                                               "property, propertyDefinition, metadata, model"),
    item_id: int | None = Query(None, alias="itemId", description="Only this item (with `kind`). Ids are given anew by "
                                                            "a replace and may be given again after a deletion: "
                                                            "prefer xmiIdentifier"),
    xmi_identifier: str | None = Query(None, alias="xmiIdentifier", description="Only the item with this XMI identifier, "
                                                                      "across replaces of the model"),
    user: str | None = Query(None, description="Only the changes of this user"),
    op: str | None = Query(None, description="create, update, delete, import, replace, deleteModel"),
    since: datetime.datetime | None = Query(None, description="From this time (UTC)"),
    until: datetime.datetime | None = Query(None, description="Before this time (UTC)"),
    p: Paging = Depends(paging),
    db: Session = Depends(get_db),
) -> JSONResponse:
    q = db.query(ChangeEntry).filter(ChangeEntry.model_id == model_id, *_this_model(db, model_id))
    for column, value in ((ChangeEntry.kind, kind), (ChangeEntry.item_id, item_id),
                          (ChangeEntry.xmi_identifier, xmi_identifier), (ChangeEntry.user_name, user), (ChangeEntry.op, op)):
        if value is not None:
            q = q.filter(column == value)
    if since is not None:
        q = q.filter(ChangeEntry.time >= _naive_utc(since))
    if until is not None:
        q = q.filter(ChangeEntry.time < _naive_utc(until))
    total = q.count()
    rows = q.order_by(ChangeEntry.id.desc()).offset(p.offset).limit(p.limit).all()
    return JSONResponse({"items": [entry_json(e) for e in rows], "total": total, "limit": p.limit, "offset": p.offset})


def _this_model(db: Session, model_id: int) -> list:
    """
    SQLite gives the id of a deleted model to the next one, and the entries of a deleted model stay: only
    the entries of the model that has the id now (after the last deleteModel), or, when there is none, of
    the last one deleted (between the two last deleteModel entries).
    """
    deletions = [i for (i,) in db.query(ChangeEntry.id).filter(
        ChangeEntry.model_id == model_id, ChangeEntry.op == "deleteModel").order_by(ChangeEntry.id.desc()).limit(2)]
    if not deletions:
        return []
    if db.get(ArchimateModel, model_id) is not None:
        return [ChangeEntry.id > deletions[0]]
    return [ChangeEntry.id <= deletions[0]] + ([ChangeEntry.id > deletions[1]] if len(deletions) > 1 else [])


def _naive_utc(value: datetime.datetime) -> datetime.datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(datetime.timezone.utc).replace(tzinfo=None)
