from pydantic import Field

from app.schemas.common import AppBaseModel, PagedResponse, Versioned
from app.schemas.enums import ElementType
from app.schemas.property_value import PropertyValueRead


class ElementRead(Versioned):
    id: int
    model_id: int
    xmi_identifier: str
    type: ElementType
    # Nullable: Grouping, Location, AndJunction, OrJunction don't require
    # <name> per the XSD (see xmi-basic-description.md §2).
    name: str | None = None
    documentation: str | None = None
    # The ORM attribute is `property_values`; we expose it as `properties` in JSON.
    # validation_alias tells Pydantic where to read from on an ORM object;
    # the camelCase alias_generator leaves `properties` unchanged in JSON output.
    properties: list[PropertyValueRead] = Field(default=[], validation_alias="property_values")


class ElementCreate(AppBaseModel):
    xmi_identifier: str
    type: ElementType
    # Omit or set null only for Grouping, Location, AndJunction, or OrJunction.
    name: str | None = None
    documentation: str | None = None


class ElementUpdate(AppBaseModel):
    """All fields optional — supply only those that should change."""

    xmi_identifier: str | None = None
    type: ElementType | None = None
    name: str | None = None
    documentation: str | None = None


class ElementList(PagedResponse[ElementRead]):
    pass
