from __future__ import annotations

import datetime
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ModelLink(Base):
    """
    A model linked to an .archimate file (BL-42). The model is read-only and
    updated from the file: by hand (POST …/link/update) or every
    `interval_minutes`. Times are UTC. Maps to the `model_links` table.
    """

    __tablename__ = "model_links"

    model_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("models.id", ondelete="CASCADE"), primary_key=True
    )
    path: Mapped[str] = mapped_column(String(1000), nullable=False)
    # None: updated by hand only.
    interval_minutes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # SHA-256 of the file the model was last updated from: an unchanged file is not converted again.
    file_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    last_checked_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)
    last_updated_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)
    # "updated", "unchanged" or "failed"
    last_status: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    last_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
