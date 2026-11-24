from app.schemas.common import AppBaseModel, Versioned


class ModelMetadataRead(Versioned):
    """
    One <schemaInfo> block from the model's optional <metadata> element.
    The XSD's inline (single-block) form is normalized to a single implicit
    row; an explicit <schemaInfo> wrapper (repeatable) becomes one row per
    block. Vocabulary content (e.g. Dublin Core) is stored as raw XML in
    `content` since it may come from any external namespace.
    """

    id: int
    model_id: int
    schema_name: str | None = None
    schema_version: str | None = None
    content: str
    sort_order: int = 0


class ModelMetadataCreate(AppBaseModel):
    schema_name: str | None = None
    schema_version: str | None = None
    content: str
    sort_order: int = 0


class ModelMetadataUpdate(AppBaseModel):
    """All fields optional — supply only those that should change."""

    schema_name: str | None = None
    schema_version: str | None = None
    content: str | None = None
    sort_order: int | None = None
