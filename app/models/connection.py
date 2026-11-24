from __future__ import annotations

from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import CheckConstraint, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.bendpoint import Bendpoint
    from app.models.node import Node
    from app.models.relationship import Relationship
    from app.models.view import View


class Connection(Base):
    """
    A single <connection> on a view (a line between two nodes).

    `source_node_id` / `target_node_id` reference NODES, not elements or
    relationships — the diagram topology is a separate graph layered over
    the model-level source/target already on the underlying <relationship>.
    A `Line` connection (no ArchiMate semantics) may omit both endpoints and
    `relationship_ref_id`.

    Maps to the `connections` table.
    """

    __tablename__ = "connections"
    __table_args__ = (
        UniqueConstraint("model_id", "xmi_identifier", name="uq_connections_model_xmi"),
        # Each end is a node or another connection, never both. Only a Line
        # may leave an end, or the relationship, out.
        CheckConstraint(
            "(CASE WHEN source_node_id IS NOT NULL THEN 1 ELSE 0 END"
            " + CASE WHEN source_connection_id IS NOT NULL THEN 1 ELSE 0 END) <= 1"
            " AND (CASE WHEN target_node_id IS NOT NULL THEN 1 ELSE 0 END"
            " + CASE WHEN target_connection_id IS NOT NULL THEN 1 ELSE 0 END) <= 1"
            " AND (type = 'Line' OR ("
            "relationship_ref_id IS NOT NULL"
            " AND (source_node_id IS NOT NULL OR source_connection_id IS NOT NULL)"
            " AND (target_node_id IS NOT NULL OR target_connection_id IS NOT NULL)))",
            name="chk_connections_endpoints",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model_id: Mapped[int] = mapped_column(
        ForeignKey("models.id", ondelete="CASCADE"), nullable=False, index=True
    )
    view_id: Mapped[int] = mapped_column(
        ForeignKey("views.id", ondelete="CASCADE"), nullable=False, index=True
    )
    xmi_identifier: Mapped[str] = mapped_column(String(255), nullable=False)
    # xsi:type: Relationship | NestingRelationship | Line
    type: Mapped[str] = mapped_column(String(20), nullable=False)
    source_node_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("nodes.id", ondelete="CASCADE"), nullable=True, index=True
    )
    target_node_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("nodes.id", ondelete="CASCADE"), nullable=True, index=True
    )
    # The exchange format lets a connection end on another connection of the
    # same view. That is how a view draws a relationship whose source or
    # target is itself a relationship.
    source_connection_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("connections.id", ondelete="CASCADE"), nullable=True, index=True
    )
    target_connection_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("connections.id", ondelete="CASCADE"), nullable=True, index=True
    )
    relationship_ref_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("relationships.id", ondelete="CASCADE"), nullable=True, index=True
    )
    label: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    documentation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    source_attachment_x: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    source_attachment_y: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    target_attachment_x: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    target_attachment_y: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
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
        "View", back_populates="connections", foreign_keys=[view_id]
    )
    source_node: Mapped[Optional["Node"]] = relationship(
        "Node", foreign_keys=[source_node_id], back_populates="outgoing_connections"
    )
    target_node: Mapped[Optional["Node"]] = relationship(
        "Node", foreign_keys=[target_node_id], back_populates="incoming_connections"
    )
    source_connection: Mapped[Optional["Connection"]] = relationship(
        "Connection",
        remote_side="Connection.id",
        foreign_keys=[source_connection_id],
        back_populates="attached_as_source",
    )
    attached_as_source: Mapped[List["Connection"]] = relationship(
        "Connection",
        foreign_keys=[source_connection_id],
        back_populates="source_connection",
        passive_deletes=True,
    )
    target_connection: Mapped[Optional["Connection"]] = relationship(
        "Connection",
        remote_side="Connection.id",
        foreign_keys=[target_connection_id],
        back_populates="attached_as_target",
    )
    attached_as_target: Mapped[List["Connection"]] = relationship(
        "Connection",
        foreign_keys=[target_connection_id],
        back_populates="target_connection",
        passive_deletes=True,
    )
    relationship_ref: Mapped[Optional["Relationship"]] = relationship(
        "Relationship", foreign_keys=[relationship_ref_id], back_populates="connection_refs"
    )
    view_ref: Mapped[Optional["View"]] = relationship(
        "View", foreign_keys=[view_ref_id], back_populates="connection_view_refs"
    )
    bendpoints: Mapped[List["Bendpoint"]] = relationship(
        "Bendpoint",
        back_populates="connection",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Bendpoint.sort_order",
    )
