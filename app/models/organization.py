from __future__ import annotations

from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import CheckConstraint, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.archimate_model import ArchimateModel
    from app.models.element import Element
    from app.models.relationship import Relationship
    from app.models.view import View


class Organization(Base):
    """
    A node in the model's folder hierarchy.

    Folder node : label is set, no reference is set.
    Leaf node   : label is NULL, exactly one of ref_element_id /
                  ref_relationship_id / ref_view_id is set.

    A leaf is deleted together with the element, relationship or view it
    references (ON DELETE CASCADE).

    Uses the adjacency-list pattern for unlimited nesting depth.
    Maps to the `organizations` table.
    """

    __tablename__ = "organizations"
    __table_args__ = (
        CheckConstraint(
            "(CASE WHEN ref_element_id IS NOT NULL THEN 1 ELSE 0 END"
            " + CASE WHEN ref_relationship_id IS NOT NULL THEN 1 ELSE 0 END"
            " + CASE WHEN ref_view_id IS NOT NULL THEN 1 ELSE 0 END) <= 1",
            name="chk_organizations_single_ref",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model_id: Mapped[int] = mapped_column(
        ForeignKey("models.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    parent_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    xmi_identifier: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    label: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    documentation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    ref_element_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("elements.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    ref_relationship_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("relationships.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    ref_view_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("views.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )

    # ------------------------------------------------------------------ relationships
    model: Mapped["ArchimateModel"] = relationship(
        "ArchimateModel", back_populates="organizations"
    )

    # Self-referential adjacency list
    parent: Mapped[Optional["Organization"]] = relationship(
        "Organization",
        remote_side="Organization.id",
        foreign_keys="Organization.parent_id",
        back_populates="children",
    )
    children: Mapped[List["Organization"]] = relationship(
        "Organization",
        foreign_keys="Organization.parent_id",
        back_populates="parent",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Organization.sort_order",
    )

    ref_element: Mapped[Optional["Element"]] = relationship(
        "Element",
        foreign_keys=[ref_element_id],
        back_populates="organization_refs",
    )
    ref_relationship: Mapped[Optional["Relationship"]] = relationship(
        "Relationship",
        foreign_keys=[ref_relationship_id],
        back_populates="organization_refs",
    )
    ref_view: Mapped[Optional["View"]] = relationship(
        "View",
        foreign_keys=[ref_view_id],
        back_populates="organization_refs",
    )
