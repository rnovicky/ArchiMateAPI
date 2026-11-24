from app.schemas.common import AppBaseModel, Versioned
from app.schemas.enums import DataType


class PropertyDefinitionRead(Versioned):
    id: int
    model_id: int
    xmi_identifier: str
    name: str
    data_type: DataType


class PropertyDefinitionCreate(AppBaseModel):
    xmi_identifier: str
    name: str
    data_type: DataType


class PropertyDefinitionUpdate(AppBaseModel):
    """All fields optional — supply only those that should change."""

    xmi_identifier: str | None = None
    name: str | None = None
    data_type: DataType | None = None
