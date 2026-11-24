from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Integer
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.connection import Connection


class Bendpoint(Base):
    """
    An ordered <bendpoint> waypoint on a connection. Order matters for
    correct line routing, hence `sort_order`.
    Maps to the `bendpoints` table.
    """

    __tablename__ = "bendpoints"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    connection_id: Mapped[int] = mapped_column(
        ForeignKey("connections.id", ondelete="CASCADE"), nullable=False, index=True
    )
    x: Mapped[int] = mapped_column(Integer, nullable=False)
    y: Mapped[int] = mapped_column(Integer, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")

    connection: Mapped["Connection"] = relationship("Connection", back_populates="bendpoints")
