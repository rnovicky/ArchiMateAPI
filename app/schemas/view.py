import datetime
from typing import Any, Literal

from pydantic import Field

from app.schemas.common import AppBaseModel, PagedResponse, Versioned
from app.schemas.connection import BendpointIn
from app.schemas.enums import ConnectionType, NodeType
from app.schemas.property_value import PropertyValueRead
from app.schemas.style import PointIn, StyleIn

ORIGIN_DESCRIPTION = (
    "BL-56 (3.15.0): `source` for a view of the model's source (an import, a replace, the update of a linked "
    "model), which no client changes; `created` for one made through the API (CREATED_VIEWS.md)")


class ViewRead(Versioned):
    id: int
    model_id: int
    xmi_identifier: str
    type: str = "Diagram"
    name: str
    documentation: str | None = None
    viewpoint: str | None = None
    # Raw XMI identifier string of a <viewpoint> definition; the full
    # <viewpoints> catalog is not modeled (see xmi_basic_db_description.md §4).
    viewpoint_ref: str | None = None
    sort_order: int = 0
    origin: Literal["source", "created"] = Field("source", description=ORIGIN_DESCRIPTION)
    # A created view (BL-56): the source view it was copied from, by XMI identifier
    based_on: str | None = None
    # A created view: what the last update from the source took out of it (kind, xmiIdentifier, type, name, reason, time)
    lost: list[dict[str, Any]] | None = None
    created_by: str | None = None
    created_at: datetime.datetime | None = None
    # A created view: how often its content was saved, so that its version changes with it
    content_revision: int | None = None
    recipe: str | None = Field(None, description="3.22.0: a recipe: the parameters of an ArchiMate Browser link to a generated diagram (d= and f=, p=, n=, lo=, m=; without model= and the selection), stored instead of a drawing. See CREATED_VIEWS.md, Recipes")
    script: str | None = Field(None, description="3.24.0: a recipe made by a recipe script: the script's name (RECIPE_SCRIPTS.md)")
    script_key: str | None = Field(None, description="3.24.0: which diagram of its script the recipe is: the name template, and for `for each` a unit separator (U+001F) and the element's link token")
    # ORM attribute: property_values -> JSON field: properties.
    properties: list[PropertyValueRead] = Field(default=[], validation_alias="property_values")


# ------------------------------------------------------------------ the content of a created view (BL-56)

class ContentNode(AppBaseModel):
    """A node of a created view as a client sends it; `parentRef` nests it in an earlier node of the list."""

    ref: str = Field(min_length=1, max_length=100, description="A name for the node within the request")
    parent_ref: str | None = Field(None, description="The `ref` of the node it is drawn in; that node comes earlier in the list")
    xmi_identifier: str | None = Field(None, description="Default: a new one like Archi's (id- and a UUID)")
    type: NodeType = NodeType.Element
    x: int = Field(ge=0)
    y: int = Field(ge=0)
    w: int = Field(ge=1)
    h: int = Field(ge=1)
    element_id: int | None = Field(None, description="The element it shows; required for `Element`, not given otherwise")
    label: str | None = Field(None, description="The text of a note (`Label`) or the title of a group (`Container`)")
    documentation: str | None = None
    view_id: int | None = Field(None, description="The view it opens (a drill-down link)")
    style: StyleIn | None = None


class ContentConnection(AppBaseModel):
    """
    A connection of a created view. Its ends are nodes or earlier connections of the list, by `ref`; for a
    relationship they must show the relationship's own source and target.
    """

    ref: str | None = Field(None, min_length=1, max_length=100,
                            description="A name for the connection, for connections that end on it")
    xmi_identifier: str | None = Field(None, description="Default: a new one like Archi's (id- and a UUID)")
    type: ConnectionType = ConnectionType.Relationship
    relationship_id: int | None = Field(None, description="The relationship it draws; required unless `Line`")
    source_ref: str
    target_ref: str
    label: str | None = None
    documentation: str | None = None
    source_attachment: PointIn | None = None
    target_attachment: PointIn | None = None
    style: StyleIn | None = None
    bendpoints: list[BendpointIn] = []


class ViewContentIn(AppBaseModel):
    """What a created view shows, with positions (BL-56): `POST …/views` with `content`, `PUT …/views/{id}/content`."""

    nodes: list[ContentNode] = Field(default=[], max_length=5000)
    connections: list[ContentConnection] = Field(default=[], max_length=10000)


class ViewCreate(AppBaseModel):
    xmi_identifier: str | None = Field(None, description="Default (3.15.0): a new one like Archi's (id- and a UUID)")
    type: str = "Diagram"
    name: str
    documentation: str | None = None
    viewpoint: str | None = None
    viewpoint_ref: str | None = None
    sort_order: int = 0
    based_on: str | None = Field(None, description="BL-56: the XMI identifier of the source view this one copies")
    content: ViewContentIn | None = Field(
        None, description="BL-56: the nodes and connections, written with the view in one transaction")
    recipe: str | None = Field(None, description="3.22.0: a recipe: the parameters of an ArchiMate Browser link to a generated diagram (d= and f=, p=, n=, lo=, m=; without model= and the selection), stored instead of a drawing. See CREATED_VIEWS.md, Recipes")


class ViewUpdate(AppBaseModel):
    """All fields optional — supply only those that should change."""

    xmi_identifier: str | None = None
    type: str | None = None
    name: str | None = None
    documentation: str | None = None
    viewpoint: str | None = None
    viewpoint_ref: str | None = None
    sort_order: int | None = None
    recipe: str | None = Field(None, description="3.22.0: the new recipe of a recipe (a view made with one)")


class ViewList(PagedResponse[ViewRead]):
    pass


class ViewSummary(AppBaseModel):
    """A view without its documentation and property values."""

    id: int
    xmi_identifier: str
    name: str
    type: str = "Diagram"
    viewpoint: str | None = None


# ------------------------------------------------------------------ usage (API-4)

class ElementViewUsage(AppBaseModel):
    """One view that shows an element, and where in the view."""

    view: ViewSummary
    # Nodes that draw the element.
    node_ids: list[int] = []
    # Label nodes whose conceptRef is the element.
    label_node_ids: list[int] = []


class RelationshipViewUsage(AppBaseModel):
    """One view that shows a relationship, and where in the view."""

    view: ViewSummary
    # Connections that draw the relationship.
    connection_ids: list[int] = []
    # Label nodes whose conceptRef is the relationship.
    label_node_ids: list[int] = []


class ElementViewUsageList(PagedResponse[ElementViewUsage]):
    pass


class RelationshipViewUsageList(PagedResponse[RelationshipViewUsage]):
    pass


# ------------------------------------------------------------------ links (API-10)

class OutgoingViewLink(AppBaseModel):
    target_view_id: int
    target_view_name: str
    # Exactly one of the two is set: the node or the connection that carries the link.
    via_node_id: int | None = None
    via_connection_id: int | None = None
    label: str | None = None
    # Set when the linking node draws an element.
    element_ref_id: int | None = None


class IncomingViewLink(AppBaseModel):
    source_view_id: int
    source_view_name: str
    via_node_id: int | None = None
    via_connection_id: int | None = None
    label: str | None = None
    element_ref_id: int | None = None


class ViewLinks(AppBaseModel):
    """Response for GET …/views/{id}/links."""

    view_id: int
    outgoing: list[OutgoingViewLink] = []
    incoming: list[IncomingViewLink] = []


class ViewLink(AppBaseModel):
    """One drill-down link of the model-wide index (GET …/view-links)."""

    from_view_id: int
    to_view_id: int
    via_node_id: int | None = None
    via_connection_id: int | None = None
    label: str | None = None


class ViewLinkList(PagedResponse[ViewLink]):
    pass
