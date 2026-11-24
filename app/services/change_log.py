"""
MU-16 (3.11.0): the record of changes. Every change to a model's content made
through a session of app.database is recorded, one entry per item: who (the
user, the key's label, the client), when, which item, the fields before and
after. The entries are written in the transaction of the change, just before
it is committed, so a change that rolls back leaves none.

How: after each flush the new, changed and deleted objects of the kinds in
_KINDS are noted in session.info; before the commit the notes become rows of
change_log, each with the model's revision after the change. Imports and
replaces are recorded as one entry (quiet() and note()); a deleted model as
one entry, without its content.
"""

from __future__ import annotations

import contextlib
import datetime
import decimal
import enum
import logging
from typing import Any, Iterator

from sqlalchemy import delete, event, insert, inspect, select
from sqlalchemy.orm import Session

from app import context
from app.config import settings
from app.models.archimate_model import ArchimateModel
from app.models.change_entry import ChangeEntry
from app.models.connection import Connection
from app.models.element import Element
from app.models.model_metadata import ModelMetadata
from app.models.node import Node
from app.models.organization import Organization
from app.models.property_definition import PropertyDefinition
from app.models.property_value import PropertyValue
from app.models.relationship import Relationship
from app.models.view import View

logger = logging.getLogger(__name__)

_KINDS: dict[type, str] = {
    ArchimateModel: "model", Element: "element", Relationship: "relationship", View: "view", Node: "node",
    Connection: "connection", Organization: "folder", PropertyValue: "property",
    PropertyDefinition: "propertyDefinition", ModelMetadata: "metadata",
}
# Not recorded: what identifies the row or changes by itself.
_SKIP = {"id", "model_id", "revision", "etag_salt", "name_folded", "documentation_folded", "value_folded"}
_NOTES = "change_log.notes"
_QUIET = "change_log.quiet"
_last_cleanup: datetime.datetime | None = None


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


def _camel(name: str) -> str:
    head, *rest = name.split("_")
    return head + "".join(p.title() for p in rest)


def _plain(value: Any) -> Any:
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, (datetime.date, datetime.time)):
        return value.isoformat()
    if isinstance(value, decimal.Decimal):  # a Numeric column (font size): JSON has no Decimal (fix in 3.12.0)
        return int(value) if value == value.to_integral_value() else float(value)
    return value


def _columns(obj) -> list[str]:
    return [a.key for a in inspect(obj).mapper.column_attrs if a.key not in _SKIP]


def _values(obj) -> dict[str, Any]:
    return {_camel(k): _plain(getattr(obj, k)) for k in _columns(obj)}


def _changed(obj) -> tuple[dict[str, Any], dict[str, Any]]:
    state = inspect(obj)
    before, after = {}, {}
    for key in _columns(obj):
        history = state.attrs[key].history
        if history.has_changes():
            old = history.deleted[0] if history.deleted else None
            new = history.added[0] if history.added else None
            if _plain(old) != _plain(new):
                before[_camel(key)], after[_camel(key)] = _plain(old), _plain(new)
    return before, after


def _model_of(session: Session, obj) -> int | None:
    if isinstance(obj, ArchimateModel):
        return obj.id
    model_id = getattr(obj, "model_id", None)
    if model_id is None and isinstance(obj, PropertyValue):
        model_id = session.connection().execute(
            select(PropertyDefinition.model_id).where(PropertyDefinition.id == obj.property_definition_id)).scalar()
    return model_id


def _kind(obj) -> str:
    kind = _KINDS[type(obj)]
    if kind == "folder" and obj.label is None:
        return "filing"  # an item of a folder: an element, relationship or view filed there
    return kind


def _name(session: Session, obj) -> str | None:
    if isinstance(obj, Organization):
        return obj.label
    if isinstance(obj, PropertyValue):
        return session.connection().execute(
            select(PropertyDefinition.name).where(PropertyDefinition.id == obj.property_definition_id)).scalar()
    return getattr(obj, "name", None)


def _note(session: Session, op: str, obj, before, after) -> None:
    session.info.setdefault(_NOTES, []).append({
        "time": _now(), "model_id": _model_of(session, obj), "op": op, "kind": _kind(obj),
        "item_id": getattr(obj, "id", None), "xmi_identifier": getattr(obj, "xmi_identifier", None),
        "name": _name(session, obj), "before": before, "after": after,
        "model_name": obj.name if isinstance(obj, ArchimateModel) else None,
    })


@event.listens_for(Session, "after_flush")
def _after_flush(session: Session, _flush_context) -> None:
    if session.info.get(_QUIET):
        return
    gone = {o.id for o in session.deleted if isinstance(o, ArchimateModel)}
    for obj in session.deleted:
        if isinstance(obj, ArchimateModel):
            session.info.setdefault(_NOTES, []).append({
                "time": _now(), "model_id": obj.id, "model_name": obj.name, "op": "deleteModel", "kind": "model",
                "item_id": obj.id, "xmi_identifier": obj.xmi_identifier, "name": obj.name,
                "before": {"name": obj.name, "revision": obj.revision}, "after": None})
        elif type(obj) in _KINDS and _model_of(session, obj) not in gone:
            _note(session, "delete", obj, _values(obj), None)
    for obj in session.new:
        if type(obj) in _KINDS:
            _note(session, "create", obj, None, _values(obj))
    for obj in session.dirty:
        if type(obj) in _KINDS and session.is_modified(obj, include_collections=False):
            before, after = _changed(obj)
            if after:
                _note(session, "update", obj, before, after)


@event.listens_for(Session, "before_commit")
def _before_commit(session: Session) -> None:
    if session.new or session.dirty or session.deleted:
        session.flush()  # the commit would flush them after this event: noted now instead
    notes = session.info.pop(_NOTES, [])
    if not notes:
        return
    ids = {n["model_id"] for n in notes if n["model_id"] is not None}
    models = {row.id: row for row in session.connection().execute(
        select(ArchimateModel.id, ArchimateModel.name, ArchimateModel.revision).where(ArchimateModel.id.in_(ids)))}
    caller = context.current()
    rows = []
    for n in notes:
        m = models.get(n["model_id"])
        rows.append({**n, "model_name": m.name if m else n["model_name"], "revision": m.revision if m else None,
                     "user_name": caller.user, "key_label": caller.key_label, "client": caller.client,
                     "request_id": caller.request_id})
    session.connection().execute(insert(ChangeEntry.__table__), rows)
    _clean_up(session)


@event.listens_for(Session, "after_soft_rollback")
def _after_rollback(session: Session, _previous_transaction) -> None:
    session.info.pop(_NOTES, None)


@contextlib.contextmanager
def quiet(session: Session) -> Iterator[None]:
    """Changes made inside are not recorded one by one: an import records itself with note()."""
    session.info[_QUIET] = True
    try:
        yield
    finally:
        session.info.pop(_QUIET, None)


def note(session: Session, op: str, model: ArchimateModel, after: dict[str, Any] | None = None,
         before: dict[str, Any] | None = None) -> None:
    """One entry for the model as a whole (an import, a replace), written with the next commit."""
    session.info.setdefault(_NOTES, []).append({
        "time": _now(), "model_id": model.id, "model_name": model.name, "op": op, "kind": "model",
        "item_id": model.id, "xmi_identifier": model.xmi_identifier, "name": model.name,
        "before": before, "after": after})


def note_item(session: Session, op: str, obj, after: dict[str, Any] | None = None,
              before: dict[str, Any] | None = None) -> None:
    """One entry for an item whose parts changed together, written with the next commit (BL-56: a view's content)."""
    _note(session, op, obj, before, after)


# Entries that are not edits of the model's content: the import or replace itself, and the model made empty
_NOT_EDITS = {"import", "replace", "deleteModel", "unlink"}
# A created view's content (BL-56): a replace keeps created views, so their changes are not undone by one
_CREATED_VIEW_OPS = {"createContent", "updateContent"}


def edits_since_import(session: Session, model_id: int, *, last: int = 5) -> dict[str, Any]:
    """
    BL-57 (3.16.0): what the record of changes holds for a model since its last import or replace (or since it
    was made, without one): the edits a replace from a file would undo. Changes of created views are left out,
    since a replace keeps them. As far as the record goes: CHANGE_LOG_DAYS may have dropped older entries.
    Returns { count, users, clients, since, last: [newest first] }; count 0 when there is nothing to lose.
    """
    # Where this model's own story starts: its last import or replace, or its creation. By entry, not by revision:
    # SQLite gives the id of a deleted model to the next one, and the deleted model's entries keep that id.
    start = session.execute(
        select(ChangeEntry.id, ChangeEntry.op, ChangeEntry.time).where(
            ChangeEntry.model_id == model_id, ChangeEntry.kind == "model",
            ChangeEntry.op.in_(("import", "replace", "create", "deleteModel")))
        .order_by(ChangeEntry.id.desc()).limit(1)).first()
    query = select(ChangeEntry).where(ChangeEntry.model_id == model_id, ChangeEntry.op.not_in(_NOT_EDITS | _CREATED_VIEW_OPS))
    if start is not None:
        query = query.where(ChangeEntry.id > start.id)
    imported = start if start is not None and start.op in ("import", "replace") else None
    entries = [e for e in session.execute(query.order_by(ChangeEntry.id.desc())).scalars()
               if not (e.kind == "model" and e.op == "create")]
    created = set(session.execute(select(View.id).where(View.model_id == model_id, View.origin == "created")).scalars())
    # a created view's properties, and the definitions they use, are kept by a replace too
    kept_values = set(session.execute(select(PropertyValue.id).where(PropertyValue.view_id.in_(created))).scalars()) if created else set()
    kept_names = set(session.execute(select(PropertyDefinition.name).join(
        PropertyValue, PropertyValue.property_definition_id == PropertyDefinition.id).where(
        PropertyValue.view_id.in_(created))).scalars()) if created else set()
    entries = [e for e in entries if not (
        (e.kind == "view" and e.item_id in created) or (e.kind == "property" and e.item_id in kept_values)
        or (e.kind == "propertyDefinition" and e.name in kept_names))]
    return {
        "count": len(entries),
        "users": sorted({e.user_name for e in entries if e.user_name}),
        "clients": sorted({e.client for e in entries if e.client}),
        "since": imported.time.isoformat() + "Z" if imported is not None else None,
        "last": [{"time": e.time.isoformat() + "Z", "user": e.user_name, "client": e.client, "op": e.op,
                  "kind": e.kind, "name": e.name} for e in entries[:last]],
    }


def _clean_up(session: Session) -> None:
    """CHANGE_LOG_DAYS: entries older than that are deleted, at most once a day."""
    global _last_cleanup
    if settings.change_log_days <= 0:
        return
    now = _now()
    if _last_cleanup is not None and now - _last_cleanup < datetime.timedelta(days=1):
        return
    _last_cleanup = now
    cut = now - datetime.timedelta(days=settings.change_log_days)
    done = session.connection().execute(delete(ChangeEntry).where(ChangeEntry.time < cut))
    if done.rowcount:
        logger.info("Deleted %d entries of the record of changes older than %d days.", done.rowcount,
                    settings.change_log_days)


def entry_json(e: ChangeEntry) -> dict[str, Any]:
    return {
        "id": e.id, "time": e.time.isoformat() + "Z", "modelId": e.model_id, "modelName": e.model_name,
        "revision": e.revision, "user": e.user_name, "keyLabel": e.key_label, "client": e.client,
        "requestId": e.request_id, "op": e.op, "kind": e.kind, "itemId": e.item_id,
        "xmiIdentifier": e.xmi_identifier, "name": e.name, "before": e.before, "after": e.after,
    }
