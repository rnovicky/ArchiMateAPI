"""
Public re-exports for all application schemas.
Import from here rather than from individual sub-modules.
"""

from app.schemas.enums import (
    AccessType,
    ConnectionType,
    DataType,
    ElementType,
    NodeType,
    RelationshipType,
)
from app.schemas.common import AppBaseModel, ErrorSchema, PagedResponse
from app.schemas.style import Font, Point, RGBColor, Style
from app.schemas.property_value import PropertyValueCreate, PropertyValueRead, PropertyValueUpdate
from app.schemas.property_definition import (
    PropertyDefinitionCreate,
    PropertyDefinitionRead,
    PropertyDefinitionUpdate,
)
from app.schemas.model import ImportResult, ModelCreate, ModelList, ModelRead, ModelUpdate
from app.schemas.model_metadata import (
    ModelMetadataCreate,
    ModelMetadataRead,
    ModelMetadataUpdate,
)
from app.schemas.element import ElementCreate, ElementList, ElementRead, ElementUpdate
from app.schemas.relationship import (
    RelationshipCreate,
    RelationshipList,
    RelationshipRead,
    RelationshipUpdate,
)
from app.schemas.organization import OrganizationCreate, OrganizationRead, OrganizationUpdate
from app.schemas.view import (
    ElementViewUsage,
    ElementViewUsageList,
    IncomingViewLink,
    OutgoingViewLink,
    RelationshipViewUsage,
    RelationshipViewUsageList,
    ViewCreate,
    ViewLink,
    ViewLinkList,
    ViewLinks,
    ViewList,
    ViewRead,
    ViewSummary,
    ViewUpdate,
)
from app.schemas.node import NodeCreate, NodeRead, NodeUpdate
from app.schemas.connection import (
    BendpointSchema,
    ConnectionCreate,
    ConnectionList,
    ConnectionRead,
    ConnectionUpdate,
)
from app.schemas.search import NeighbourEntry, NeighboursResponse
from app.schemas.stats import ModelStats
from app.schemas.view_content import ViewContent

__all__ = [
    # Enums
    "AccessType", "ConnectionType", "DataType", "ElementType", "NodeType", "RelationshipType",
    # Common
    "AppBaseModel", "ErrorSchema", "PagedResponse",
    # Style
    "Font", "Point", "RGBColor", "Style",
    # Property values
    "PropertyValueCreate", "PropertyValueRead", "PropertyValueUpdate",
    # Property definitions
    "PropertyDefinitionCreate", "PropertyDefinitionRead", "PropertyDefinitionUpdate",
    # Models
    "ImportResult", "ModelCreate", "ModelList", "ModelRead", "ModelUpdate",
    # Model metadata
    "ModelMetadataCreate", "ModelMetadataRead", "ModelMetadataUpdate",
    # Elements
    "ElementCreate", "ElementList", "ElementRead", "ElementUpdate",
    # Relationships
    "RelationshipCreate", "RelationshipList", "RelationshipRead", "RelationshipUpdate",
    # Organizations
    "OrganizationCreate", "OrganizationRead", "OrganizationUpdate",
    # Views
    "ViewCreate", "ViewList", "ViewRead", "ViewSummary", "ViewUpdate", "ViewContent",
    # Where an element or a relationship is shown
    "ElementViewUsage", "ElementViewUsageList", "RelationshipViewUsage", "RelationshipViewUsageList",
    # Links between views
    "IncomingViewLink", "OutgoingViewLink", "ViewLink", "ViewLinkList", "ViewLinks",
    # Nodes
    "NodeCreate", "NodeRead", "NodeUpdate",
    # Connections
    "BendpointSchema", "ConnectionCreate", "ConnectionList", "ConnectionRead", "ConnectionUpdate",
    # Search / neighbours
    "NeighbourEntry", "NeighboursResponse",
    # Statistics
    "ModelStats",
]
