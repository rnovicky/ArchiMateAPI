"""
BL-13: changes to a model's content in one request, in one transaction
(POST /models/{id}/changes). An operation names an existing item by its id,
or one created by an earlier operation of the same request by the `ref` that
operation gave it.
"""

from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import Field, model_validator

from app.schemas.common import AppBaseModel
from app.schemas.enums import AccessType, ElementType, RelationshipType
from app.schemas.view import ViewContentIn

# Most operations in one request.
MAX_OPERATIONS = 1000

Ref = Annotated[str, Field(min_length=1, max_length=100, description="A name for the item, for later operations")]

EXPECTED_VERSION = (
    "MU-7 (3.12.0): the `version` of the item (for a property or a filing: of its owner) as the client read it. "
    "Compared before any operation runs; another answers 412 with the item as it is now and changes nothing")


class Item(AppBaseModel):
    """An existing item (`id`) or one made earlier in the request (`ref`)."""

    id: int | None = None
    ref: str | None = None

    @model_validator(mode="after")
    def _one(self):
        if (self.id is None) == (self.ref is None):
            raise ValueError("give exactly one of id and ref")
        return self


class Owner(Item):
    """An element, relationship or view as the owner of a property or as an item of a folder."""

    kind: Literal["element", "relationship", "view"] = "element"


class End(AppBaseModel):
    """A relationship's source or target: an element or a relationship, by id or ref."""

    element_id: int | None = None
    element_ref: str | None = None
    relationship_id: int | None = None
    relationship_ref: str | None = None

    @model_validator(mode="after")
    def _one(self):
        given = [v for v in (self.element_id, self.element_ref, self.relationship_id, self.relationship_ref) if v is not None]
        if len(given) != 1:
            raise ValueError("give exactly one of elementId, elementRef, relationshipId and relationshipRef")
        return self


class CreateElement(AppBaseModel):
    op: Literal["createElement"]
    ref: Ref | None = None
    xmi_identifier: str | None = Field(None, description="Default: a new one like Archi's (id- and a UUID)")
    type: ElementType
    name: str | None = None
    documentation: str | None = None
    folder_id: int | None = Field(None, description="The folder to file it in; default: none")
    folder_ref: str | None = Field(None, description="Instead of folderId: a folder made by an earlier operation (3.10.0)")
    properties: dict[str, str] = Field(default={}, description="Property values: {name: value}")


class UpdateElement(AppBaseModel):
    """Only the fields given change; null clears name or documentation."""

    op: Literal["updateElement"]
    element: Item
    expected_version: str | None = Field(None, description=EXPECTED_VERSION)
    xmi_identifier: str | None = None
    type: ElementType | None = None
    name: str | None = None
    documentation: str | None = None


class DeleteElement(AppBaseModel):
    op: Literal["deleteElement"]
    element: Item
    expected_version: str | None = Field(None, description=EXPECTED_VERSION)
    cascade: bool = Field(False, description="Also when it has relationships or is shown in views; they go with it")


class CreateRelationship(AppBaseModel):
    op: Literal["createRelationship"]
    ref: Ref | None = None
    xmi_identifier: str | None = Field(None, description="Default: a new one like Archi's (id- and a UUID)")
    type: RelationshipType
    source: End
    target: End
    name: str | None = None
    documentation: str | None = None
    access_type: AccessType | None = None
    influence_modifier: str | None = None
    is_directed: bool | None = None
    folder_id: int | None = Field(None, description="The folder to file it in; default: none")
    folder_ref: str | None = Field(None, description="Instead of folderId: a folder made by an earlier operation (3.10.0)")
    properties: dict[str, str] = Field(default={}, description="Property values: {name: value}")


class UpdateRelationship(AppBaseModel):
    """Only the fields given change; null clears name, documentation and the attributes."""

    op: Literal["updateRelationship"]
    relationship: Item
    expected_version: str | None = Field(None, description=EXPECTED_VERSION)
    xmi_identifier: str | None = None
    type: RelationshipType | None = None
    source: End | None = None
    target: End | None = None
    name: str | None = None
    documentation: str | None = None
    access_type: AccessType | None = None
    influence_modifier: str | None = None
    is_directed: bool | None = None


class DeleteRelationship(AppBaseModel):
    op: Literal["deleteRelationship"]
    relationship: Item
    expected_version: str | None = Field(None, description=EXPECTED_VERSION)


class SetProperty(AppBaseModel):
    """A value of a property; a name the model does not know yet makes a new property definition (string)."""

    op: Literal["setProperty"]
    owner: Owner
    expected_version: str | None = Field(None, description=EXPECTED_VERSION)
    name: str = Field(min_length=1)
    value: str
    lang: str | None = None


class RemoveProperty(AppBaseModel):
    op: Literal["removeProperty"]
    owner: Owner
    expected_version: str | None = Field(None, description=EXPECTED_VERSION)
    name: str = Field(min_length=1)
    lang: str | None = Field(None, description="Only the value in this language; default: every value")


class FileItem(AppBaseModel):
    """File an item in a folder; it leaves the folders it was filed in."""

    op: Literal["fileItem"]
    item: Owner
    expected_version: str | None = Field(None, description=EXPECTED_VERSION)
    folder_id: int | None = None
    folder_ref: str | None = Field(None, description="Instead of folderId: a folder made by an earlier operation (3.10.0)")

    @model_validator(mode="after")
    def _one(self):
        if (self.folder_id is None) == (self.folder_ref is None):
            raise ValueError("give exactly one of folderId and folderRef")
        return self


class CreateFolder(AppBaseModel):
    """BL-52 (3.10.0): a folder, below `parent` or at the top level."""

    op: Literal["createFolder"]
    ref: Ref | None = None
    label: str = Field(min_length=1)
    documentation: str | None = None
    parent: Item | None = Field(None, description="The folder to make it in; default: the top level")
    xmi_identifier: str | None = Field(None, description="Default: a new one like Archi's (id- and a UUID)")
    sort_order: int | None = Field(None, description="Default: after the parent's other entries")


class UpdateFolder(AppBaseModel):
    """Only the fields given change; `"parent": null` moves it to the top level."""

    op: Literal["updateFolder"]
    folder: Item
    expected_version: str | None = Field(None, description=EXPECTED_VERSION)
    label: str | None = Field(None, min_length=1)
    documentation: str | None = None
    parent: Item | None = None
    sort_order: int | None = None


class DeleteFolder(AppBaseModel):
    """Only an empty folder, unless `moveContentsTo` names where its entries go; never deletes what is filed."""

    op: Literal["deleteFolder"]
    folder: Item
    expected_version: str | None = Field(None, description=EXPECTED_VERSION)
    move_contents_to: Item | None = None


class CreateView(AppBaseModel):
    """BL-56 (3.15.0): a created view, with its content if given (as `POST …/views`)."""

    op: Literal["createView"]
    ref: Ref | None = None
    xmi_identifier: str | None = Field(None, description="Default: a new one like Archi's (id- and a UUID)")
    name: str = Field(min_length=1)
    documentation: str | None = None
    viewpoint: str | None = None
    based_on: str | None = Field(None, description="The XMI identifier of the source view it copies")
    content: ViewContentIn | None = None
    recipe: str | None = Field(None, description="3.22.0: a recipe: the parameters of an ArchiMate Browser link to a generated diagram (d= and f=, p=, n=, lo=, m=; without model= and the selection), stored instead of a drawing. See CREATED_VIEWS.md, Recipes")
    properties: dict[str, str] = Field(default={}, description="Property values: {name: value}")


class UpdateView(AppBaseModel):
    """BL-56: a created view's name, documentation or viewpoint; only the fields given change."""

    op: Literal["updateView"]
    view: Item
    expected_version: str | None = Field(None, description=EXPECTED_VERSION)
    name: str | None = Field(None, min_length=1)
    documentation: str | None = None
    viewpoint: str | None = None
    recipe: str | None = Field(None, description="3.22.0: the new recipe of a recipe")


class DeleteView(AppBaseModel):
    """BL-56: a created view; a source view answers 409."""

    op: Literal["deleteView"]
    view: Item
    expected_version: str | None = Field(None, description=EXPECTED_VERSION)


Operation = Annotated[
    Union[CreateElement, UpdateElement, DeleteElement, CreateRelationship, UpdateRelationship, DeleteRelationship,
          SetProperty, RemoveProperty, FileItem, CreateFolder, UpdateFolder, DeleteFolder,
          CreateView, UpdateView, DeleteView],
    Field(discriminator="op"),
]


class ChangesRequest(AppBaseModel):
    operations: list[Operation] = Field(min_length=1, max_length=MAX_OPERATIONS)
    expected_revision: int | None = Field(
        None, ge=0, description="Apply only to this revision of the model; another answers 412 and changes nothing")
