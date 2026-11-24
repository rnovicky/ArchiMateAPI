"""v2: MU-1 (3.11.0), users and their keys. Role admin for everything here (app/auth.py, /admin/)."""

import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import JSONResponse, Response
from pydantic import Field
from sqlalchemy.orm import Session

from app.auth import Principal, authorize
from app.database import get_db
from app.models.user import User
from app.schemas.common import AppBaseModel
from app.services import users

router = APIRouter(prefix="/admin", tags=["Users and keys"], dependencies=[Depends(authorize)])


class UserCreate(AppBaseModel):
    name: str = Field(description="What the record of changes and the logs name: letters, digits, . _ @ -")
    role: str = Field(description="reader, editor or admin")
    display_name: str | None = None


class UserUpdate(AppBaseModel):
    role: str | None = None
    display_name: str | None = None
    disabled: bool | None = Field(None, description="A disabled user's keys are refused")


class KeyCreate(AppBaseModel):
    label: str = Field(description="What the key is for: Browser, MCP on laptop, script")
    expires_at: datetime.datetime | None = Field(None, description="When it stops working (UTC); default: never")


def _naive_utc(value: datetime.datetime | None) -> datetime.datetime | None:
    if value is None or value.tzinfo is None:
        return value
    return value.astimezone(datetime.timezone.utc).replace(tzinfo=None)


@router.get("/users", summary="List the users and their keys")
def list_users(db: Session = Depends(get_db)) -> JSONResponse:
    return JSONResponse({"items": [users.user_json(u) for u in db.query(User).order_by(User.name)]})


@router.post("/users", summary="Create a user", status_code=status.HTTP_201_CREATED)
def create_user(body: UserCreate, db: Session = Depends(get_db)) -> JSONResponse:
    user = users.create_user(db, body.name, body.role, body.display_name)
    return JSONResponse(users.user_json(user), status_code=status.HTTP_201_CREATED)


@router.get("/users/{user_id}", summary="Get a user and their keys")
def get_user(user_id: int, db: Session = Depends(get_db)) -> JSONResponse:
    return JSONResponse(users.user_json(users.find_user(db, user_id)))


@router.put("/users/{user_id}", summary="Change a user's role or display name, or disable them")
def update_user(user_id: int, body: UserUpdate, db: Session = Depends(get_db)) -> JSONResponse:
    user = users.update_user(db, users.find_user(db, user_id), role=body.role, display_name=body.display_name,
                             disabled=body.disabled)
    return JSONResponse(users.user_json(user))


@router.delete("/users/{user_id}", summary="Delete a user and their keys", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(user_id: int, principal: Principal = Depends(authorize), db: Session = Depends(get_db)) -> Response:
    user = users.find_user(db, user_id)
    if principal.source == "database" and principal.name == user.name:
        raise HTTPException(status.HTTP_409_CONFLICT, "You cannot delete yourself.")
    db.delete(user)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/users/{user_id}/keys", summary="Make a key for a user; the key is in this answer only",
             status_code=status.HTTP_201_CREATED)
def add_key(user_id: int, body: KeyCreate, db: Session = Depends(get_db)) -> JSONResponse:
    key, plain = users.add_key(db, users.find_user(db, user_id), body.label, _naive_utc(body.expires_at))
    return JSONResponse({**users.key_json(key), "key": plain}, status_code=status.HTTP_201_CREATED)


@router.delete("/keys/{key_id}", summary="Revoke a key: refused from now on, kept in the list")
def revoke_key(key_id: int, db: Session = Depends(get_db)) -> JSONResponse:
    return JSONResponse(users.key_json(users.revoke_key(db, key_id)))
