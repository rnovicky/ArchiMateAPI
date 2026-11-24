from __future__ import annotations

from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.connection import Connection
    from app.models.element import Element
    from app.models.relationship import Relationship
    from app.models.view import View


class Node(Base):
    """
    A single <node> on a view (a box on the diagram canvas).

    Self-referential `parent_node_id` forms the visual containment tree —
    only Container and Element node types nest children. `x`/`y`/`w`/`h` are
    always relative to the view's origin, even for nested nodes.

    Style is stored as flat nullable columns mirroring the XSD's <style>
    element (lineColor/fillColor/font/lineWidth), matching the project's
    "sparse nullable columns over over-engineering" design philosophy.

    Maps to the `nodes` table.
    """

    __tablename__ = "nodes"
    __table_args__ = (
        UniqueConstraint("model_id", "xmi_identifier", name="uq_nodes_model_xmi"),
        CheckConstraint(
            "type <> 'Element' OR element_ref_id IS NOT NULL",
            name="chk_nodes_element_ref",
        ),
        CheckConstraint(
            "concept_ref_element_id IS NULL OR concept_ref_relationship_id IS NULL",
            name="chk_nodes_concept_ref",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # Denormalized for identifier-scoping and to avoid a recursive query just
    # to find "all nodes in view X" (mirrors organizations' model_id + parent_id).
    model_id: Mapped[int] = mapped_column(
        ForeignKey("models.id", ondelete="CASCADE"), nullable=False, index=True
    )
    view_id: Mapped[int] = mapped_column(
        ForeignKey("views.id", ondelete="CASCADE"), nullable=False, index=True
    )
    parent_node_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("nodes.id", ondelete="CASCADE"), nullable=True, index=True
    )
    xmi_identifier: Mapped[str] = mapped_column(String(255), nullable=False)
    # xsi:type: Element | Container | Label
    type: Mapped[str] = mapped_column(String(20), nullable=False)
    x: Mapped[int] = mapped_column(Integer, nullable=False)
    y: Mapped[int] = mapped_column(Integer, nullable=False)
    w: Mapped[int] = mapped_column(Integer, nullable=False)
    h: Mapped[int] = mapped_column(Integer, nullable=False)
    # Required when type == "Element"
    element_ref_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("elements.id", ondelete="CASCADE"), nullable=True, index=True
    )
    # Label only: conceptRef points to at most one of element/relationship
    concept_ref_element_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("elements.id", ondelete="CASCADE"), nullable=True, index=True
    )
    concept_ref_relationship_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("relationships.id", ondelete="CASCADE"), nullable=True, index=True
    )
    xpath_part: Mapped[Optional[str]] = mapped_column(String(1000), nullable=True)
    label: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    documentation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Optional drill-down target view; only the first <viewRef> is kept (see
    # xmi_basic_db_description.md §4 — deliberate simplification).
    view_ref_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("views.id", ondelete="SET NULL"), nullable=True, index=True
    )
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")

    # ------------------------------------------------------------------ style (<style>)
    line_color_r: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    line_color_g: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    line_color_b: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    line_color_a: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    fill_color_r: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    fill_color_g: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    fill_color_b: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    fill_color_a: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    font_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    font_size: Mapped[Optional[float]] = mapped_column(Numeric(4, 1), nullable=True)
    font_style: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    font_color_r: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    font_color_g: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    font_color_b: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    font_color_a: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    line_width: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # ------------------------------------------------------------------ relationships
    view: Mapped["View"] = relationship(
        "View", back_populates="nodes", foreign_keys=[view_id]
    )

    # Self-referential adjacency list (same pattern as Organization).
    parent: Mapped[Optional["Node"]] = relationship(
        "Node",
        remote_side="Node.id",
        foreign_keys=[parent_node_id],
        back_populates="children",
    )
    children: Mapped[List["Node"]] = relationship(
        "Node",
        foreign_keys=[parent_node_id],
        back_populates="parent",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Node.sort_order",
    )

    element_ref: Mapped[Optional["Element"]] = relationship(
        "Element", foreign_keys=[element_ref_id], back_populates="node_refs"
    )
    concept_ref_element: Mapped[Optional["Element"]] = relationship(
        "Element", foreign_keys=[concept_ref_element_id], back_populates="node_concept_refs"
    )
    concept_ref_relationship: Mapped[Optional["Relationship"]] = relationship(
        "Relationship",
        foreign_keys=[concept_ref_relationship_id],
        back_populates="node_concept_refs",
    )
    view_ref: Mapped[Optional["View"]] = relationship(
        "View", foreign_keys=[view_ref_id], back_populates="node_view_refs"
    )

    # Connections where this node is the source/target endpoint.
    outgoing_connections: Mapped[List["Connection"]] = relationship(
        "Connection",
        foreign_keys="Connection.source_node_id",
        back_populates="source_node",
        passive_deletes=True,
    )
    incoming_connections: Mapped[List["Connection"]] = relationship(
        "Connection",
        foreign_keys="Connection.target_node_id",
        back_populates="target_node",
        passive_deletes=True,
    )
