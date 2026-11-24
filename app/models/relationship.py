from __future__ import annotations

from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.archimate_model import ArchimateModel
    from app.models.element import Element
    from app.models.property_value import PropertyValue
    from app.models.organization import Organization
    from app.models.node import Node
    from app.models.connection import Connection


class Relationship(Base):
    """
    An ArchiMate relationship (any xsi:type from RelationshipTypeEnum).
    Maps to the `relationships` table.

    Note: the Python attribute name `db_relationships` is used on ArchimateModel
    to avoid shadowing SQLAlchemy's `relationship()` function import. Here, the
    back_populates key must match that attribute name.
    """

    __tablename__ = "relationships"
    __table_args__ = (
        UniqueConstraint("model_id", "xmi_identifier", name="uq_relationships_model_xmi"),
        CheckConstraint(
            "(source_element_id IS NOT NULL) + (source_relationship_id IS NOT NULL) = 1",
            name="chk_relationships_source",
        ),
        CheckConstraint(
            "(target_element_id IS NOT NULL) + (target_relationship_id IS NOT NULL) = 1",
            name="chk_relationships_target",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model_id: Mapped[int] = mapped_column(
        ForeignKey("models.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    xmi_identifier: Mapped[str] = mapped_column(String(255), nullable=False)
    type: Mapped[str] = mapped_column(String(100), nullable=False)
    # Source/target reference either an element or another relationship (the
    # XSD's source/target attributes are plain xs:IDREF, unconstrained to a
    # concept kind — see xmi-basic-description.md §3). Exactly one of each
    # pair is set, enforced by the CHECK constraints above.
    source_element_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("elements.id", ondelete="CASCADE"), nullable=True, index=True
    )
    source_relationship_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("relationships.id", ondelete="CASCADE"), nullable=True, index=True
    )
    target_element_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("elements.id", ondelete="CASCADE"), nullable=True, index=True
    )
    target_relationship_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("relationships.id", ondelete="CASCADE"), nullable=True, index=True
    )
    name: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    documentation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # BL-54 (3.13.1): casefold() of the text, kept by app/models/folding.py, for searching without Python in SQL
    name_folded: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    documentation_folded: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Type-specific optional attributes (see Appendix B of xmi-basic-description.md)
    access_type: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    influence_modifier: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    is_directed: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)

    # ------------------------------------------------------------------ relationships
    model: Mapped["ArchimateModel"] = relationship(
        "ArchimateModel", back_populates="db_relationships"
    )
    source_element: Mapped[Optional["Element"]] = relationship(
        "Element",
        foreign_keys=[source_element_id],
        back_populates="outgoing_relationships",
    )
    target_element: Mapped[Optional["Element"]] = relationship(
        "Element",
        foreign_keys=[target_element_id],
        back_populates="incoming_relationships",
    )
    # Self-referential: this relationship's source/target is another relationship.
    source_relationship: Mapped[Optional["Relationship"]] = relationship(
        "Relationship",
        remote_side="Relationship.id",
        foreign_keys=[source_relationship_id],
        back_populates="source_of_relationships",
    )
    source_of_relationships: Mapped[List["Relationship"]] = relationship(
        "Relationship",
        foreign_keys=[source_relationship_id],
        back_populates="source_relationship",
        passive_deletes=True,
    )
    target_relationship: Mapped[Optional["Relationship"]] = relationship(
        "Relationship",
        remote_side="Relationship.id",
        foreign_keys=[target_relationship_id],
        back_populates="target_of_relationships",
    )
    target_of_relationships: Mapped[List["Relationship"]] = relationship(
        "Relationship",
        foreign_keys=[target_relationship_id],
        back_populates="target_relationship",
        passive_deletes=True,
    )
    property_values: Mapped[List["PropertyValue"]] = relationship(
        "PropertyValue",
        back_populates="rel",
        cascade="all, delete-orphan",
        passive_deletes=True,
        foreign_keys="PropertyValue.relationship_id",
    )
    organization_refs: Mapped[List["Organization"]] = relationship(
        "Organization",
        foreign_keys="Organization.ref_relationship_id",
        back_populates="ref_relationship",
        passive_deletes=True,
    )

    # View nodes of xsi:type="Label" whose conceptRef points to this relationship.
    node_concept_refs: Mapped[List["Node"]] = relationship(
        "Node",
        foreign_keys="Node.concept_ref_relationship_id",
        back_populates="concept_ref_relationship",
        passive_deletes=True,
    )
    # Connections of xsi:type="Relationship"/"NestingRelationship" that render this relationship.
    connection_refs: Mapped[List["Connection"]] = relationship(
        "Connection",
        foreign_keys="Connection.relationship_ref_id",
        back_populates="relationship_ref",
        passive_deletes=True,
    )
