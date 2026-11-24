"""
The folder tree of a model (the `organizations` table) for the folder
helpers: which folders lie below a folder, what is filed in them, how many
items a folder holds, and the path of an item.

A row is a folder when it references nothing, and an item (a leaf) when it
references an element, a relationship or a view.
"""

from __future__ import annotations

from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.organization import Organization

# kind -> the column of `organizations` that references it
REF_COLUMN = {
    "elements": Organization.ref_element_id,
    "relationships": Organization.ref_relationship_id,
    "views": Organization.ref_view_id,
}
KINDS = tuple(REF_COLUMN)

_IS_FOLDER = (
    Organization.ref_element_id.is_(None)
    & Organization.ref_relationship_id.is_(None)
    & Organization.ref_view_id.is_(None)
)


def folders_below(db: Session, model_id: int, folder_id: int, recursive: bool = True) -> list[int]:
    """The folder itself and, if `recursive`, every folder below it. One query."""
    if not recursive:
        return [folder_id]
    rows = db.execute(
        select(Organization.id, Organization.parent_id).where(Organization.model_id == model_id, _IS_FOLDER)
    ).all()
    children: dict[Optional[int], list[int]] = {}
    for row_id, parent_id in rows:
        children.setdefault(parent_id, []).append(row_id)
    found, todo = [], [folder_id]
    while todo:
        current = todo.pop()
        found.append(current)
        todo += children.get(current, [])
    return found


def filed_in(model_id: int, kind: str, folder_ids: list[int]):
    """A SELECT of the ids of the given kind that are filed directly in any of the folders."""
    column = REF_COLUMN[kind]
    return select(column).where(
        Organization.model_id == model_id, Organization.parent_id.in_(folder_ids), column.is_not(None)
    )


def filed_in_order(db: Session, model_id: int, kind: str, folder_ids: list[int]) -> list[int]:
    """
    The ids of the given kind filed directly in any of the folders, in the
    order of the folder items (`sort_order`, then the item's id), each once.
    """
    column = REF_COLUMN[kind]
    rows = db.execute(
        select(column)
        .where(Organization.model_id == model_id, Organization.parent_id.in_(folder_ids), column.is_not(None))
        .order_by(Organization.sort_order, Organization.id)
    ).scalars()
    return list(dict.fromkeys(rows))


def folder_paths(db: Session, model_id: int, kind: str, item_id: int) -> list[list[dict]]:
    """
    Every place an item is filed in: for each of its folder items, in the
    order of their ids, the folders from the root down to the one that holds
    it, as [{"id", "label"}]. Empty when the item is filed nowhere. An item
    filed at the top level, in no folder, gives an empty path.

    The exchange format lets an element, relationship or view be filed more
    than once: in two folders of one tree, or once in each of several
    <organizations> blocks, which the import merges into one tree.
    """
    leaves = db.execute(
        select(Organization.parent_id)
        .where(Organization.model_id == model_id, REF_COLUMN[kind] == item_id)
        .order_by(Organization.id)
    ).all()
    known: dict[int, tuple] = {}   # folder id -> (id, label, parent id), read once

    def folder(folder_id: int):
        if folder_id not in known:
            known[folder_id] = db.execute(
                select(Organization.id, Organization.label, Organization.parent_id).where(
                    Organization.model_id == model_id, Organization.id == folder_id
                )
            ).first()
        return known[folder_id]

    paths: list[list[dict]] = []
    for leaf in leaves:
        path: list[dict] = []
        parent_id = leaf.parent_id
        seen: set[int] = set()
        while parent_id is not None and parent_id not in seen:
            seen.add(parent_id)
            row = folder(parent_id)
            if row is None:
                break
            path.insert(0, {"id": row.id, "label": row.label})
            parent_id = row.parent_id
        if path not in paths:
            paths.append(path)
    return paths


def folder_path(db: Session, model_id: int, kind: str, item_id: int) -> list[dict]:
    """
    The first of folder_paths(): one path, for a client that shows one.
    Empty when the item is filed nowhere.
    """
    paths = folder_paths(db, model_id, kind, item_id)
    return paths[0] if paths else []


def is_leaf(node: dict) -> bool:
    return any(node.get(key) is not None for key in ("refElementId", "refRelationshipId", "refViewId"))


def add_counts(nodes: list[dict]) -> dict[str, int]:
    """
    Add "counts" to every folder of a JSON organization tree, in place:
    the elements, relationships, views and folders below it, at any depth.
    Returns the totals of the given level.
    """
    total = {"elements": 0, "relationships": 0, "views": 0, "folders": 0}
    for node in nodes:
        if node.get("refElementId") is not None:
            total["elements"] += 1
        elif node.get("refRelationshipId") is not None:
            total["relationships"] += 1
        elif node.get("refViewId") is not None:
            total["views"] += 1
        else:
            node["counts"] = add_counts(node.get("children", []))
            total["folders"] += 1
            for key, value in node["counts"].items():
                total[key] += value
    return total


def folders_of(nodes: list[dict]) -> list[dict]:
    """
    A JSON organization tree without its items: only the folders, each with
    its sub-folders as `children` (BL-49). Counts added before stay.
    """
    return [
        {**node, "children": folders_of(node.get("children", []))}
        for node in nodes
        if node.get("refElementId") is None and node.get("refRelationshipId") is None and node.get("refViewId") is None
    ]


def view_elements(db: Session, model_id: int, view_id: int) -> dict[int, dict]:
    """
    The distinct elements a view shows: those its nodes draw, and those its
    labels name as their concept. {element id: position}, where the position
    is the box of the first node that shows the element (lowest node id).
    """
    from app.models.node import Node

    rows = db.execute(
        select(Node.id, Node.element_ref_id, Node.concept_ref_element_id, Node.x, Node.y, Node.w, Node.h)
        .where(Node.model_id == model_id, Node.view_id == view_id)
        .order_by(Node.id)
    ).all()
    found: dict[int, dict] = {}
    for row in rows:
        for element_id in (row.element_ref_id, row.concept_ref_element_id):
            if element_id is not None and element_id not in found:
                found[element_id] = {"nodeId": row.id, "x": row.x, "y": row.y, "w": row.w, "h": row.h}
    return found
