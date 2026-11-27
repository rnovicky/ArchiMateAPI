# Import all ORM models here so that Base.metadata is fully populated
# before Alembic or SQLAlchemy creates/checks tables.

from app.models.base import Base  # noqa: F401
from app.models.archimate_model import ArchimateModel  # noqa: F401
from app.models.element import Element  # noqa: F401
from app.models.relationship import Relationship  # noqa: F401
from app.models.property_definition import PropertyDefinition  # noqa: F401
from app.models.property_value import PropertyValue  # noqa: F401
from app.models.organization import Organization  # noqa: F401
from app.models.model_metadata import ModelMetadata  # noqa: F401
from app.models.view import View  # noqa: F401
from app.models.node import Node  # noqa: F401
from app.models.connection import Connection  # noqa: F401
from app.models.bendpoint import Bendpoint  # noqa: F401
from app.models.model_link import ModelLink  # noqa: F401
from app.models.user import ApiKey, User  # noqa: F401
from app.models.change_entry import ChangeEntry  # noqa: F401
from app.models.recipe_script import RecipeScript  # noqa: F401
from app.models import folding  # noqa: F401,E402  (BL-54: keeps the folded columns)

__all__ = [
    "Base",
    "ArchimateModel",
    "Element",
    "Relationship",
    "PropertyDefinition",
    "PropertyValue",
    "Organization",
    "ModelMetadata",
    "View",
    "Node",
    "Connection",
    "Bendpoint",
    "ModelLink",
    "User",
    "ApiKey",
    "ChangeEntry",
    "RecipeScript",
]
