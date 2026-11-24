from __future__ import annotations

from typing import TYPE_CHECKING, List

from sqlalchemy import ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.archimate_model import ArchimateModel
    from app.models.property_value import PropertyValue


class PropertyDefinition(Base):
    """
    Declares the type and name of a custom property for a model.
    Corresponds to <propertyDefinition> in XMI.
    Maps to the `property_definitions` table.
    """

    __tablename__ = "property_definitions"
    __table_args__ = (
        UniqueConstraint("model_id", "xmi_identifier", name="uq_propdef_model_xmi"),
        # T10 (3.12.0): also on MariaDB, two writers cannot both make a definition of one name
        UniqueConstraint("model_id", "name", name="uq_propdef_model_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model_id: Mapped[int] = mapped_column(
        ForeignKey("models.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    xmi_identifier: Mapped[str] = mapped_column(String(255), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    # data_type: one of string | boolean | currency | date | time | number
    data_type: Mapped[str] = mapped_column(String(20), nullable=False)

    # ------------------------------------------------------------------ relationships
    model: Mapped["ArchimateModel"] = relationship(
        "ArchimateModel", back_populates="property_definitions"
    )
    property_values: Mapped[List["PropertyValue"]] = relationship(
        "PropertyValue",
        back_populates="property_definition",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
