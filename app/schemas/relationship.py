from pydantic import Field

from app.schemas.common import AppBaseModel, PagedResponse, Versioned
from app.schemas.enums import AccessType, RelationshipType
from app.schemas.property_value import PropertyValueRead


class RelationshipRead(Versioned):
    id: int
    model_id: int
    xmi_identifier: str
    type: RelationshipType
    # Exactly one of sourceElementId / sourceRelationshipId is non-null, and
    # likewise for the target pair — the XSD's source/target attributes are
    # plain xs:IDREF, so a relationship may point to another relationship
    # (not just an element) as its source or target.
    source_element_id: int | None = None
    source_relationship_id: int | None = None
    target_element_id: int | None = None
    target_relationship_id: int | None = None
    name: str | None = None
    documentation: str | None = None
    # Type-specific optional attributes
    access_type: AccessType | None = None
    influence_modifier: str | None = None
    is_directed: bool | None = None
    # Property values (ORM attr: property_values → JSON field: properties)
    properties: list[PropertyValueRead] = Field(default=[], validation_alias="property_values")


class RelationshipCreate(AppBaseModel):
    xmi_identifier: str
    type: RelationshipType
    source_element_id: int | None = None
    source_relationship_id: int | None = None
    target_element_id: int | None = None
    target_relationship_id: int | None = None
    name: str | None = None
    documentation: str | None = None
    access_type: AccessType | None = None
    influence_modifier: str | None = None
    is_directed: bool | None = None


class RelationshipUpdate(AppBaseModel):
    """All fields optional — supply only those that should change."""

    xmi_identifier: str | None = None
    type: RelationshipType | None = None
    source_element_id: int | None = None
    source_relationship_id: int | None = None
    target_element_id: int | None = None
    target_relationship_id: int | None = None
    name: str | None = None
    documentation: str | None = None
    access_type: AccessType | None = None
    influence_modifier: str | None = None
    is_directed: bool | None = None


class RelationshipList(PagedResponse[RelationshipRead]):
    pass
