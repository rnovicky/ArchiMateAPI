"""
BL-13: changes to a model's content in one transaction (POST /models/{id}/changes).

The operations run in order; each sees what the ones before it did. The first
that fails rolls the whole request back, and the error names it ("Operation 3
(createRelationship): …"). An item made by an operation can be named by later
ones with the `ref` it was given. The same rules as the single endpoints
apply: the relationships ArchiMate allows (RELATIONSHIP_RULES, BL-51) and the
uniqueness of XMI identifiers; a relationship kept by RELATIONSHIP_RULES=lenient
is reported in `warnings`. Since 3.10.0 (BL-52) folders are made, changed and
deleted too, and items are filed in a folder made earlier (`folderRef`). Since
3.15.0 (BL-56) created views are made, changed and deleted; a source view is
not changed (409), and a linked model takes only the operations on created
views.
"""

from __future__ import annotations

import uuid
from typing import Callable, Optional

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.auth import linked_conflict
from app.models.archimate_model import ArchimateModel
from app.models.element import Element
from app.models.model_link import ModelLink
from app.models.node import Node
from app.models.organization import Organization
from app.models.property_definition import PropertyDefinition
from app.models.property_value import PropertyValue
from app.models.relationship import Relationship
from app.models.view import View
from app.routers._utils import bump_revision, end_type
from app.schemas.changes import (
    ChangesRequest, CreateElement, CreateFolder, CreateRelationship, CreateView, DeleteElement, DeleteFolder,
    DeleteRelationship, DeleteView, End, FileItem, Item, RemoveProperty, SetProperty, UpdateElement, UpdateFolder,
    UpdateRelationship, UpdateView,
)
from app.services import created_views, rules, versions

_ORM = {"element": Element, "relationship": Relationship, "view": View}
_OWNER_COLUMN = {"element": "element_id", "relationship": "relationship_id", "view": "view_id"}
_REF_COLUMN = {"element": "ref_element_id", "relationship": "ref_relationship_id", "view": "ref_view_id"}


def new_identifier() -> str:
    """An XMI identifier like the ones Archi makes."""
    return f"id-{uuid.uuid4().hex}"


def _value(v):
    return getattr(v, "value", v)


class _Batch:
    def __init__(self, db: Session, model_id: int):
        self.db = db
        self.model_id = model_id
        self.refs: dict[str, tuple[str, int]] = {}  # ref -> (kind, id)
        self.warnings: list[str] = []

    # ------------------------------------------------------------ looking things up

    def _get(self, kind: str, item_id: int):
        if kind == "folder":
            return self.folder(item_id)
        obj = self.db.get(_ORM[kind], item_id)
        if obj is None or obj.model_id != self.model_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"The model has no {kind} {item_id}.")
        return obj

    def item(self, kind: str, ref: Item):
        if ref.ref is not None:
            found = self.refs.get(ref.ref)
            if found is None:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                    f"No earlier operation made an item with ref '{ref.ref}'.")
            if found[0] != kind:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"'{ref.ref}' is a {found[0]}, not a {kind}.")
            return self._get(kind, found[1])
        return self._get(kind, ref.id)

    def end(self, e: End) -> tuple[int | None, int | None]:
        """(element id, relationship id) of a relationship's end."""
        if e.element_id is not None or e.element_ref is not None:
            return self.item("element", Item(id=e.element_id, ref=e.element_ref)).id, None
        return None, self.item("relationship", Item(id=e.relationship_id, ref=e.relationship_ref)).id

    def folder(self, folder_id: int) -> Organization:
        f = self.db.get(Organization, folder_id)
        if f is None or f.model_id != self.model_id or any(getattr(f, c) is not None for c in _REF_COLUMN.values()):
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"The model has no folder {folder_id}.")
        return f

    def folder_of(self, folder_id: int | None, folder_ref: str | None) -> Organization | None:
        """The folder given by id or by the ref of an earlier createFolder; None without either."""
        if folder_id is not None and folder_ref is not None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Give folderId or folderRef, not both.")
        if folder_ref is not None:
            return self.item("folder", Item(ref=folder_ref))
        return self.folder(folder_id) if folder_id is not None else None

    def keep(self, ref: str | None, kind: str, item_id: int) -> None:
        if ref is None:
            return
        if ref in self.refs:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"The ref '{ref}' is given twice.")
        self.refs[ref] = (kind, item_id)

    # ------------------------------------------------------------ shared steps

    def file(self, kind: str, item_id: int, folder: Organization) -> None:
        column = getattr(Organization, _REF_COLUMN[kind])
        for leaf in self.db.query(Organization).filter(Organization.model_id == self.model_id, column == item_id):
            self.db.delete(leaf)
        self.db.flush()
        self.db.add(Organization(model_id=self.model_id, parent_id=folder.id, sort_order=self.next_order(folder.id),
                                 **{_REF_COLUMN[kind]: item_id}))

    def next_order(self, parent_id: int | None) -> int:
        place = Organization.parent_id == parent_id if parent_id is not None else Organization.parent_id.is_(None)
        last = self.db.execute(select(func.max(Organization.sort_order)).where(
            Organization.model_id == self.model_id, place)).scalar()
        return (last if last is not None else -1) + 1

    def set_property(self, kind: str, item_id: int, name: str, value: str, lang: str | None) -> str | None:
        definition = self.db.query(PropertyDefinition).filter(
            PropertyDefinition.model_id == self.model_id, PropertyDefinition.name == name).first()
        if definition is None:
            definition = PropertyDefinition(model_id=self.model_id, xmi_identifier=f"propid-{uuid.uuid4().hex}",
                                            name=name, data_type="string")
            self.db.add(definition)
            self.db.flush()
        owner = getattr(PropertyValue, _OWNER_COLUMN[kind])
        for existing in self.db.query(PropertyValue).filter(PropertyValue.property_definition_id == definition.id, owner == item_id):
            if (existing.lang or None) == (lang or None):
                previous, existing.value = existing.value, value
                return previous
        self.db.add(PropertyValue(property_definition_id=definition.id, value=value, lang=lang or None,
                                  **{_OWNER_COLUMN[kind]: item_id}))
        return None

    def check_relationship(self, rel_type: str, source: tuple, target: tuple, label: str | None, what: str) -> None:
        s = end_type(self.db, self.model_id, *source)
        t = end_type(self.db, self.model_id, *target)
        problems = [] if not s or not t or rules.is_allowed(rel_type, s, t) else [rules.violation(rel_type, s, t, label)]
        self.warnings += rules.judge_write(settings.relationship_rules, problems, what)

    # ------------------------------------------------------------ operations

    def create_element(self, op: CreateElement) -> dict:
        e = Element(model_id=self.model_id, xmi_identifier=op.xmi_identifier or new_identifier(), type=_value(op.type),
                    name=op.name, documentation=op.documentation)
        self.db.add(e)
        self.db.flush()
        self.keep(op.ref, "element", e.id)
        folder = self.folder_of(op.folder_id, op.folder_ref)
        if folder is not None:
            self.file("element", e.id, folder)
        for name, value in op.properties.items():
            self.set_property("element", e.id, name, value, None)
        return {"kind": "element", "id": e.id, "xmiIdentifier": e.xmi_identifier, "type": e.type, "name": e.name}

    def update_element(self, op: UpdateElement) -> dict:
        e = self.item("element", op.element)
        changes = op.model_dump(exclude_unset=True, exclude={"op", "element", "expected_version"})
        new_type = _value(changes.get("type") or e.type)
        if new_type != e.type:
            self.check_type_change(e, new_type)
        before = {k: _value(getattr(e, k)) for k in changes}
        for key, value in changes.items():
            setattr(e, key, _value(value))
        return {"kind": "element", "id": e.id, "before": before}

    def check_type_change(self, e: Element, new_type: str) -> None:
        problems = []
        for r in self.db.query(Relationship).filter(
                Relationship.model_id == self.model_id,
                or_(Relationship.source_element_id == e.id, Relationship.target_element_id == e.id)).order_by(Relationship.id):
            s = end_type(self.db, self.model_id, r.source_element_id, r.source_relationship_id)
            t = end_type(self.db, self.model_id, r.target_element_id, r.target_relationship_id)
            ns = new_type if r.source_element_id == e.id else s
            nt = new_type if r.target_element_id == e.id else t
            if rules.is_allowed(r.type, s, t) and not rules.is_allowed(r.type, ns, nt):
                problems.append(rules.violation(r.type, ns, nt, r.xmi_identifier))
        self.warnings += rules.judge_write(settings.relationship_rules, problems, f"Changing the element's type to {new_type}")

    def delete_element(self, op: DeleteElement) -> dict:
        e = self.item("element", op.element)
        rels = self.db.query(Relationship.id).filter(
            Relationship.model_id == self.model_id,
            or_(Relationship.source_element_id == e.id, Relationship.target_element_id == e.id)).all()
        views = self.db.execute(select(Node.view_id).where(
            Node.model_id == self.model_id, or_(Node.element_ref_id == e.id, Node.concept_ref_element_id == e.id)).distinct()).all()
        if (rels or views) and not op.cascade:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                f"Element {e.id} has {len(rels)} relationship(s) and is shown in {len(views)} view(s); "
                                "give cascade=true to delete it with them.")
        self.db.delete(e)
        return {"kind": "element", "id": e.id, "relationships": [r.id for r in rels], "views": [v.view_id for v in views]}

    def create_relationship(self, op: CreateRelationship) -> dict:
        source, target = self.end(op.source), self.end(op.target)
        xmi = op.xmi_identifier or new_identifier()
        self.check_relationship(_value(op.type), source, target, xmi, "Creating it")
        r = Relationship(model_id=self.model_id, xmi_identifier=xmi, type=_value(op.type),
                         source_element_id=source[0], source_relationship_id=source[1],
                         target_element_id=target[0], target_relationship_id=target[1],
                         name=op.name, documentation=op.documentation, access_type=_value(op.access_type),
                         influence_modifier=op.influence_modifier, is_directed=op.is_directed)
        self.db.add(r)
        self.db.flush()
        self.keep(op.ref, "relationship", r.id)
        folder = self.folder_of(op.folder_id, op.folder_ref)
        if folder is not None:
            self.file("relationship", r.id, folder)
        for name, value in op.properties.items():
            self.set_property("relationship", r.id, name, value, None)
        return {"kind": "relationship", "id": r.id, "xmiIdentifier": r.xmi_identifier, "type": r.type}

    def update_relationship(self, op: UpdateRelationship) -> dict:
        r = self.item("relationship", op.relationship)
        changes = op.model_dump(exclude_unset=True, exclude={"op", "relationship", "source", "target", "expected_version"})
        before = {k: _value(getattr(r, k)) for k in changes}
        source = self.end(op.source) if op.source is not None else (r.source_element_id, r.source_relationship_id)
        target = self.end(op.target) if op.target is not None else (r.target_element_id, r.target_relationship_id)
        if r.id in (source[1], target[1]):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A relationship cannot end on itself.")
        rel_type = _value(changes.get("type") or r.type)
        self.check_relationship(rel_type, source, target, changes.get("xmi_identifier") or r.xmi_identifier, "Updating it")
        if op.source is not None:
            before.update(sourceElementId=r.source_element_id, sourceRelationshipId=r.source_relationship_id)
            r.source_element_id, r.source_relationship_id = source
        if op.target is not None:
            before.update(targetElementId=r.target_element_id, targetRelationshipId=r.target_relationship_id)
            r.target_element_id, r.target_relationship_id = target
        for key, value in changes.items():
            setattr(r, key, _value(value))
        return {"kind": "relationship", "id": r.id, "before": before}

    def delete_relationship(self, op: DeleteRelationship) -> dict:
        r = self.item("relationship", op.relationship)
        attached = self.db.query(Relationship.id).filter(
            Relationship.model_id == self.model_id,
            or_(Relationship.source_relationship_id == r.id, Relationship.target_relationship_id == r.id)).all()
        self.db.delete(r)
        return {"kind": "relationship", "id": r.id, "attached": [a.id for a in attached]}

    def set_property_op(self, op: SetProperty) -> dict:
        owner = self.item(op.owner.kind, Item(id=op.owner.id, ref=op.owner.ref))
        if op.owner.kind == "view":
            created_views.refuse_source(owner)
        previous = self.set_property(op.owner.kind, owner.id, op.name, op.value, op.lang)
        return {"kind": op.owner.kind, "id": owner.id, "property": op.name, "previous": previous}

    def remove_property(self, op: RemoveProperty) -> dict:
        owner = self.item(op.owner.kind, Item(id=op.owner.id, ref=op.owner.ref))
        if op.owner.kind == "view":
            created_views.refuse_source(owner)
        column = getattr(PropertyValue, _OWNER_COLUMN[op.owner.kind])
        found = [v for v in self.db.query(PropertyValue).join(PropertyDefinition).filter(
            column == owner.id, PropertyDefinition.name == op.name) if op.lang is None or (v.lang or None) == op.lang]
        if not found:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"The {op.owner.kind} {owner.id} has no property '{op.name}'"
                                + (f" in '{op.lang}'." if op.lang else "."))
        for v in found:
            self.db.delete(v)
        return {"kind": op.owner.kind, "id": owner.id, "property": op.name, "removed": [v.value for v in found]}

    def file_item(self, op: FileItem) -> dict:
        owner = self.item(op.item.kind, Item(id=op.item.id, ref=op.item.ref))
        if op.item.kind == "view":
            created_views.refuse_filing(owner)
        folder = self.folder_of(op.folder_id, op.folder_ref)
        self.file(op.item.kind, owner.id, folder)
        return {"kind": op.item.kind, "id": owner.id, "folderId": folder.id}

    # ------------------------------------------------------------ folders (BL-52, 3.10.0)

    def refuse_twin(self, label: str, parent_id: int | None, but: int | None = None) -> None:
        """Two folders of one label side by side would make a path ambiguous (BL-40)."""
        place = Organization.parent_id == parent_id if parent_id is not None else Organization.parent_id.is_(None)
        for f in self.db.query(Organization).filter(Organization.model_id == self.model_id,
                                                    Organization.label.isnot(None), place):
            if f.id != but and f.label.strip().casefold() == label.strip().casefold():
                raise HTTPException(status.HTTP_409_CONFLICT,
                                    f"There is a folder '{f.label}' in that place already (id {f.id}).")

    def refuse_cycle(self, folder: Organization, parent: Organization | None) -> None:
        current = parent
        while current is not None:
            if current.id == folder.id:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                    "A folder cannot move below itself or one of its own sub-folders.")
            current = self.db.get(Organization, current.parent_id) if current.parent_id is not None else None

    def create_folder(self, op: CreateFolder) -> dict:
        parent = self.item("folder", op.parent) if op.parent is not None else None
        parent_id = parent.id if parent else None
        self.refuse_twin(op.label, parent_id)
        f = Organization(model_id=self.model_id, parent_id=parent_id, label=op.label.strip(),
                         documentation=op.documentation, xmi_identifier=op.xmi_identifier or new_identifier(),
                         sort_order=op.sort_order if op.sort_order is not None else self.next_order(parent_id))
        self.db.add(f)
        self.db.flush()
        self.keep(op.ref, "folder", f.id)
        return {"kind": "folder", "id": f.id, "xmiIdentifier": f.xmi_identifier, "label": f.label, "parentId": parent_id}

    def update_folder(self, op: UpdateFolder) -> dict:
        f = self.item("folder", op.folder)
        given = op.model_fields_set
        before = {}
        if "parent" in given:
            parent = self.item("folder", op.parent) if op.parent is not None else None
            self.refuse_cycle(f, parent)
            before["parentId"] = f.parent_id
            f.parent_id = parent.id if parent else None
            if op.sort_order is None:
                before["sortOrder"], f.sort_order = f.sort_order, self.next_order(f.parent_id)
        if op.label is not None:
            before["label"], f.label = f.label, op.label.strip()
        if "label" in given or "parent" in given:
            self.db.flush()
            self.refuse_twin(f.label, f.parent_id, but=f.id)
        if "documentation" in given:
            before["documentation"], f.documentation = f.documentation, op.documentation
        if op.sort_order is not None:
            before["sortOrder"], f.sort_order = f.sort_order, op.sort_order
        return {"kind": "folder", "id": f.id, "before": before}

    def delete_folder(self, op: DeleteFolder) -> dict:
        f = self.item("folder", op.folder)
        entries = self.db.query(Organization).filter(Organization.parent_id == f.id).order_by(Organization.sort_order).all()
        moved = None
        if entries:
            if op.move_contents_to is None:
                raise HTTPException(status.HTTP_409_CONFLICT,
                                    f"Folder {f.id} is not empty ({len(entries)} entries); give moveContentsTo.")
            target = self.item("folder", op.move_contents_to)
            if target.id == f.id:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "moveContentsTo is the folder itself.")
            self.refuse_cycle(f, target)
            order = self.next_order(target.id)
            for i, entry in enumerate(entries):
                if entry.label is not None:
                    self.refuse_twin(entry.label, target.id)
                entry.parent_id, entry.sort_order = target.id, order + i
            self.db.flush()
            moved = {"to": target.id, "entries": len(entries)}
        self.db.delete(f)
        return {"kind": "folder", "id": f.id, **({"moved": moved} if moved else {})}

    # ------------------------------------------------------------ created views (BL-56, 3.15.0)

    def create_view(self, op: CreateView) -> dict:
        if op.recipe is not None and (op.content is not None or op.based_on is not None):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                "A recipe has no content and copies no view: give recipe, or content (and basedOn).")
        v = View(model_id=self.model_id, xmi_identifier=op.xmi_identifier or new_identifier(), name=op.name,
                 documentation=op.documentation, viewpoint=op.viewpoint, based_on=op.based_on,
                 recipe=created_views.clean_recipe(op.recipe) if op.recipe is not None else None)
        created_views.stamp(v)
        self.db.add(v)
        self.db.flush()
        self.keep(op.ref, "view", v.id)
        counts = {}
        if op.content is not None:
            counts = created_views.save_content(self.db, self.model_id, v, op.content, op="createContent")
        for name, value in op.properties.items():
            self.set_property("view", v.id, name, value, None)
        return {"kind": "view", "id": v.id, "xmiIdentifier": v.xmi_identifier, "name": v.name, **counts}

    def update_view(self, op: UpdateView) -> dict:
        v = self.item("view", op.view)
        changes = op.model_dump(exclude_unset=True, exclude={"op", "view", "expected_version"})
        created_views.refuse_source_change(self.db, v, changes)  # 3.23.0
        if "name" in changes and changes["name"] is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A view needs a name.")
        if "recipe" in changes:
            changes["recipe"] = created_views.check_recipe_change(v, changes["recipe"])
        before = {k: getattr(v, k) for k in changes}
        for key, value in changes.items():
            setattr(v, key, value)
        return {"kind": "view", "id": v.id, "before": before}

    def delete_view(self, op: DeleteView) -> dict:
        v = self.item("view", op.view)
        created_views.refuse_source_change(self.db, v)  # 3.23.0
        self.db.delete(v)
        return {"kind": "view", "id": v.id, "name": v.name}


def _target(op) -> tuple[str, Item] | None:
    """The existing item an operation changes, whose version expectedVersion names; None for a create."""
    if isinstance(op, (UpdateElement, DeleteElement)):
        return "element", op.element
    if isinstance(op, (UpdateRelationship, DeleteRelationship)):
        return "relationship", op.relationship
    if isinstance(op, (SetProperty, RemoveProperty)):
        return op.owner.kind, Item(id=op.owner.id, ref=op.owner.ref)
    if isinstance(op, FileItem):
        return op.item.kind, Item(id=op.item.id, ref=op.item.ref)
    if isinstance(op, (UpdateFolder, DeleteFolder)):
        return "folder", op.folder
    if isinstance(op, (UpdateView, DeleteView)):
        return "view", op.view
    return None


def _on_views(op) -> bool:
    """What a linked model allows (BL-56): operations on views, which refuse source views themselves."""
    return isinstance(op, (CreateView, UpdateView, DeleteView)) or (
        isinstance(op, (SetProperty, RemoveProperty)) and op.owner.kind == "view")


def _read(kind: str, obj):
    """The item as the single endpoints answer it, for its version."""
    from app.routers.organizations import _orm_to_schema
    from app.schemas import ElementRead, RelationshipRead, ViewRead

    if kind == "folder":
        return _orm_to_schema(obj)
    return {"element": ElementRead, "relationship": RelationshipRead, "view": ViewRead}[kind].model_validate(obj)


def _check_versions(batch: _Batch, request: ChangesRequest) -> None:
    """
    MU-7 (3.12.0): every expectedVersion against the item as it is before the request, so that an earlier
    operation of the same request on the item does not count as a change by someone else. With
    REQUIRE_IF_MATCH an operation on an existing item needs one, unless expectedRevision covers the model.
    """
    for index, op in enumerate(request.operations, start=1):
        target = _target(op)
        if target is None:
            continue
        kind, item = target
        label = f"Operation {index} ({op.op})"
        if op.expected_version is None:
            if settings.require_if_match and item.id is not None and request.expected_revision is None:
                raise versions.PreconditionRequired(
                    f"{label}: give expectedVersion (or expectedRevision for the request); this API requires it "
                    "(REQUIRE_IF_MATCH).")
            continue
        if item.id is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                f"{label}: expectedVersion is for an existing item, not for one made in this request.")
        try:
            obj = batch.item(kind, item)
        except HTTPException as exc:
            exc.detail = f"{label}: {exc.detail}"
            raise
        versions.check(batch.db, batch.model_id, kind, lambda: _read(kind, obj), expected=op.expected_version,
                       what=f"{label}: the {kind} {obj.id}", row=obj)


_RUN = {
    "createElement": _Batch.create_element, "updateElement": _Batch.update_element, "deleteElement": _Batch.delete_element,
    "createRelationship": _Batch.create_relationship, "updateRelationship": _Batch.update_relationship,
    "deleteRelationship": _Batch.delete_relationship, "setProperty": _Batch.set_property_op,
    "removeProperty": _Batch.remove_property, "fileItem": _Batch.file_item,
    "createFolder": _Batch.create_folder, "updateFolder": _Batch.update_folder, "deleteFolder": _Batch.delete_folder,
    "createView": _Batch.create_view, "updateView": _Batch.update_view, "deleteView": _Batch.delete_view,
}


def apply(db: Session, model: ArchimateModel, request: ChangesRequest,
          before_commit: Optional[Callable[[Session, list[dict]], None]] = None) -> dict:
    """
    Apply the operations and commit, or change nothing and raise for the first that fails. `before_commit`
    (3.24.0, recipe scripts) is called with the results once every operation is done, in the same transaction.
    """
    if request.expected_revision is not None and model.revision != request.expected_revision:
        raise HTTPException(status.HTTP_412_PRECONDITION_FAILED,
                            f"The model is at revision {model.revision}, not {request.expected_revision}: "
                            "it changed since it was read. Read it again.")
    link = db.get(ModelLink, model.id)
    if link is not None:
        for index, op in enumerate(request.operations, start=1):
            if not _on_views(op):
                exc = linked_conflict(model.id, link.path)
                exc.detail = f"Operation {index} ({op.op}): {exc.detail}"
                raise exc
    batch = _Batch(db, model.id)
    _check_versions(batch, request)
    results = []
    try:
        for index, op in enumerate(request.operations, start=1):
            try:
                try:
                    result = _RUN[op.op](batch, op)
                    db.flush()
                except IntegrityError as exc:
                    raise HTTPException(status.HTTP_409_CONFLICT,
                                        "An XMI identifier is used twice in the model, or a reference is wrong.") from exc
            except HTTPException as exc:
                exc.detail = f"Operation {index} ({op.op}): {exc.detail}"
                raise
            results.append({"index": index, "op": op.op, **result})
        if before_commit is not None:
            before_commit(db, results)
            db.flush()
        bump_revision(db, model.id)
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(model)
    return {"modelId": model.id, "revision": model.revision, "results": results, "warnings": batch.warnings}
