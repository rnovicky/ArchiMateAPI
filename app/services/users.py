"""
MU-1 (3.11.0): users and their keys in the database. Used by the admin
endpoints (app/routers/v2/admin.py) and the command line (app/keys.py). A key
is made here and shown once; only its SHA-256 digest is kept.
"""

from __future__ import annotations

import datetime
import json
import re
import secrets
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.auth import STATIC_NAMES, Role, digest_of
from app.models.user import ApiKey, User

_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@-]{0,99}$")
# The days before its expiry from which /auth/me warns about a key.
EXPIRY_WARNING_DAYS = 14


def now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


def _iso(value: datetime.datetime | None) -> str | None:
    return value.isoformat() + "Z" if value else None


def key_json(k: ApiKey) -> dict[str, Any]:
    state = "revoked" if k.revoked_at else "expired" if k.expires_at and k.expires_at <= now() else "active"
    return {"id": k.id, "label": k.label, "state": state, "createdAt": _iso(k.created_at),
            "expiresAt": _iso(k.expires_at), "revokedAt": _iso(k.revoked_at), "lastUsedAt": _iso(k.last_used_at)}


def user_json(u: User) -> dict[str, Any]:
    return {"id": u.id, "name": u.name, "displayName": u.display_name, "role": u.role, "disabled": u.disabled,
            "createdAt": _iso(u.created_at), "keys": [key_json(k) for k in u.keys]}


def _role(role: str) -> str:
    if role not in Role.__members__:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"The role must be one of {', '.join(Role.__members__)}.")
    return role


def find_user(db: Session, ref: str | int) -> User:
    """A user by id or name."""
    user = db.get(User, int(ref)) if str(ref).isdigit() else db.query(User).filter(User.name == str(ref)).first()
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"There is no user '{ref}'.")
    return user


def create_user(db: Session, name: str, role: str, display_name: str | None = None) -> User:
    name = name.strip()
    if not _NAME_RE.match(name):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            "A user's name is 1 to 100 letters, digits and . _ @ -, starting with a letter or digit.")
    if name in STATIC_NAMES:
        raise HTTPException(status.HTTP_409_CONFLICT, f"'{name}' is the name of a key of API_KEY or the key file.")
    if db.query(User).filter(User.name == name).first() is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"There is a user '{name}' already.")
    user = User(name=name, role=_role(role), display_name=(display_name or "").strip() or None, created_at=now())
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def update_user(db: Session, user: User, *, role: str | None = None, display_name: str | None = None,
                disabled: bool | None = None) -> User:
    if role is not None:
        user.role = _role(role)
    if display_name is not None:
        user.display_name = display_name.strip() or None
    if disabled is not None:
        user.disabled = disabled
    db.commit()
    db.refresh(user)
    return user


def add_key(db: Session, user: User, label: str, expires_at: datetime.datetime | None = None) -> tuple[ApiKey, str]:
    """A new key for the user: (its row, the key itself, to be shown once)."""
    label = label.strip()
    if not label or len(label) > 100:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A key needs a label of 1 to 100 characters.")
    if expires_at is not None and expires_at <= now():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "The expiry date must be in the future.")
    plain = "amk_" + secrets.token_urlsafe(32)
    key = ApiKey(user_id=user.id, label=label, sha256=digest_of(plain), created_at=now(), expires_at=expires_at)
    db.add(key)
    db.commit()
    db.refresh(key)
    return key, plain


def revoke_key(db: Session, key_id: int) -> ApiKey:
    key = db.get(ApiKey, key_id)
    if key is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"There is no key {key_id}.")
    if key.revoked_at is None:
        key.revoked_at = now()
        db.commit()
        db.refresh(key)
    return key


def import_key_file(db: Session, path: str) -> list[str]:
    """
    The entries of a key file (API_KEYS_FILE) as users of the database, each with its key (label
    "from the key file"). Names that are users already are left out. Returns what was done, a line each.
    The file goes on working; remove the entries from it once the database has them.
    """
    entries = json.loads(Path(path).read_text(encoding="utf-8"))
    done = []
    for entry in entries:
        name, role, sha256 = entry.get("name"), entry.get("role"), (entry.get("sha256") or "").lower()
        if db.query(User).filter(User.name == name).first() is not None:
            done.append(f"{name}: a user already, left out")
            continue
        if db.query(ApiKey).filter(ApiKey.sha256 == sha256).first() is not None:
            done.append(f"{name}: its key is in the database already, left out")
            continue
        user = User(name=name, role=_role(role), created_at=now())
        db.add(user)
        db.flush()
        db.add(ApiKey(user_id=user.id, label="from the key file", sha256=sha256, created_at=now()))
        done.append(f"{name}: user ({role}) with its key")
    db.commit()
    return done
