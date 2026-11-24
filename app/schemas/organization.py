from app.schemas.common import AppBaseModel, Versioned


class OrganizationRead(Versioned):
    id: int
    model_id: int
    parent_id: int | None = None
    xmi_identifier: str | None = None
    label: str | None = None
    documentation: str | None = None
    sort_order: int = 0
    ref_element_id: int | None = None
    ref_relationship_id: int | None = None
    ref_view_id: int | None = None
    # Nested children — populated by GET /organizations (full tree)
    # and GET /organizations/{orgId} (direct children only).
    children: list["OrganizationRead"] = []


# Required so Pydantic resolves the self-referential annotation above.
OrganizationRead.model_rebuild()


class OrganizationCreate(AppBaseModel):
    """
    Creates either a folder (label set, ref_* null) or a leaf reference
    (exactly one of ref_element_id / ref_relationship_id / ref_view_id set,
    label null).
    """

    parent_id: int | None = None
    xmi_identifier: str | None = None
    label: str | None = None
    documentation: str | None = None
    sort_order: int = 0
    ref_element_id: int | None = None
    ref_relationship_id: int | None = None
    ref_view_id: int | None = None


class OrganizationUpdate(AppBaseModel):
    """All fields optional — supply only those that should change."""

    parent_id: int | None = None
    xmi_identifier: str | None = None
    label: str | None = None
    documentation: str | None = None
    sort_order: int | None = None
    ref_element_id: int | None = None
    ref_relationship_id: int | None = None
    ref_view_id: int | None = None
