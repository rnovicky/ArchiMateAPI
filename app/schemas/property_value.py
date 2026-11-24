from typing import Any

from pydantic import model_validator

from app.schemas.common import AppBaseModel, Versioned


class PropertyValueRead(Versioned):
    """
    A property value attached to a model, element, relationship, or view.
    Exactly one of modelId / elementId / relationshipId / viewId will be non-null.

    A single <property> may contain multiple <value> entries (e.g. one per
    language); each becomes its own PropertyValueRead sharing the same
    propertyDefinitionId and owner, differentiated by `lang`.
    """

    id: int
    property_definition_id: int
    property_definition_name: str = ""
    value: str
    lang: str | None = None
    model_id: int | None = None
    element_id: int | None = None
    relationship_id: int | None = None
    view_id: int | None = None

    @model_validator(mode="before")
    @classmethod
    def _extract_propdef_name(cls, data: Any) -> Any:
        """
        When building from an ORM PropertyValue object, inline the property
        definition name so callers don't need an extra request.
        """
        if isinstance(data, dict):
            return data
        propdef_name = ""
        propdef = getattr(data, "property_definition", None)
        if propdef is not None:
            propdef_name = propdef.name
        return {
            "id": data.id,
            "property_definition_id": data.property_definition_id,
            "property_definition_name": propdef_name,
            "value": data.value,
            "lang": getattr(data, "lang", None),
            "model_id": getattr(data, "model_id", None),
            "element_id": getattr(data, "element_id", None),
            "relationship_id": getattr(data, "relationship_id", None),
            "view_id": getattr(data, "view_id", None),
        }


class PropertyValueCreate(AppBaseModel):
    """Body for POST …/properties — owner is inferred from the URL path."""

    property_definition_id: int
    value: str
    lang: str | None = None


class PropertyValueUpdate(AppBaseModel):
    """Body for PUT …/properties/{id} — value and lang can change."""

    value: str
    lang: str | None = None
