from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from sqlalchemy import ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.archimate_model import ArchimateModel


class ModelMetadata(Base):
    """
    One <schemaInfo> block from the model's optional <metadata> element.

    The XSD's inline (single-block) form is normalized to a single implicit
    row here; an explicit <schemaInfo> wrapper (repeatable) becomes one row
    per block. Vocabulary-specific content (e.g. Dublin Core dc:* elements)
    is stored as a raw serialized XML fragment in `content` since it can come
    from any external namespace.

    Maps to the `model_metadata` table.
    """

    __tablename__ = "model_metadata"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model_id: Mapped[int] = mapped_column(
        ForeignKey("models.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    schema_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    schema_version: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")

    # ------------------------------------------------------------------ relationships
    model: Mapped["ArchimateModel"] = relationship(
        "ArchimateModel", back_populates="metadata_blocks"
    )
