from __future__ import annotations

import datetime
from typing import Any, Optional

from sqlalchemy import JSON, DateTime, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ChangeEntry(Base):
    """
    One entry of the record of changes (MU-16, 3.11.0): who changed which
    item of which model, when, from what to what. Written in the transaction
    of the change (app/services/change_log.py). No foreign keys: the entries
    of a deleted model, and of a deleted user, stay. Maps to `change_log`.
    """

    __tablename__ = "change_log"
    __table_args__ = (
        Index("ix_change_log_model_time", "model_id", "time"),
        Index("ix_change_log_item", "model_id", "kind", "item_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    time: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False, index=True)
    model_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    model_name: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    # The model's revision after the change.
    revision: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    user_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    key_label: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    # From the X-Client header: "ArchiMate Browser 2.13.0", "ArchiMate MCP 1.7.0"
    client: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    request_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    # create, update, delete; import, replace, deleteModel for a model as a whole
    op: Mapped[str] = mapped_column(String(20), nullable=False)
    # element, relationship, view, node, connection, folder, filing, property, propertyDefinition, metadata, model
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    item_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    xmi_identifier: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    # What the item is called, for reading the record without the item.
    name: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    before: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    after: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
