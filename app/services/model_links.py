"""
Linked models (BL-42): a model kept up to date from a file that the API reads
itself: an .archimate file, converted by Archi (app/services/archi_cli.py), or
an exchange file (.xml, since 3.1.0, BL-47), imported as it is, without Archi.
An .xml file that holds Archi's own format is converted by Archi too.

* Only files below the folders in LINKED_FILES_DIRS may be linked.
* A linked model is read-only (app/auth.py refuses changes with 409); an
  update replaces its content with the file's in one transaction, as a
  replacing import does (BL-33), and keeps the link.
* An update first compares the file's SHA-256 with the one of the last
  update and stops there when the file has not changed, unless forced.
* Links with an interval are updated by a background thread (LinkScheduler)
  when due: `interval_minutes` after their last check.
* A file is linked to one model at most. Models may share an XMI identifier
  (BL-45), so the model to update is found by its id, never by the
  identifier alone.

Times are stored as naive UTC.
"""

from __future__ import annotations

import datetime
import hashlib
import logging
import threading
from pathlib import Path

from fastapi import HTTPException, status
from lxml import etree
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models.archimate_model import ArchimateModel
from app.models.model_link import ModelLink
from app.services.archi_cli import (
    ArchiError, archi_executable, archimate_file_to_exchange, is_archimate, require_archi,
)
from app.services.model_identity import IdentifierConflict, describe, models_with_identifier
from app.services.xmi_import import import_from_bytes

logger = logging.getLogger(__name__)


def utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC).replace(tzinfo=None, microsecond=0)


def checked_path(raw: str) -> Path:
    """The file a link may point to, or 4xx/503: an absolute path to an .archimate or .xml file below an allowed folder."""
    if not settings.linked_dirs:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Linking files is off on this server (LINKED_FILES_DIRS is empty).",
        )
    path = Path(raw)
    if not path.is_absolute():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"The path must be absolute: '{raw}'.")
    path = path.resolve()
    if path.suffix.lower() not in LINKABLE:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Only .archimate and .xml files can be linked: '{raw}'.")
    if not any(path.is_relative_to(Path(folder).resolve()) for folder in settings.linked_dirs):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            f"'{raw}' is not in a folder whose files may be linked (LINKED_FILES_DIRS).",
        )
    if not path.is_file():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"No such file: '{raw}'.")
    return path


# Archi's own files, and exchange files (BL-47).
LINKABLE = (".archimate", ".xml")
LIST_MAX = 1000


def _allowed_roots() -> list[Path]:
    if not settings.linked_dirs:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Linking files is off on this server (LINKED_FILES_DIRS is empty).",
        )
    return [Path(folder).resolve() for folder in settings.linked_dirs]


def list_link_files(db: Session, raw: str | None) -> dict:
    """
    3.20.0: what the picker of files to link shows. Without `raw`: the allowed folders. With it: that folder's
    sub-folders and its .archimate and .xml files, each file with the model linked to it. Only below the
    allowed folders (403 elsewhere, 404 for no such folder); hidden entries (a leading dot) are left out.
    """
    roots = _allowed_roots()
    if raw is None:
        return {"folders": [{"name": str(root), "path": str(root)} for root in roots if root.is_dir()]}
    folder = Path(raw)
    if not folder.is_absolute():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"The folder must be an absolute path: '{raw}'.")
    folder = folder.resolve()
    if not any(folder.is_relative_to(root) for root in roots):
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"'{raw}' is not in a folder whose files may be linked (LINKED_FILES_DIRS).")
    if not folder.is_dir():
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No such folder: '{raw}'.")
    linked = {str(Path(path).resolve()): model_id for model_id, path in db.query(ModelLink.model_id, ModelLink.path)}
    folders, files = [], []
    try:
        entries = sorted(folder.iterdir(), key=lambda p: p.name.casefold())
    except OSError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"The folder cannot be read: '{raw}' ({e.strerror}).") from e
    for entry in entries:
        if entry.name.startswith("."):
            continue
        try:
            if entry.is_dir():
                folders.append({"name": entry.name, "path": str(entry)})
            elif entry.is_file() and entry.suffix.lower() in LINKABLE:
                info = entry.stat()
                files.append({
                    "name": entry.name, "path": str(entry), "size": info.st_size,
                    "modified": datetime.datetime.fromtimestamp(info.st_mtime, datetime.UTC).replace(tzinfo=None, microsecond=0),
                    "linked_to": linked.get(str(entry.resolve())),
                })
        except OSError:
            continue  # an entry that vanished or cannot be read is not offered
    parent = folder.parent if folder.parent != folder and any(folder.parent.is_relative_to(r) for r in roots) else None
    truncated = len(folders) + len(files) > LIST_MAX
    keep = max(0, LIST_MAX - len(folders))
    return {"folder": str(folder), "parent": str(parent) if parent else None,
            "folders": folders[:LIST_MAX], "files": files[:keep], "truncated": truncated}


def _convert(path: Path, data: bytes) -> tuple[bytes, str]:
    """
    The file's exchange XML and the model identifier in it. An .archimate file,
    or an .xml file in Archi's format, is converted by Archi (422 when it cannot
    read it, 503 without Archi); an exchange file is taken as it is (422 when it
    is not XML). The import checks the rest.
    """
    if path.suffix.lower() == ".archimate" or is_archimate(data):
        require_archi()
        try:
            xml = archimate_file_to_exchange(path)
        except ArchiError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Archi could not convert the file: {exc}") from exc
    else:
        xml = data
    try:
        root = etree.fromstring(xml)
    except etree.XMLSyntaxError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"The file is not XML: {exc}") from exc
    return xml, root.get("identifier") or ""


def _import(db: Session, xml: bytes, **params) -> tuple[ArchimateModel, list[str], dict]:
    warnings: list[str] = []
    changes: dict = {}
    model = import_from_bytes(
        xml, db, xsd_dir=settings.xsd_dir, warnings=warnings, changes=changes, allow_linked=True, **params
    )
    return model, warnings, changes


def _record(link: ModelLink, outcome: str, message: str | None, now: datetime.datetime) -> None:
    link.last_checked_at = now
    link.last_status = outcome
    link.last_message = message
    if outcome == "updated":
        link.last_updated_at = now


def _summary(warnings: list[str]) -> str | None:
    return f"{len(warnings)} warning(s) at the import: {warnings[0]}" if warnings else None


def _linked_to(db: Session, path: Path) -> ModelLink | None:
    """The link to this file, if a model has one."""
    return next((link for link in db.query(ModelLink) if Path(link.path).resolve() == path), None)


def link_file(
    db: Session, raw_path: str, interval_minutes: int | None, model_id: int | None = None, *, as_new: bool = False,
    overwrite_changes: bool = False,
) -> dict:
    """
    Import the file and link the model to it. With *model_id*, the file must hold
    that model (same XMI identifier). Without, the model already linked to the
    file, else the one model with the file's identifier, is replaced and linked,
    or a new one imported; with *as_new*, always a new one (409 when a model is
    linked to the file already). Several models with
    the identifier and none linked to the file: 409 with them as candidates.
    A file is linked to one model at most. Commits.
    """
    path = checked_path(raw_path)
    data = path.read_bytes()
    xml, identifier = _convert(path, data)
    name = etree.fromstring(xml).findtext("{http://www.opengroup.org/xsd/archimate/3.0/}name")
    linked = _linked_to(db, path)
    if model_id is not None:
        target = db.get(ArchimateModel, model_id)
        if target is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Model not found.")
        if target.xmi_identifier != identifier:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"The file holds the model '{identifier}', not '{target.xmi_identifier}' (model {model_id}).",
            )
    elif as_new:
        target = None
    elif linked is not None:
        target = db.get(ArchimateModel, linked.model_id)
    else:
        candidates = models_with_identifier(db, identifier)
        if len(candidates) > 1:
            raise IdentifierConflict(
                f"{len(candidates)} models have xmiIdentifier '{identifier}': {describe(candidates)}. "
                "Link one of them (PUT /models/{id}/link) or import the file as a separate model (asNew=true).",
                candidates, name,
            )
        target = candidates[0] if candidates else None
    if linked is not None and (target is None or linked.model_id != target.id):
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"'{linked.path}' is already linked to model {linked.model_id}.",
        )
    if target is not None:
        other = db.get(ModelLink, target.id)
        if other is not None and Path(other.path).resolve() != path and model_id is None:
            raise IdentifierConflict(
                f"Model {target.id} ('{identifier}') is already linked to '{other.path}'. "
                "Import the file as a separate model (asNew=true).",
                [target], name,
            )
    existing = target
    if target is None:
        model, warnings, changes = _import(db, xml, as_new=True)
    else:
        # BL-57: a model not linked yet and changed through the API is linked (and replaced) only when asked
        model, warnings, changes = _import(db, xml, replace=True, model_id=target.id, overwrite_changes=overwrite_changes)
    link = db.get(ModelLink, model.id)
    if link is None:
        link = ModelLink(model_id=model.id, path=str(path))
        db.add(link)
    link.path = str(path)
    link.interval_minutes = interval_minutes
    link.file_sha256 = hashlib.sha256(data).hexdigest()
    _record(link, "updated", _summary(warnings), utcnow())
    db.commit()
    db.refresh(model)
    return {
        "status": "updated" if existing is not None else "imported",
        "model": model, "link": link, "warnings": warnings, "changes": changes or None,
    }


def update_linked_model(
    db: Session, model_id: int, *, force: bool = False, now: datetime.datetime | None = None,
) -> dict:
    """
    Update a linked model from its file: "unchanged" when the file is the one of
    the last update (unless *force*), else "updated". A failure is recorded in
    the link (last_status "failed") and raised. Commits.
    """
    link = db.get(ModelLink, model_id)
    if link is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Model {model_id} is not linked to a file.")
    now = now or utcnow()
    try:
        path = checked_path(link.path)
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if not force and digest == link.file_sha256:
            _record(link, "unchanged", None, now)
            db.commit()
            return {"status": "unchanged", "model": db.get(ArchimateModel, model_id), "link": link,
                    "warnings": [], "changes": None}
        model = db.get(ArchimateModel, model_id)
        xml, identifier = _convert(path, data)
        if identifier != model.xmi_identifier:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"The file now holds the model '{identifier}', not '{model.xmi_identifier}'.",
            )
        model, warnings, changes = _import(db, xml, replace=True, model_id=model_id)
        link = db.get(ModelLink, model_id)
        link.file_sha256 = digest
        _record(link, "updated", _summary(warnings), now)
        db.commit()
        db.refresh(model)
        return {"status": "updated", "model": model, "link": link, "warnings": warnings, "changes": changes or None}
    except (HTTPException, OSError) as exc:
        db.rollback()
        failed = db.get(ModelLink, model_id)
        if failed is not None:
            _record(failed, "failed", str(getattr(exc, "detail", exc))[:2000], now)
            db.commit()
        if isinstance(exc, OSError):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"The file cannot be read: {exc}") from exc
        raise


def due_links(db: Session, now: datetime.datetime) -> list[tuple[int, datetime.datetime | None]]:
    """(model id, last check) of the links with an interval whose next check has come."""
    return [
        (link.model_id, link.last_checked_at)
        for link in db.query(ModelLink).filter(ModelLink.interval_minutes.isnot(None)).order_by(ModelLink.model_id)
        if link.last_checked_at is None
        or link.last_checked_at + datetime.timedelta(minutes=link.interval_minutes) <= now
    ]


def run_due_links(now: datetime.datetime | None = None) -> list[int]:
    """Update every link that is due; returns their model ids. Failures are recorded in the links and logged."""
    now = now or utcnow()
    with SessionLocal() as db:
        due = due_links(db, now)
    done = []
    for model_id, seen in due:
        with SessionLocal() as db:
            # Claim it: another process that saw the same check time loses.
            claimed = db.execute(
                update(ModelLink)
                .where(ModelLink.model_id == model_id)
                .where(ModelLink.last_checked_at.is_(None) if seen is None else ModelLink.last_checked_at == seen)
                .values(last_checked_at=now)
            ).rowcount
            db.commit()
            if not claimed:
                continue
            try:
                result = update_linked_model(db, model_id, now=now)
                logger.info("Linked model %s: %s", model_id, result["status"])
            except HTTPException as exc:
                logger.warning("Linked model %s: update failed: %s", model_id, exc.detail)
            except Exception:  # noqa: BLE001 - the thread must go on with the next link
                logger.exception("Linked model %s: update failed", model_id)
            done.append(model_id)
    return done


class LinkScheduler:
    """Runs run_due_links every LINK_CHECK_SECONDS in a daemon thread."""

    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @staticmethod
    def wanted() -> bool:
        return settings.link_scheduler and bool(settings.linked_dirs) and archi_executable() is not None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="linked-models", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)

    def _loop(self) -> None:
        while not self._stop.wait(settings.link_check_seconds):
            try:
                run_due_links()
            except Exception:  # noqa: BLE001
                logger.exception("Linked models: the check failed")


__all__ = ["LinkScheduler", "checked_path", "link_file", "run_due_links", "update_linked_model"]
