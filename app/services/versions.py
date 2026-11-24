"""
MU-7 (3.12.0): safe concurrent writes. Every item (element, relationship,
view, node, connection, folder, property value, property definition,
metadata block) has a `version`: a hash of what the API answers for it, its
own fields and, for elements, relationships and views, their property values.
It is the item's ETag. No column holds it; it is computed when the item is
answered and again when a write is checked, so nothing has to raise it.

A client that sends `If-Match: <version>` with a PUT or DELETE of an item
has the write refused (412 PRECONDITION_FAILED) when the item changed since
it read it; the answer holds the item as it is now (`current`) and the last
change of it from the record of changes (`lastChange`). Without If-Match the
write goes ahead, as before, unless REQUIRE_IF_MATCH=true (428). The model
itself is checked by its revision: `If-Match: "<revision>"`.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Callable

from fastapi import HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import context
from app.config import settings

# Not part of an item's version: the version itself, and the children a tree endpoint nests in it.
_LEFT_OUT = {"version", "children"}


def digest(data: dict[str, Any]) -> str:
    """The version of an item's JSON (camelCase or not, as long as it is always the same)."""
    text = json.dumps({k: v for k, v in data.items() if k not in _LEFT_OUT}, sort_keys=True,
                      separators=(",", ":"), default=str, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def etag(version: str | int) -> str:
    return f'"{version}"'


def model_version(model) -> str:
    """The model's version for If-Match: its revision."""
    return str(model.revision)


def _tokens(header: str) -> set[str]:
    return {t.strip().removeprefix("W/").strip('"') for t in header.split(",") if t.strip()}


class PreconditionFailed(HTTPException):
    """412: the item changed since the client read it. `current` and `lastChange` go into the answer."""

    code = "PRECONDITION_FAILED"

    def __init__(self, detail: str, current: dict | None = None, last_change: dict | None = None):
        super().__init__(status.HTTP_412_PRECONDITION_FAILED, detail)
        self.current = current
        self.last_change = last_change


class PreconditionRequired(HTTPException):
    """428: REQUIRE_IF_MATCH=true and the write says no version."""

    code = "PRECONDITION_REQUIRED"

    def __init__(self, detail: str):
        super().__init__(428, detail)


def last_change(db: Session, model_id: int, kind: str, item_id: int | None) -> dict | None:
    """
    The newest entry of the record of changes for the item, or None. For an element, relationship or view
    also its property values, which are part of its version.
    """
    from app.models.change_entry import ChangeEntry
    from app.routers.v2.history import _this_model
    from app.services.change_log import entry_json

    if item_id is None:
        return None
    base = db.query(ChangeEntry).filter(ChangeEntry.model_id == model_id, *_this_model(db, model_id))
    if kind == "model":
        found = base.order_by(ChangeEntry.id.desc()).first()
        return entry_json(found) if found else None
    found = base.filter(ChangeEntry.kind == kind, ChangeEntry.item_id == item_id).order_by(ChangeEntry.id.desc()).first()
    if kind in ("element", "relationship", "view"):
        owner = f"{kind}Id"
        newer = base.filter(ChangeEntry.kind == "property")
        if found is not None:
            newer = newer.filter(ChangeEntry.id > found.id)
        for e in newer.order_by(ChangeEntry.id.desc()).limit(200):
            if any((side or {}).get(owner) == item_id for side in (e.after, e.before)):
                found = e
                break
    return entry_json(found) if found else None


def check(db: Session, model_id: int, kind: str, item: BaseModel | Callable[[], BaseModel] | None = None, *,
          item_id: int | None = None, version: str | None = None, current: dict | None = None,
          expected: str | None = None, what: str | None = None, row: Any = None) -> None:
    """
    Refuse a write of an item that changed since the client read it. The item is given as its Read schema
    (`item`, with `id` and `version`; or a function that builds it, called only when there is something
    to check), or as `item_id`, `version` and `current`. `expected` is the version the client saw: from the
    request's If-Match header unless given (the changes endpoint). `row`, the item's ORM object, is locked
    until the commit on a database other than SQLite (where a writing request holds the write lock from
    its start, app/database.py), so that no other writer comes between the check and the write.
    """
    header = expected if expected is not None else context.current().if_match
    if header is None:
        if settings.require_if_match:
            label = what or f"The {kind} {item_id if item_id is not None else getattr(item, 'id', '')}".rstrip()
            raise PreconditionRequired(
                f"{label}: say which version you read (If-Match, or expectedVersion in the changes endpoint); "
                "this API requires it (REQUIRE_IF_MATCH).")
        return
    if row is not None and db.get_bind().dialect.name != "sqlite":
        db.refresh(row, with_for_update=True)
    if item is not None:
        if callable(item):
            item = item()
        item_id, version = item.id, item.version
        current = item.model_dump(by_alias=True, mode="json")
    tokens = _tokens(header)
    if "*" in tokens or version in tokens:
        return
    raise PreconditionFailed(
        f"{what or f'The {kind} {item_id}'} changed since it was read: it is at version {version}, not "
        f"{', '.join(sorted(tokens))}. See `current` and `lastChange`; read it again and decide.",
        current=current, last_change=last_change(db, model_id, kind, item_id))


def check_model(db: Session, model, expected: str | None = None) -> None:
    """The model itself (PUT and DELETE of /models/{id}): by its revision."""
    from app.schemas import ModelRead

    if (expected if expected is not None else context.current().if_match) is not None             and db.get_bind().dialect.name != "sqlite":
        db.refresh(model, with_for_update=True)
    check(db, model.id, "model", item_id=model.id, version=model_version(model),
          current=ModelRead.model_validate(model).model_dump(by_alias=True, mode="json"), expected=expected,
          what=f"The model {model.id}")
