"""
Node schemas. NodeRead is deliberately NOT built via a model_validator that
auto-converts an ORM object — style assembly (flat columns -> nested Style)
and the recursive `children` tree both require explicit construction, done
by the views router (mirrors the pattern already used for organizations.py).
"""

from pydantic import Field

from app.schemas.common import AppBaseModel, Versioned
from app.schemas.enums import NodeType
from app.schemas.style import Style, StyleIn


class NodeRead(Versioned):
    id: int
    model_id: int
    view_id: int
    parent_node_id: int | None = None
    xmi_identifier: str
    type: NodeType
    x: int
    y: int
    w: int
    h: int
    element_ref_id: int | None = None
    concept_ref_element_id: int | None = None
    concept_ref_relationship_id: int | None = None
    xpath_part: str | None = None
    label: str | None = None
    documentation: str | None = None
    view_ref_id: int | None = None
    sort_order: int = 0
    style: Style | None = None
    # Nested child nodes — populated by GET .../nodes (full tree) and
    # GET .../nodes/{nodeId} (direct children only).
    children: list["NodeRead"] = []


# Required so Pydantic resolves the self-referential annotation above.
NodeRead.model_rebuild()


class NodeCreate(AppBaseModel):
    parent_node_id: int | None = None
    xmi_identifier: str
    type: NodeType
    # The XSD's ranges (BL-2): x and y nonNegativeInteger, w and h positiveInteger
    x: int = Field(ge=0)
    y: int = Field(ge=0)
    w: int = Field(ge=1)
    h: int = Field(ge=1)
    element_ref_id: int | None = None
    concept_ref_element_id: int | None = None
    concept_ref_relationship_id: int | None = None
    xpath_part: str | None = None
    label: str | None = None
    documentation: str | None = None
    view_ref_id: int | None = None
    sort_order: int = 0
    style: StyleIn | None = None


class NodeUpdate(AppBaseModel):
    """All fields optional — supply only those that should change."""

    parent_node_id: int | None = None
    xmi_identifier: str | None = None
    type: NodeType | None = None
    x: int | None = Field(None, ge=0)
    y: int | None = Field(None, ge=0)
    w: int | None = Field(None, ge=1)
    h: int | None = Field(None, ge=1)
    element_ref_id: int | None = None
    concept_ref_element_id: int | None = None
    concept_ref_relationship_id: int | None = None
    xpath_part: str | None = None
    label: str | None = None
    documentation: str | None = None
    view_ref_id: int | None = None
    sort_order: int | None = None
    style: StyleIn | None = None
