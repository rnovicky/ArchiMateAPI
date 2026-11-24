"""
Connection schemas. Like NodeRead, ConnectionRead is built explicitly by the
views router rather than via plain ORM auto-mapping, since style, the
sourceAttachment/targetAttachment points, and the ordered bendpoints list all
need assembly beyond a 1:1 attribute copy.
"""

from pydantic import Field

from app.schemas.common import AppBaseModel, PagedResponse, Versioned
from app.schemas.enums import ConnectionType
from app.schemas.style import Point, PointIn, Style, StyleIn


class BendpointSchema(AppBaseModel):
    x: int
    y: int


class BendpointIn(BendpointSchema):
    """A bendpoint as clients send it: x and y are xs:nonNegativeInteger (BL-2)."""

    x: int = Field(ge=0)
    y: int = Field(ge=0)


class ConnectionRead(Versioned):
    id: int
    model_id: int
    view_id: int
    xmi_identifier: str
    type: ConnectionType
    source_node_id: int | None = None
    target_node_id: int | None = None
    # An end is a node or another connection of the same view, never both.
    source_connection_id: int | None = None
    target_connection_id: int | None = None
    relationship_ref_id: int | None = None
    label: str | None = None
    documentation: str | None = None
    source_attachment: Point | None = None
    target_attachment: Point | None = None
    view_ref_id: int | None = None
    sort_order: int = 0
    style: Style | None = None
    bendpoints: list[BendpointSchema] = []


class ConnectionCreate(AppBaseModel):
    xmi_identifier: str
    type: ConnectionType
    source_node_id: int | None = None
    target_node_id: int | None = None
    # An end is a node or another connection of the same view, never both.
    source_connection_id: int | None = None
    target_connection_id: int | None = None
    relationship_ref_id: int | None = None
    label: str | None = None
    documentation: str | None = None
    source_attachment: PointIn | None = None
    target_attachment: PointIn | None = None
    view_ref_id: int | None = None
    sort_order: int = 0
    style: StyleIn | None = None
    bendpoints: list[BendpointIn] = []


class ConnectionUpdate(AppBaseModel):
    """All fields optional — supply only those that should change.
    If `bendpoints` is supplied, it replaces the full ordered waypoint list."""

    xmi_identifier: str | None = None
    type: ConnectionType | None = None
    source_node_id: int | None = None
    target_node_id: int | None = None
    # An end is a node or another connection of the same view, never both.
    source_connection_id: int | None = None
    target_connection_id: int | None = None
    relationship_ref_id: int | None = None
    label: str | None = None
    documentation: str | None = None
    source_attachment: PointIn | None = None
    target_attachment: PointIn | None = None
    view_ref_id: int | None = None
    sort_order: int | None = None
    style: StyleIn | None = None
    bendpoints: list[BendpointIn] | None = None


class ConnectionList(PagedResponse[ConnectionRead]):
    pass
