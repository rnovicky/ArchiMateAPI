from __future__ import annotations

import datetime
from typing import TYPE_CHECKING, Any, List, Optional

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.archimate_model import ArchimateModel
    from app.models.connection import Connection
    from app.models.node import Node
    from app.models.organization import Organization
    from app.models.property_value import PropertyValue


class View(Base):
    """
    A single <view> diagram.

    Holds a tree of <node>s (self-referential adjacency list on Node) and a
    list of <connection>s. Maps to the `views` table.
    """

    __tablename__ = "views"
    __table_args__ = (
        UniqueConstraint("model_id", "xmi_identifier", name="uq_views_model_xmi"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model_id: Mapped[int] = mapped_column(
        ForeignKey("models.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    xmi_identifier: Mapped[str] = mapped_column(String(255), nullable=False)
    type: Mapped[str] = mapped_column(
        String(50), nullable=False, default="Diagram", server_default="Diagram"
    )
    name: Mapped[str] = mapped_column(String(500), nullable=False)
    documentation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # BL-54 (3.13.1): casefold() of the text, kept by app/models/folding.py, for searching without Python in SQL
    name_folded: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    documentation_folded: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    viewpoint: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    # Raw XMI identifier string of a <viewpoint> definition; the full
    # <viewpoints> catalog (concerns, stakeholders, allowed types) is not
    # modeled, see xmi_basic_db_description.md §4.
    viewpoint_ref: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    # BL-56 (3.15.0): 'source' (from the model's file) or 'created' (made through the API; CREATED_VIEWS.md)
    origin: Mapped[str] = mapped_column(String(10), nullable=False, default="source", server_default="source")
    # A created view: the XMI identifier of the source view it was copied from
    based_on: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    # A created view: what an update from the source took out of it, until it is saved again
    lost: Mapped[Optional[list[dict[str, Any]]]] = mapped_column(JSON, nullable=True)
    created_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)
    # A created view: how often its content was saved; part of its version (a save is a change of the view)
    content_revision: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # 3.22.0: a created view that is a recipe: the Browser link of a generated diagram, without a drawing
    recipe: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # 3.24.0: a recipe made by a recipe script: the script's name, and which of its diagrams (the name template, and
    # the element's token for 'for each'); running the script again updates it
    script: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    script_key: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # ------------------------------------------------------------------ relationships
    model: Mapped["ArchimateModel"] = relationship("ArchimateModel", back_populates="views")

    nodes: Mapped[List["Node"]] = relationship(
        "Node",
        back_populates="view",
        cascade="all, delete-orphan",
        passive_deletes=True,
        foreign_keys="Node.view_id",
    )
    connections: Mapped[List["Connection"]] = relationship(
        "Connection",
        back_populates="view",
        cascade="all, delete-orphan",
        passive_deletes=True,
        foreign_keys="Connection.view_id",
    )
    property_values: Mapped[List["PropertyValue"]] = relationship(
        "PropertyValue",
        back_populates="view",
        cascade="all, delete-orphan",
        passive_deletes=True,
        foreign_keys="PropertyValue.view_id",
    )

    # Nodes/connections elsewhere (in this or other views) that drill down
    # into this view via <viewRef>. ondelete="SET NULL" on the FK means
    # deleting this view just clears the reference, not the referencing node.
    node_view_refs: Mapped[List["Node"]] = relationship(
        "Node",
        foreign_keys="Node.view_ref_id",
        back_populates="view_ref",
        passive_deletes=True,
    )
    connection_view_refs: Mapped[List["Connection"]] = relationship(
        "Connection",
        foreign_keys="Connection.view_ref_id",
        back_populates="view_ref",
        passive_deletes=True,
    )
    # Organization leaf items that file this view in a folder.
    organization_refs: Mapped[List["Organization"]] = relationship(
        "Organization",
        foreign_keys="Organization.ref_view_id",
        back_populates="ref_view",
        passive_deletes=True,
    )
