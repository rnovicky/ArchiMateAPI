from app.schemas.common import AppBaseModel


class ElementStats(AppBaseModel):
    total: int = 0
    # Only types that occur. Keys are ElementType values.
    by_type: dict[str, int] = {}
    # Every layer of app/services/layers.py, also those with a count of 0.
    by_layer: dict[str, int] = {}


class RelationshipStats(AppBaseModel):
    total: int = 0
    # Only types that occur. Keys are RelationshipType values.
    by_type: dict[str, int] = {}
    # Relationships whose source or target is another relationship.
    on_relationships: int = 0


class ViewStats(AppBaseModel):
    total: int = 0
    nodes: int = 0
    connections: int = 0
    # Nodes and connections that link to a view; the total of GET …/view-links.
    drill_down_links: int = 0
    # BL-56 (3.15.0): of the total, the created views (the rest are the source's)
    created: int = 0


class OrganizationStats(AppBaseModel):
    # Items that reference nothing.
    folders: int = 0
    # Items that reference an element, a relationship or a view.
    items: int = 0


class PropertyValueStats(AppBaseModel):
    total: int = 0
    # Keys: model, element, relationship, view. All four are always present.
    by_owner: dict[str, int] = {}


class ModelStats(AppBaseModel):
    """Response for GET …/stats."""

    model_id: int
    revision: int = 0
    elements: ElementStats
    relationships: RelationshipStats
    views: ViewStats
    organizations: OrganizationStats
    property_definitions: int = 0
    property_values: PropertyValueStats
