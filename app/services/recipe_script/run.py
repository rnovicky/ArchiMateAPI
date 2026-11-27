"""
Recipe scripts (3.24.0): what running a script changes, and running it.

A script's recipes are created views with `views.script` (the script's name) and `views.script_key` (which of its
diagrams). Checking compares the recipes the script makes now with those: new, changed (name, documentation or
recipe), unchanged, and obsolete (made by an earlier run, no longer made). Running applies that through the changes
service, in one transaction; obsolete recipes are deleted only when asked.
"""

from __future__ import annotations

from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.archimate_model import ArchimateModel
from app.models.view import View
from app.schemas.changes import MAX_OPERATIONS, ChangesRequest
from app.services import changes
from app.services.recipe_script.compile import Compiled, Planned, compile_script


def _existing(db: Session, model_id: int, script: Optional[str]) -> list[View]:
    if not script:
        return []
    return db.query(View).filter(View.model_id == model_id, View.script == script).order_by(View.id).all()


def _compare(compiled: Compiled, existing: list[View]):
    by_key: dict[str, View] = {}
    extra: list[View] = []
    for v in existing:
        if v.script_key in by_key:
            extra.append(v)
        else:
            by_key[v.script_key] = v
    rows = []
    for p in compiled.recipes:
        v = by_key.pop(p.key, None)
        if v is None:
            rows.append((p, None, "new", []))
            continue
        changed = [f for f, new, old in (("name", p.name, v.name), ("documentation", p.documentation, v.documentation),
                                         ("recipe", p.recipe, v.recipe)) if (new or None) != (old or None)]
        rows.append((p, v, "changed" if changed else "unchanged", changed))
    obsolete = sorted(list(by_key.values()) + extra, key=lambda v: (v.name.casefold(), v.id))
    return rows, obsolete


def _others_named(db: Session, model_id: int, script: Optional[str], names: set[str]) -> set[str]:
    """The names of views not made by this script that the script's recipes would share."""
    if not names:
        return set()
    q = db.query(View.name).filter(View.model_id == model_id, View.name.in_(list(names)))
    if script:
        q = q.filter((View.script.is_(None)) | (View.script != script))
    return {n for (n,) in q}


def report(db: Session, model_id: int, compiled: Compiled, rows, obsolete, *, deleted: bool = False,
           created: Optional[dict[str, int]] = None) -> dict:
    created = created or {}
    recipes = []
    for p, v, state, fields in rows:
        out = {**p.as_dict(), "status": state, "viewId": v.id if v is not None else created.get(p.key)}
        if fields:
            out["changes"] = fields
        recipes.append(out)
    warnings = [w.as_dict() for w in compiled.warnings]
    clash = _others_named(db, model_id, compiled.script, {p.name for p, _, s, _ in rows if s == "new"})
    for p, _, state, _ in rows:
        if state == "new" and p.name in clash:
            warnings.append({"line": p.line, "message": f"A view called \"{p.name}\" exists already, not made by "
                                                        "this script; there will be two."})
    counts = {s: sum(1 for _, _, st, _ in rows if st == s) for s in ("new", "changed", "unchanged")}
    counts["obsolete"] = len(obsolete)
    return {
        "script": compiled.script,
        "ok": not compiled.errors,
        "errors": [e.as_dict() for e in compiled.errors],
        "warnings": warnings,
        "counts": counts,
        "recipes": recipes,
        "obsolete": [{"viewId": v.id, "name": v.name, "key": v.script_key, **({"deleted": True} if deleted else {})}
                     for v in obsolete],
    }


def check(db: Session, model_id: int, text: str) -> dict:
    compiled = compile_script(db, model_id, text)
    if compiled.errors:
        return report(db, model_id, compiled, [], [])
    rows, obsolete = _compare(compiled, _existing(db, model_id, compiled.script))
    return report(db, model_id, compiled, rows, obsolete)


def run(db: Session, model: ArchimateModel, text: str, delete_obsolete: bool = False) -> dict:
    compiled = compile_script(db, model.id, text)
    if compiled.errors:
        body = report(db, model.id, compiled, [], [])
        n = len(compiled.errors)
        exc = HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"The script has {n} error{'s' if n != 1 else ''}; nothing was changed.")
        exc.code = "SCRIPT_ERRORS"
        exc.details = body
        raise exc
    rows, obsolete = _compare(compiled, _existing(db, model.id, compiled.script))
    ops: list[dict] = []
    new: list[Planned] = []
    for p, v, state, fields in rows:
        if state == "new":
            ops.append({"op": "createView", "name": p.name, "documentation": p.documentation, "recipe": p.recipe})
            new.append(p)
        elif state == "changed":
            ops.append({"op": "updateView", "view": {"id": v.id},
                        **{f: getattr(p, f) for f in fields}})
    if delete_obsolete:
        ops += [{"op": "deleteView", "view": {"id": v.id}} for v in obsolete]
    if len(ops) > MAX_OPERATIONS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"Running the script needs {len(ops)} changes; at most {MAX_OPERATIONS} at once.")
    created: dict[str, int] = {}
    revision = model.revision
    if ops:
        def tag(session: Session, results: list[dict]) -> None:
            made = [r for r in results if r["op"] == "createView"]
            for p, r in zip(new, made):
                view = session.get(View, r["id"])
                view.script, view.script_key = compiled.script, p.key
                created[p.key] = r["id"]

        # the model's revision when the script was read: the views it compared with are as they were then (and an API
        # with REQUIRE_IF_MATCH takes it for every update and delete)
        request = ChangesRequest.model_validate({"operations": ops, "expectedRevision": revision})
        answer = changes.apply(db, model, request, before_commit=tag)
        revision = answer["revision"]
    out = report(db, model.id, compiled, rows, obsolete, deleted=delete_obsolete and bool(obsolete), created=created)
    out["revision"] = revision
    out["changed"] = bool(ops)
    return out
