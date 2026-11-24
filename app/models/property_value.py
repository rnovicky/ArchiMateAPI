from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from sqlalchemy import CheckConstraint, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.archimate_model import ArchimateModel
    from app.models.element import Element
    from app.models.relationship import Relationship
    from app.models.property_definition import PropertyDefinition
    from app.models.view import View


class PropertyValue(Base):
    """
    A concrete property value attached to exactly one owner:
    a model, an element, a relationship, or a view.

    The CHECK constraint ensures exactly one owner FK is non-NULL. The XSD
    allows a single <property> to contain multiple <value> entries (e.g. one
    per language); each becomes its own row sharing the same
    property_definition_id + owner, differentiated by `lang`.

    Maps to the `properties` table.

    Note: named PropertyValue (not Property) to avoid shadowing Python's
    built-in `property` descriptor.
    """

    __tablename__ = "properties"
    __table_args__ = (
        CheckConstraint(
            "(model_id IS NOT NULL) + (element_id IS NOT NULL) + "
            "(relationship_id IS NOT NULL) + (view_id IS NOT NULL) = 1",
            name="chk_properties_single_owner",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    property_definition_id: Mapped[int] = mapped_column(
        ForeignKey("property_definitions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    value: Mapped[str] = mapped_column(Text, nullable=False)
    # BL-54 (3.13.1): casefold() of the text, kept by app/models/folding.py, for searching without Python in SQL
    value_folded: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    lang: Mapped[Optional[str]] = mapped_column(String(35), nullable=True)

    # Exactly one of the four owner FKs is non-NULL.
    model_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("models.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    element_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("elements.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    relationship_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("relationships.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    view_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("views.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )

    # ------------------------------------------------------------------ relationships
    property_definition: Mapped["PropertyDefinition"] = relationship(
        "PropertyDefinition", back_populates="property_values"
    )
    model: Mapped[Optional["ArchimateModel"]] = relationship(
        "ArchimateModel",
        back_populates="property_values",
        foreign_keys=[model_id],
    )
    element: Mapped[Optional["Element"]] = relationship(
        "Element",
        back_populates="property_values",
        foreign_keys=[element_id],
    )
    # `rel` avoids shadowing the imported sqlalchemy.orm.relationship function.
    rel: Mapped[Optional["Relationship"]] = relationship(
        "Relationship",
        back_populates="property_values",
        foreign_keys=[relationship_id],
    )
    view: Mapped[Optional["View"]] = relationship(
        "View",
        back_populates="property_values",
        foreign_keys=[view_id],
    )
