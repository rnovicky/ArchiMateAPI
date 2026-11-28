"""
API-key authentication with roles.

Keys arrive in the `X-API-Key` header. They are looked up in three places:

* `API_KEY` from the settings: the admin key named "default", for setting up;
* the JSON file named by `API_KEYS_FILE`, read once at start-up:

      [ { "name": "archimate-browser", "role": "reader", "sha256": "<64 hex>" } ]

* since 3.11.0 (MU-1) the tables `users` and `api_keys`: a user with a role
  and keys with a label, an optional expiry date and a revocation time,
  managed with /admin and `python -m app.keys`. Read at every request, so a
  revoked key is refused at once.

Only SHA-256 digests are stored, never the keys themselves.
"""

from __future__ import annotations

import datetime
import hashlib
import hmac
import json
import logging
import re
from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path

from starlette.concurrency import run_in_threadpool
from fastapi import Depends, HTTPException, Request, Security, status
from fastapi.security import APIKeyHeader

from app import context
from app.config import settings

logger = logging.getLogger(__name__)

_DEFAULT_API_KEY = "change-me-before-use"
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_VERSION_PREFIX_RE = re.compile(r"^/api/v\d+")

_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


class Role(IntEnum):
    reader = 1
    editor = 2
    admin = 3


@dataclass(frozen=True)
class Principal:
    name: str
    role: Role
    # 3.11.0: where the key is ("default", "file" or "database"), and for a key of the database its label,
    # id, expiry and the user's display name.
    source: str = "file"
    key_label: str | None = None
    key_id: int | None = None
    expires_at: datetime.datetime | None = None
    display_name: str | None = None

    @property
    def permissions(self) -> list[str]:
        perms = ["read"]
        if self.role >= Role.editor:
            perms.append("write")
        if self.role >= Role.admin:
            perms += ["import", "deleteModel"]
        return perms


# Operations on a model as a whole. Everything else is decided by the HTTP
# method: reading needs `reader`, changing needs `editor`. A read-only
# operation that uses POST must be listed here with `Role.reader`.
_ROLE_OVERRIDES: dict[tuple[str, str], Role] = {
    ("POST", "/models"): Role.admin,
    ("POST", "/models/import"): Role.admin,
    ("PUT", "/models/{model_id}"): Role.admin,
    ("DELETE", "/models/{model_id}"): Role.admin,
    # Read-only operations that use POST, because their input can be a long list of ids.
    ("POST", "/models/{model_id}/graph/neighbourhood"): Role.reader,
    ("POST", "/models/{model_id}/graph/subgraph"): Role.reader,
    ("POST", "/models/{model_id}/graph/impact"): Role.reader,
    ("POST", "/models/{model_id}/graph/expansion-counts"): Role.reader,
    ("POST", "/models/{model_id}/resolve"): Role.reader,
    ("POST", "/models/{model_id}/graph/matrix"): Role.reader,       # HLP-11 (3.6.0)
    ("POST", "/models/{model_id}/graph/hierarchy"): Role.reader,    # HLP-12 (3.6.0)
    ("POST", "/models/{model_id}/recipe-scripts/check"): Role.reader,  # 3.24.0: a dry run
    ("POST", "/models/{model_id}/views/{view_id}/recipe-script/check"): Role.reader,  # 3.25.0: a dry run
    # Linked models (BL-42): which files the server reads is the admin's to decide.
    ("POST", "/models/linked"): Role.admin,
    ("PUT", "/models/{model_id}/link"): Role.admin,
    ("DELETE", "/models/{model_id}/link"): Role.admin,
    ("GET", "/models/link-files"): Role.admin,  # 3.20.0: the picker shows the server's files
    # The record of changes (3.11.0): what others changed is for those who change things.
    ("GET", "/models/{model_id}/history"): Role.editor,
}

# Changes that a model linked to an .archimate file still allows; every other
# change to it is refused with 409, because the next update from the file
# would undo it (BL-42).
_ALLOWED_ON_LINKED: set[tuple[str, str]] = {
    ("DELETE", "/models/{model_id}"),
    ("PUT", "/models/{model_id}/link"),
    ("DELETE", "/models/{model_id}/link"),
    ("POST", "/models/{model_id}/link/update"),
    ("GET", "/models/{model_id}/history"),  # reads only
    ("DELETE", "/models/{model_id}/recipe-scripts/{script_id}"),  # 3.25.0: the text of a script, as its run may
    ("POST", "/models/{model_id}/recipe-scripts"),  # 3.26.0: a script kept without running it, a live template
}


def digest_of(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def load_keys(api_key: str, keys_file: str) -> list[tuple[str, Principal]]:
    """Return (sha256 hex digest, principal) for every configured key."""
    keys: list[tuple[str, Principal]] = []
    if api_key:
        keys.append((digest_of(api_key), Principal("default", Role.admin, source="default")))

    if keys_file:
        path = Path(keys_file)
        try:
            entries = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"API_KEYS_FILE '{path}' cannot be read: {exc}") from exc
        if not isinstance(entries, list):
            raise RuntimeError(f"API_KEYS_FILE '{path}' must contain a JSON array.")

        names = {"default"} if api_key else set()
        for index, entry in enumerate(entries):
            where = f"API_KEYS_FILE '{path}', entry {index}"
            if not isinstance(entry, dict):
                raise RuntimeError(f"{where}: must be an object.")
            name, role, sha256 = entry.get("name"), entry.get("role"), entry.get("sha256")
            if not isinstance(name, str) or not name:
                raise RuntimeError(f"{where}: 'name' must be a non-empty string.")
            if name in names:
                raise RuntimeError(f"{where}: the name '{name}' is used twice.")
            if role not in Role.__members__:
                raise RuntimeError(
                    f"{where}: 'role' must be one of {', '.join(Role.__members__)}."
                )
            if not isinstance(sha256, str) or not _SHA256_RE.match(sha256.lower()):
                raise RuntimeError(f"{where}: 'sha256' must be 64 hexadecimal digits.")
            names.add(name)
            keys.append((sha256.lower(), Principal(name, Role[role])))
    return keys


_KEYS = load_keys(settings.api_key, settings.api_keys_file)
# Names a user of the database may not take: those of the key file and API_KEY.
STATIC_NAMES = {principal.name for _, principal in _KEYS}
# "Last used" of a key is written at most this often.
_LAST_USED_EVERY = datetime.timedelta(minutes=5)

if settings.api_key == _DEFAULT_API_KEY:
    logger.warning("API_KEY still has its default value; set a real key before exposing the service.")


def _find_principal(api_key: str) -> tuple[Principal | None, str | None]:
    """The key's principal, or None and why: None for an unknown key, else what is wrong with it."""
    presented = digest_of(api_key)
    found: Principal | None = None
    # No early exit: the time taken must not show which key matched.
    for stored, principal in _KEYS:
        if hmac.compare_digest(presented, stored):
            found = principal
    if found is not None:
        return found, None
    return _principal_from_database(presented)


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


def _principal_from_database(presented: str) -> tuple[Principal | None, str | None]:
    """MU-1 (3.11.0): a key of the table api_keys, checked for revocation, expiry and a disabled user."""
    from sqlalchemy.exc import SQLAlchemyError

    from app.database import SessionLocal
    from app.models.user import ApiKey, User

    try:
        with SessionLocal() as db:
            row = db.query(ApiKey, User).join(User, ApiKey.user_id == User.id).filter(ApiKey.sha256 == presented).first()
            if row is None:
                return None, None
            key, user = row
            now = _now()
            if key.revoked_at is not None:
                return None, "This API key has been revoked."
            if key.expires_at is not None and key.expires_at <= now:
                return None, f"This API key expired on {key.expires_at:%Y-%m-%d}."
            if user.disabled:
                return None, f"The user '{user.name}' is disabled."
            if user.role not in Role.__members__:
                return None, f"The user '{user.name}' has an unknown role '{user.role}'."
            if key.last_used_at is None or now - key.last_used_at >= _LAST_USED_EVERY:
                key.last_used_at = now
                try:
                    db.commit()
                except SQLAlchemyError:  # only a note: a read request (app/database.py) may not get to write
                    db.rollback()
            return Principal(user.name, Role[user.role], source="database", key_label=key.label, key_id=key.id,
                             expires_at=key.expires_at, display_name=user.display_name), None
    except SQLAlchemyError as exc:
        # A database without the tables (not migrated yet): only API_KEY and the key file work.
        logger.warning("Keys of the database cannot be read (%s); run the migrations.", exc.__class__.__name__)
        return None, None


def required_role(method: str, route_path: str) -> Role:
    """The role an operation needs. `route_path` is the route template."""
    path = _VERSION_PREFIX_RE.sub("", route_path)
    if path.startswith("/admin/"):
        return Role.admin  # users and keys (3.11.0)
    override = _ROLE_OVERRIDES.get((method, path))
    if override is not None:
        return override
    return Role.reader if method in ("GET", "HEAD", "OPTIONS") else Role.editor


async def authenticate(request: Request, api_key: str | None = Security(_api_key_header)) -> Principal:
    """Resolve the X-API-Key header to a principal, or raise 401. Notes who it is for the log and the record."""
    # In a worker thread: the lookup may read the database, which must not hold up the event loop (3.12.0)
    principal, problem = await run_in_threadpool(_find_principal, api_key) if api_key else (None, None)
    if principal is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=problem or "Missing or invalid API key.",
        )
    request.state.principal = principal
    context.identify(principal.name, principal.key_label)
    return principal


async def authorize(request: Request, principal: Principal = Depends(authenticate)) -> Principal:
    """Check that the caller's role covers the operation being called, or raise 403."""
    needed = required_role(request.method, request.scope["route"].path)
    if principal.role < needed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"API key '{principal.name}' has role '{principal.role.name}'; "
                f"'{needed.name}' is required."
            ),
        )
    if needed > Role.reader and "model_id" in request.path_params:
        path = _VERSION_PREFIX_RE.sub("", request.scope["route"].path)
        if path.startswith(_VIEWS_PATH):
            await run_in_threadpool(_guard_view, request.method, path, request.path_params["model_id"],
                                    request.path_params.get("view_id"))
        elif path not in (_CHANGES_PATH, _RECIPE_RUN_PATH, _RECIPE_DELETE_PATH):  # the changes service judges each operation (BL-56)
            await run_in_threadpool(_refuse_if_linked, request.method, request.scope["route"].path,
                                    request.path_params["model_id"])
    return principal


# BL-56 (3.15.0): a change under …/views is judged by the view, not by the model's link: no client changes
# what a source view shows (409), and a created view may be changed on a linked model too. Creating one is
# allowed. 3.23.0: the view itself (PUT and DELETE …/views/{view_id}) of a source view is renamed or deleted on a
# model mastered here; the route checks that (created_views.refuse_source_change).
_VIEWS_PATH = "/models/{model_id}/views"
_VIEW_ITSELF = "/models/{model_id}/views/{view_id}"
_CHANGES_PATH = "/models/{model_id}/changes"
# 3.24.0: running a recipe script changes only created views, which a linked model allows; the changes service judges
_RECIPE_RUN_PATH = "/models/{model_id}/recipe-scripts/run"
# 3.28.0: deleting a script's recipes deletes created views only; the changes service judges as well
_RECIPE_DELETE_PATH = "/models/{model_id}/recipe-scripts/delete-recipes"


def _guard_view(method: str, path: str, model_id: str, view_id: str | None) -> None:
    if view_id is None:
        return  # POST …/views makes a created view
    from app.database import SessionLocal
    from app.models.view import View
    from app.services.created_views import refuse_source

    try:
        model_key, key = int(model_id), int(view_id)
    except ValueError:
        return  # the route's own validation answers
    with SessionLocal() as db:
        view = db.query(View.id, View.name, View.origin).filter(View.id == key, View.model_id == model_key).first()
    if view is not None and not (path == _VIEW_ITSELF and method in ("PUT", "DELETE")):
        refuse_source(view)


def _refuse_if_linked(method: str, route_path: str, model_id: str) -> None:
    """409 for a change to a model linked to an .archimate file (BL-42), except the ones in _ALLOWED_ON_LINKED."""
    if (method, _VERSION_PREFIX_RE.sub("", route_path)) in _ALLOWED_ON_LINKED:
        return
    from app.database import SessionLocal
    from app.models.model_link import ModelLink

    try:
        key = int(model_id)
    except ValueError:
        return  # the route's own validation answers
    with SessionLocal() as db:
        link = db.query(ModelLink.path).filter(ModelLink.model_id == key).first()
    if link is not None:
        raise linked_conflict(key, link.path)


def linked_conflict(model_id: int, path: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail=(
            f"Model {model_id} is linked to '{path}' and is read-only: it is updated from that file. "
            "Change the file, or unlink the model first. Created views are the exception: they may be "
            "made and changed (3.15.0)."
        ),
    )
