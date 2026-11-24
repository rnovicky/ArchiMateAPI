"""
Shared Pydantic base model, generic paginated response wrapper, and error schema.
"""

from typing import Generic, List, TypeVar

from pydantic import BaseModel, ConfigDict, computed_field
from pydantic.alias_generators import to_camel

T = TypeVar("T")


class AppBaseModel(BaseModel):
    """
    Base for all application schemas.

    - from_attributes=True   : allows building from SQLAlchemy ORM objects
    - alias_generator=to_camel: JSON field names are camelCase (e.g. xmiIdentifier)
    - populate_by_name=True  : also accepts snake_case names (useful in tests / internal code)
    """

    model_config = ConfigDict(
        from_attributes=True,
        alias_generator=to_camel,
        populate_by_name=True,
    )


class Versioned(AppBaseModel):
    """
    An item a client may change (MU-7, 3.12.0): `version` is a hash of its JSON, the item's ETag. A PUT or
    DELETE with `If-Match: <version>` is refused (412) when the item changed since (app/services/versions.py).
    """

    @computed_field(description="The item's version (its ETag): send it as If-Match to change or delete it safely")
    @property
    def version(self) -> str:
        from app.services.versions import digest

        return digest(self.model_dump(mode="json", exclude={"version", "children"}))


class PagedResponse(AppBaseModel, Generic[T]):
    """Generic wrapper for paginated list endpoints."""

    items: List[T]
    total: int
    limit: int
    offset: int


class ErrorSchema(AppBaseModel):
    """Standard error response body, aligned with the OAS Error schema."""

    code: str
    message: str
    details: List[str] | None = None
