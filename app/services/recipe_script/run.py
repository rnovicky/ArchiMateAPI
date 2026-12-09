"""
Recipe scripts (3.24.0): what running a script changes, and running it.

A script's recipes are created views with `views.script` (the script's name) and `views.script_key` (which of its
diagrams). Checking compares the recipes the script makes now with those: new, changed (name, documentation or
recipe), unchanged, and obsolete (made by an earlier run, no longer made). Running applies that through the changes
service, in one transaction; obsolete recipes are deleted only when asked.

3.25.0: every run keeps the script's text (recipe_scripts), so that it can be opened and run again from anywhere; and
a single recipe is edited as the script of one diagram (decompile.py writes it, check_view() and save_view() read it).

3.26.0: a script is also kept without running it (keep()), and then may be a *live template*: it makes no views, and
its diagrams are worked out from the model as it is whenever they are asked for (expand()).

3.28.0: all the recipes a script made are deleted at once (delete_recipes()), e.g. after a run of a wrong script.
"""

from __future__ import annotations

import datetime
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import context
from app.models.archimate_model import ArchimateModel
from app.models.recipe_script import RecipeScript
from app.models.view import View
from app.schemas.changes import MAX_OPERATIONS, ChangesRequest
from app.services import changes
from app.services.recipe_script.compile import Compiled, ModelData, Planned, compile_script
from app.services.recipe_script.decompile import same_recipe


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


def _refuse_errors(body: dict, n: int) -> None:
    exc = HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                        f"The script has {n} error{'s' if n != 1 else ''}; nothing was changed.")
    exc.code = "SCRIPT_ERRORS"
    exc.details = body
    raise exc


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


def _keep_text(session: Session, model_id: int, name: str, text: str, live: bool = False) -> RecipeScript:
    """3.25.0: the script's text, kept per model and script name. A run keeps it as a script that makes recipes
    (live false); 3.26.0: keep() also as a live template."""
    row = session.query(RecipeScript).filter(RecipeScript.model_id == model_id, RecipeScript.name == name).first()
    who, now = context.current().user, _now()
    if row is None:
        row = RecipeScript(model_id=model_id, name=name, text=text, created_by=who, created_at=now)
        session.add(row)
    row.text, row.live, row.updated_by, row.updated_at = text, live, who, now
    session.flush()
    return row


def run(db: Session, model: ArchimateModel, text: str, delete_obsolete: bool = False) -> dict:
    compiled = compile_script(db, model.id, text)
    if compiled.errors:
        _refuse_errors(report(db, model.id, compiled, [], []), len(compiled.errors))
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
    stored: dict[str, int] = {}
    revision = model.revision
    if ops:
        def tag(session: Session, results: list[dict]) -> None:
            made = [r for r in results if r["op"] == "createView"]
            for p, r in zip(new, made):
                view = session.get(View, r["id"])
                view.script, view.script_key = compiled.script, p.key
                created[p.key] = r["id"]
            stored["id"] = _keep_text(session, model.id, compiled.script, text).id

        # the model's revision, which an API with REQUIRE_IF_MATCH asks for with every update and delete
        request = ChangesRequest.model_validate({"operations": ops, "expectedRevision": revision})
        answer = changes.apply(db, model, request, before_commit=tag)
        revision = answer["revision"]
    else:  # nothing to change in the model; the text is kept all the same
        try:
            stored["id"] = _keep_text(db, model.id, compiled.script, text).id
            db.commit()
        except Exception:
            db.rollback()
            raise
    out = report(db, model.id, compiled, rows, obsolete, deleted=delete_obsolete and bool(obsolete), created=created)
    out["revision"] = revision
    out["changed"] = bool(ops)
    out["storedScriptId"] = stored.get("id")
    return out


# ================================================================ stored scripts (3.25.0)

def _iso(t: Optional[datetime.datetime]) -> Optional[str]:
    return t.isoformat(timespec="seconds") + "Z" if t else None


def _stored_dict(row: Optional[RecipeScript], name: str, recipes: int, *, text: bool = False) -> dict:
    out = {"id": row.id if row else None, "name": name, "recipes": recipes, "stored": row is not None,
           "live": bool(row is not None and row.live)}
    if row is not None:
        out.update({"createdBy": row.created_by, "createdAt": _iso(row.created_at), "updatedBy": row.updated_by,
                    "updatedAt": _iso(row.updated_at)})
        if text:
            out["text"] = row.text
    return out


def _recipe_counts(db: Session, model_id: int) -> dict[str, int]:
    rows = db.query(View.script, func.count(View.id)).filter(View.model_id == model_id, View.script.isnot(None)) \
        .group_by(View.script).all()
    return {name: n for name, n in rows}


def list_stored(db: Session, model_id: int) -> list[dict]:
    """The scripts of a model: those whose text is kept, and those that made recipes before texts were kept."""
    counts = _recipe_counts(db, model_id)
    rows = {r.name: r for r in db.query(RecipeScript).filter(RecipeScript.model_id == model_id)}
    names = sorted(set(rows) | set(counts), key=lambda n: (n.casefold(), n))
    out = [_stored_dict(rows.get(n), n, counts.get(n, 0)) for n in names]
    for item in out:
        row = rows.get(item["name"])
        if row is not None and row.live:  # 3.30.0: how many diagrams a live template makes now
            compiled = compile_script(db, model_id, row.text)
            item["ok"] = not compiled.errors
            item["diagrams"] = len(compiled.recipes) if not compiled.errors else 0
    return out


def _stored_row(db: Session, model_id: int, script_id: int) -> RecipeScript:
    row = db.query(RecipeScript).filter(RecipeScript.model_id == model_id, RecipeScript.id == script_id).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Model {model_id} has no stored recipe script {script_id}.")
    return row


def get_stored(db: Session, model_id: int, script_id: int) -> dict:
    row = _stored_row(db, model_id, script_id)
    return _stored_dict(row, row.name, _recipe_counts(db, model_id).get(row.name, 0), text=True)


def keep(db: Session, model: ArchimateModel, text: str, live: bool = True) -> dict:
    """
    3.26.0: keep a script without running it: as a live template (`live`), whose diagrams are worked out whenever they
    are asked for and which makes no views; or as a draft to run later. A script with errors is refused (422,
    SCRIPT_ERRORS), as a run is. A live template may not share its name with a script that made recipes (409).
    """
    compiled = compile_script(db, model.id, text)
    if compiled.errors:
        exc = HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            f"The script has {len(compiled.errors)} error{'s' if len(compiled.errors) != 1 else ''}; "
                            "it was not kept.")
        exc.code = "SCRIPT_ERRORS"
        exc.details = report(db, model.id, compiled, [], [])
        raise exc
    made = _recipe_counts(db, model.id).get(compiled.script, 0)
    if live and made:
        exc = HTTPException(status.HTTP_409_CONFLICT,
                            f"The script \"{compiled.script}\" made {made} recipe(s); a live template of the same name "
                            "would show its diagrams twice. Rename the script, or delete its recipes first.")
        exc.code = "SCRIPT_HAS_RECIPES"
        raise exc
    try:
        row = _keep_text(db, model.id, compiled.script, text, live=live)
        db.commit()
    except Exception:
        db.rollback()
        raise
    out = _stored_dict(row, row.name, made)
    out["diagrams"] = len(compiled.recipes)
    out["warnings"] = [w.as_dict() for w in compiled.warnings]
    return out


def expand(db: Session, model_id: int, script_id: int) -> dict:
    """3.26.0: the diagrams a kept script makes from the model as it is now (a live template's entries)."""
    row = _stored_row(db, model_id, script_id)
    compiled = compile_script(db, model_id, row.text)
    return {"id": row.id, "name": row.name, "live": row.live, "ok": not compiled.errors,
            "errors": [e.as_dict() for e in compiled.errors], "warnings": [w.as_dict() for w in compiled.warnings],
            "recipes": [p.as_dict() for p in compiled.recipes] if not compiled.errors else []}


def delete_stored(db: Session, model_id: int, script_id: int) -> None:
    """The kept text only; the recipes the script made stay, and its next run keeps the text again."""
    row = _stored_row(db, model_id, script_id)
    try:
        db.delete(row)
        db.commit()
    except Exception:
        db.rollback()
        raise


def delete_recipes(db: Session, model: ArchimateModel, name: str, *, forget: bool = False,
                   expected_revision: Optional[int] = None) -> dict:
    """
    3.28.0: delete every recipe the script `name` made (the views whose `script` is that name; a recipe detached from
    it is not one), through the changes service: in batches of MAX_OPERATIONS, each in one transaction. `forget` also
    deletes the script's kept text. A script with neither recipes nor a kept text answers 404.
    """
    views = _existing(db, model.id, name)
    row = db.query(RecipeScript).filter(RecipeScript.model_id == model.id, RecipeScript.name == name).first()
    if not views and row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Model {model.id} has no recipe script \"{name}\".")
    if expected_revision is not None and expected_revision != model.revision:
        exc = HTTPException(status.HTTP_409_CONFLICT,
                            f"The model changed since (revision {model.revision}, not {expected_revision}); "
                            "nothing was deleted.")
        exc.code = "REVISION_MISMATCH"
        raise exc
    deleted = [{"id": v.id, "name": v.name} for v in views]
    revision = model.revision
    for start in range(0, len(views), MAX_OPERATIONS):
        batch = views[start:start + MAX_OPERATIONS]
        request = ChangesRequest.model_validate({
            "operations": [{"op": "deleteView", "view": {"id": v.id}} for v in batch], "expectedRevision": revision})
        revision = changes.apply(db, model, request)["revision"]
        db.refresh(model)
    forgotten = False
    if forget and row is not None:
        try:
            db.delete(row)
            db.commit()
            forgotten = True
        except Exception:
            db.rollback()
            raise
    return {"script": name, "deleted": deleted, "revision": revision, "forgotten": forgotten}


# ================================================================ one recipe as a script (3.25.0)

def recipe_view(db: Session, model_id: int, view_id: int) -> View:
    view = db.query(View).filter(View.model_id == model_id, View.id == view_id).first()
    if view is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Model {model_id} has no view {view_id}.")
    if view.recipe is None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"View '{view.name}' ({view.id}) is not a recipe; only a recipe "
                                                      "is edited as a script.")
    return view


def _one(db: Session, view: View, text: str, keep_documentation: bool) -> tuple[Compiled, dict, dict]:
    """The script of one recipe compiled, the answer of a check, and the fields of the view it changes."""
    compiled = compile_script(db, view.model_id, text, single=True)
    body = {"ok": not compiled.errors, "errors": [e.as_dict() for e in compiled.errors],
            "warnings": [w.as_dict() for w in compiled.warnings], "viewId": view.id}
    if compiled.errors or not compiled.recipes:
        return compiled, body, {}
    p = compiled.recipes[0]
    documentation = p.documentation if p.documentation is not None else (
        view.documentation if keep_documentation else None)
    fields = {}
    if p.name != view.name:
        fields["name"] = p.name
    if (documentation or None) != (view.documentation or None):
        fields["documentation"] = documentation
    if not same_recipe(p.recipe, view.recipe, ModelData(db, view.model_id)):
        fields["recipe"] = p.recipe
    body["recipe"] = {"name": p.name, "documentation": documentation, "recipe": p.recipe, "line": p.line}
    body["changes"] = list(fields)
    return compiled, body, fields


def check_view(db: Session, view: View, text: str, keep_documentation: bool = False) -> dict:
    return _one(db, view, text, keep_documentation)[1]


def save_view(db: Session, model: ArchimateModel, view: View, text: str, *, keep_documentation: bool = False,
              detach: bool = False, expected_version: Optional[str] = None) -> dict:
    if view.script and not detach:
        exc = HTTPException(status.HTTP_409_CONFLICT,
                            f"View '{view.name}' ({view.id}) was made by the recipe script \"{view.script}\", whose "
                            "next run sets it back: change the script, or detach the recipe from it (detach).")
        exc.code = "MADE_BY_SCRIPT"
        raise exc
    compiled, body, fields = _one(db, view, text, keep_documentation)
    if compiled.errors:
        _refuse_errors(body, len(compiled.errors))
    detaching = bool(view.script) and detach
    revision = model.revision
    if fields or detaching:
        op = {"op": "updateView", "view": {"id": view.id}, **fields}
        if expected_version:
            op["expectedVersion"] = expected_version
        view_id = view.id

        def untag(session: Session, results: list[dict]) -> None:
            if detaching:
                v = session.get(View, view_id)
                v.script, v.script_key = None, None

        # an expected version of the view, or else the model's revision (an API with REQUIRE_IF_MATCH asks for one)
        request = ChangesRequest.model_validate(
            {"operations": [op], **({} if expected_version else {"expectedRevision": revision})})
        revision = changes.apply(db, model, request, before_commit=untag)["revision"]
    body["revision"] = revision
    body["changed"] = bool(fields or detaching)
    body["detached"] = detaching
    return body
