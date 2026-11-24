from __future__ import annotations

import datetime
from typing import List, Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class User(Base):
    """
    A person or a program that uses the API (MU-1, 3.11.0). The role is the
    user's; a user has one or more keys. Maps to the `users` table.
    """

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # What the record of changes and the logs name.
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    display_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    # reader, editor or admin (app.auth.Role)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    # A disabled user's keys are refused; the user stays in the record.
    disabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="0")
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False)

    keys: Mapped[List["ApiKey"]] = relationship(back_populates="user", cascade="all, delete-orphan",
                                                passive_deletes=True, order_by="ApiKey.id")


class ApiKey(Base):
    """
    One key of a user, stored as the SHA-256 of the key, never the key itself
    (MU-1, 3.11.0). Times are UTC. Maps to the `api_keys` table.
    """

    __tablename__ = "api_keys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    # What the key is for: "Browser", "MCP on laptop", "script".
    label: Mapped[str] = mapped_column(String(100), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False)
    # None: does not expire.
    expires_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)
    revoked_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)
    # Updated at most every few minutes (app.auth).
    last_used_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)

    user: Mapped[User] = relationship(back_populates="keys")
