from __future__ import annotations

from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.archimate_model import ArchimateModel
    from app.models.relationship import Relationship
    from app.models.property_value import PropertyValue
    from app.models.organization import Organization
    from app.models.node import Node


class Element(Base):
    """
    An ArchiMate element (any xsi:type from ElementTypeEnum, CompositeTypeEnum,
    or RelationshipConnectorEnum).
    Maps to the `elements` table.
    """

    __tablename__ = "elements"
    __table_args__ = (
        UniqueConstraint("model_id", "xmi_identifier", name="uq_elements_model_xmi"),
        Index("ix_elements_type", "type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model_id: Mapped[int] = mapped_column(
        ForeignKey("models.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    xmi_identifier: Mapped[str] = mapped_column(String(255), nullable=False)
    type: Mapped[str] = mapped_column(String(100), nullable=False)
    # Nullable: Grouping, Location, AndJunction, OrJunction don't require
    # <name> per the XSD (see xmi-basic-description.md §2).
    name: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    documentation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # BL-54 (3.13.1): casefold() of the text, kept by app/models/folding.py, for searching without Python in SQL
    name_folded: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    documentation_folded: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # ------------------------------------------------------------------ relationships
    model: Mapped["ArchimateModel"] = relationship("ArchimateModel", back_populates="elements")

    property_values: Mapped[List["PropertyValue"]] = relationship(
        "PropertyValue",
        back_populates="element",
        cascade="all, delete-orphan",
        passive_deletes=True,
        foreign_keys="PropertyValue.element_id",
    )

    # Relationships where this element is the source.
    # DB-level CASCADE on relationships.source_element_id handles deletion; use passive_deletes.
    outgoing_relationships: Mapped[List["Relationship"]] = relationship(
        "Relationship",
        foreign_keys="Relationship.source_element_id",
        back_populates="source_element",
        passive_deletes=True,
    )

    # Relationships where this element is the target.
    incoming_relationships: Mapped[List["Relationship"]] = relationship(
        "Relationship",
        foreign_keys="Relationship.target_element_id",
        back_populates="target_element",
        passive_deletes=True,
    )

    # Organization leaf items that reference this element.
    organization_refs: Mapped[List["Organization"]] = relationship(
        "Organization",
        foreign_keys="Organization.ref_element_id",
        back_populates="ref_element",
        passive_deletes=True,
    )

    # View nodes of xsi:type="Element" that render this element.
    node_refs: Mapped[List["Node"]] = relationship(
        "Node",
        foreign_keys="Node.element_ref_id",
        back_populates="element_ref",
        passive_deletes=True,
    )
    # View nodes of xsi:type="Label" whose conceptRef points to this element.
    node_concept_refs: Mapped[List["Node"]] = relationship(
        "Node",
        foreign_keys="Node.concept_ref_element_id",
        back_populates="concept_ref_element",
        passive_deletes=True,
    )
