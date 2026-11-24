import datetime
from typing import Literal

from pydantic import Field, field_validator

from app.schemas.common import AppBaseModel, PagedResponse


class ModelRead(AppBaseModel):
    id: int
    xmi_identifier: str
    version: str | None = None
    name: str
    documentation: str | None = None
    # Grows by one with every change to the model or its content.
    revision: int = 0
    # BL-58 (3.16.0): where the truth of the model lives: "file" (linked; updated from it, read-only) or "api"
    # (mastered here: made here, or imported and kept here); BROWSER_EDITING.md
    master: Literal["file", "api"] | None = None
    # An API-mastered model: the changes made through the API since its last import, which a replace would undo
    edited_since_import: int | None = None


class ImportItem(AppBaseModel):
    """BL-36 (3.10.0): a concept a replace added or removed. Views have no type."""

    xmi_identifier: str
    type: str | None = None
    name: str | None = None


class ImportChangedItem(ImportItem):
    """A concept kept by a replace but different: {field: {before, after}}. For `properties` only the names that
    differ, as {name: value}, a value in a language as "name (lang)"; ends of relationships by XMI identifier."""

    fields: dict[str, dict] = {}


class ImportChange(AppBaseModel):
    """What a replacing import changed in one kind of concept, by XMI identifier."""

    added: list[str] = []
    removed: list[str] = []
    kept: int = 0
    # BL-36 (3.10.0): the same with types and names, and what changed in the kept ones.
    added_items: list[ImportItem] = []
    removed_items: list[ImportItem] = []
    changed: list[ImportChangedItem] = []


class LostItem(AppBaseModel):
    """BL-56: an element or relationship an update from the source took out of a created view, and why."""

    kind: str
    xmi_identifier: str
    type: str | None = None
    name: str | None = None
    # gone: no longer in the source; ends changed: the relationship now joins others; end gone: what it joined went
    reason: str
    time: str | None = None


class CreatedViewAffected(AppBaseModel):
    id: int
    xmi_identifier: str
    name: str
    lost: list[LostItem] = []


class CreatedViewAdopted(AppBaseModel):
    """A created view the source now holds itself (same XMI identifier): the source's version took its place."""

    id: int
    xmi_identifier: str
    name: str


class CreatedViewsChange(AppBaseModel):
    """BL-56 (3.15.0): what an update from the source did to the created views."""

    kept: int = 0
    adopted: list[CreatedViewAdopted] = []
    affected: list[CreatedViewAffected] = []


class UndoneEntry(AppBaseModel):
    time: str
    user: str | None = None
    client: str | None = None
    op: str
    kind: str
    name: str | None = None


class Undoes(AppBaseModel):
    """BL-57 (3.16.0): the changes made through the API since the last import, which a replace undoes."""

    count: int
    users: list[str] = []
    clients: list[str] = []
    # When the last import or replace was; None for a model made through the API
    since: str | None = None
    # The newest of them
    last: list[UndoneEntry] = []


class ImportChanges(AppBaseModel):
    elements: ImportChange
    relationships: ImportChange
    # The source's views (BL-56: created views are in created_views)
    views: ImportChange
    created_views: CreatedViewsChange | None = None
    # BL-57 (3.16.0): the changes made through the API since the last import that the replace undoes (undid)
    undoes: Undoes | None = None


class ImportedModel(ModelRead):
    """The model of an import result. Its id is None only in a dry run of a file that would become a new model."""

    id: int | None


class ImportResult(AppBaseModel):
    """
    Response of the v2 import: the model, what the import left out, and, when
    it replaced an existing model, what changed (None for a new model). In a
    dry run, what the import would do; nothing is stored.
    """

    model: ImportedModel
    warnings: list[str] = []
    changes: ImportChanges | None = None
    dry_run: bool = False


class OpenLine(AppBaseModel):
    """A Line of a view without its source or target (or both)."""

    id: int
    xmi_identifier: str
    missing: list[str]
    view_id: int
    view_xmi_identifier: str
    view_name: str


class ExportCheck(AppBaseModel):
    """
    What an export would warn about. `openLines`: the lines without ends, which
    the XSD allows and Archi refuses; `omitted`: how many connections an export
    with `omitOpenLines=true` leaves out (those lines, and the connections that
    end on them).
    """

    open_lines: list[OpenLine] = []
    omitted: int = 0
    warnings: list[str] = []


class ModelLinkRead(AppBaseModel):
    """
    The link of a model to an .archimate or .xml file (BL-42, BL-47). Times are UTC.
    `nextCheckAt`: when the scheduler looks at the file again (None without an interval).
    """

    model_id: int
    path: str
    interval_minutes: int | None = None
    last_checked_at: datetime.datetime | None = None
    last_updated_at: datetime.datetime | None = None
    last_status: Literal["updated", "unchanged", "failed"] | None = None
    last_message: str | None = None
    next_check_at: datetime.datetime | None = None

    @field_validator("last_checked_at", "last_updated_at", "next_check_at")
    @classmethod
    def _utc(cls, value: datetime.datetime | None) -> datetime.datetime | None:
        return value.replace(tzinfo=datetime.UTC) if value is not None and value.tzinfo is None else value

    @classmethod
    def of(cls, link) -> "ModelLinkRead":
        due = None
        if link.interval_minutes is not None:
            due = (link.last_checked_at + datetime.timedelta(minutes=link.interval_minutes)
                   if link.last_checked_at is not None else None)
        return cls.model_validate({**{c.name: getattr(link, c.name) for c in link.__table__.columns}, "next_check_at": due})


class ModelLinkList(AppBaseModel):
    """Every model's link to a file, by model id."""

    items: list[ModelLinkRead] = []


class LinkFolder(AppBaseModel):
    """A folder in the picker of files to link (3.20.0): its name and absolute path on the server."""

    name: str
    path: str


class LinkFile(AppBaseModel):
    """A file that can be linked (3.20.0). `linkedTo`: the model already linked to it, if any. Times are UTC."""

    name: str
    path: str
    size: int
    modified: datetime.datetime
    linked_to: int | None = None


class LinkFiles(AppBaseModel):
    """
    One folder of the picker of files to link (3.20.0). Without `folder`: the
    allowed folders themselves (`folder` and `parent` None). `parent`: the folder
    above, None when that is outside the allowed folders. At most 1000 entries;
    `truncated` says when there were more.
    """

    folder: str | None = None
    parent: str | None = None
    folders: list[LinkFolder] = []
    files: list[LinkFile] = []
    truncated: bool = False


class LinkRequest(AppBaseModel):
    """Which file to link, and how often to update from it (minutes; None: by hand only)."""

    path: str = Field(min_length=1, max_length=1000)
    interval_minutes: int | None = Field(None, ge=1, le=10080)


class LinkResult(AppBaseModel):
    """
    What linking or updating did: `imported` (a new model), `updated` (the
    model's content replaced from the file) or `unchanged` (the file is the one
    of the last update; nothing done).
    """

    status: Literal["imported", "updated", "unchanged"]
    model: ModelRead
    link: ModelLinkRead
    warnings: list[str] = []
    changes: ImportChanges | None = None


class ModelCreate(AppBaseModel):
    xmi_identifier: str
    version: str | None = None
    name: str
    documentation: str | None = None


class ModelUpdate(AppBaseModel):
    """All fields optional — supply only those that should change."""

    xmi_identifier: str | None = None
    version: str | None = None
    name: str | None = None
    documentation: str | None = None


class ModelList(PagedResponse[ModelRead]):
    pass
