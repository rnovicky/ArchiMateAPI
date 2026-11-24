"""
v2 helpers for folders, views and properties: what is filed in a folder, the
folder path of an item, the elements a view shows, the index of the
properties in use, and the ids of concepts named by XMI identifier.
"""

from collections import Counter
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import authorize
from app.database import get_db
from app.models.archimate_model import ArchimateModel
from app.models.element import Element
from app.models.organization import Organization
from app.models.property_definition import PropertyDefinition
from app.models.property_value import PropertyValue
from app.models.relationship import Relationship
from app.models.view import View
from app.routers._utils import Paging, conditional, csv_choices, get_or_404, paging
from app.schemas.graph import ResolveRequest
from app.services import folders, summaries
from app.services.predicates import casefold

router = APIRouter(prefix="/models", dependencies=[Depends(authorize)])

_ORM = {"elements": Element, "relationships": Relationship, "views": View}


def _view_summary(row) -> dict:
    return {
        "id": row.id, "xmiIdentifier": row.xmi_identifier, "name": row.name,
        "type": row.type, "viewpoint": row.viewpoint,
    }


_SUMMARY = {
    "elements": summaries.element_summary,
    "relationships": summaries.relationship_summary,
    "views": _view_summary,
}


def _by_name(orm):
    """Order by name without regard to case, items without a name last, then by id."""
    return (orm.name.is_(None), casefold(orm.name), orm.id)


# ---------------------------------------------------------------------------
# Folder contents
# ---------------------------------------------------------------------------

@router.get(
    "/{model_id}/organizations/{org_id}/contents",
    summary="List what is filed in a folder",
    description=(
        "The elements, relationships and views filed in a folder and, unless `recursive` is "
        "false, in the folders below it. One paged group per requested kind, each ordered by "
        "name, or with `order=model` as the folder lists them; `limit` and `offset` apply to "
        "each group. Items are summaries."
    ),
    tags=["Organizations"],
)
def get_folder_contents(
    model_id: int,
    org_id: int,
    request: Request,
    recursive: bool = Query(True, description="Include the folders below this one"),
    kinds: Optional[str] = Query(
        None, description="Comma-separated: `elements`, `relationships`, `views`. Default: all three."
    ),
    order: Optional[str] = Query(
        None,
        description=(
            "`name` (default): by name without regard to case, items without a name last. "
            "`model`: in the order of the folder's items, which is the order of the imported "
            "file. With `recursive`, the items of all the folders are merged by their position "
            "in their own folder; ask without `recursive` for the order of one folder."
        ),
    ),
    p: Paging = Depends(paging),
    db: Session = Depends(get_db),
) -> Response:
    model = get_or_404(db, ArchimateModel, id=model_id)
    (order,) = csv_choices("order", order, ("name", "model")) or ["name"]
    folder = get_or_404(db, Organization, id=org_id, model_id=model_id)
    if folder.ref_element_id is not None or folder.ref_relationship_id is not None or folder.ref_view_id is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This organization item references an element, relationship or view; it is not a folder.",
        )
    wanted = csv_choices("kinds", kinds, folders.KINDS) or list(folders.KINDS)

    def build() -> dict:
        below = folders.folders_below(db, model_id, org_id, recursive)
        result = {}
        for kind in folders.KINDS:
            if kind not in wanted:
                continue
            orm = _ORM[kind]
            query = db.query(orm).filter(
                orm.model_id == model_id, orm.id.in_(folders.filed_in(model_id, kind, below))
            )
            if order == "model":
                # The ids in the order of the folder items; an item filed twice counts at its first place.
                ordered = folders.filed_in_order(db, model_id, kind, below)
                page = ordered[p.offset : p.offset + p.limit]
                found = {row.id: row for row in query.filter(orm.id.in_(page))} if page else {}
                rows, total = [found[i] for i in page if i in found], len(ordered)
            else:
                rows = query.order_by(*_by_name(orm)).offset(p.offset).limit(p.limit).all()
                total = query.count()
            result[kind] = {
                "items": [_SUMMARY[kind](row) for row in rows],
                "total": total,
                "limit": p.limit,
                "offset": p.offset,
            }
        return result

    params = {
        "folder": org_id, "recursive": recursive, "kinds": wanted, "order": order,
        "limit": p.limit, "offset": p.offset,
    }
    return conditional(request, model, "folder-contents", params, build)


# ---------------------------------------------------------------------------
# Folder path of an item
# ---------------------------------------------------------------------------

def _folder_path(kind: str, model_id: int, item_id: int, request: Request, db: Session, every: bool = False) -> Response:
    model = get_or_404(db, ArchimateModel, id=model_id)
    get_or_404(db, _ORM[kind], id=item_id, model_id=model_id)
    read = folders.folder_paths if every else folders.folder_path
    return conditional(
        request, model, "folder-paths" if every else "folder-path", {"kind": kind, "id": item_id},
        lambda: read(db, model_id, kind, item_id),
    )


_PATH_DESCRIPTION = (
    "The folders from the root down to the one the item is filed in, as `[{ id, label }]`. "
    "An item that is filed nowhere gives an empty list. An item can be filed more than once; "
    "this returns its first place, and `…/folders` returns all of them."
)

_PATHS_DESCRIPTION = (
    "Every place the item is filed in: a list of paths, each the folders from the root down, "
    "as `[{ id, label }]`, in the order of the folder items. Filed nowhere gives an empty list. "
    "The first path is what `…/folder` returns."
)


@router.get(
    "/{model_id}/elements/{element_id}/folder",
    summary="Get the folder path of an element",
    description=_PATH_DESCRIPTION,
    tags=["Elements"],
)
def get_element_folder(model_id: int, element_id: int, request: Request, db: Session = Depends(get_db)) -> Response:
    return _folder_path("elements", model_id, element_id, request, db)


@router.get(
    "/{model_id}/relationships/{rel_id}/folder",
    summary="Get the folder path of a relationship",
    description=_PATH_DESCRIPTION,
    tags=["Relationships"],
)
def get_relationship_folder(model_id: int, rel_id: int, request: Request, db: Session = Depends(get_db)) -> Response:
    return _folder_path("relationships", model_id, rel_id, request, db)


@router.get(
    "/{model_id}/views/{view_id}/folder",
    summary="Get the folder path of a view",
    description=_PATH_DESCRIPTION,
    tags=["Views"],
)
def get_view_folder(model_id: int, view_id: int, request: Request, db: Session = Depends(get_db)) -> Response:
    return _folder_path("views", model_id, view_id, request, db)


@router.get(
    "/{model_id}/elements/{element_id}/folders",
    summary="Get every folder path of an element",
    description=_PATHS_DESCRIPTION,
    tags=["Elements"],
)
def get_element_folders(model_id: int, element_id: int, request: Request, db: Session = Depends(get_db)) -> Response:
    return _folder_path("elements", model_id, element_id, request, db, every=True)


@router.get(
    "/{model_id}/relationships/{rel_id}/folders",
    summary="Get every folder path of a relationship",
    description=_PATHS_DESCRIPTION,
    tags=["Relationships"],
)
def get_relationship_folders(model_id: int, rel_id: int, request: Request, db: Session = Depends(get_db)) -> Response:
    return _folder_path("relationships", model_id, rel_id, request, db, every=True)


@router.get(
    "/{model_id}/views/{view_id}/folders",
    summary="Get every folder path of a view",
    description=_PATHS_DESCRIPTION,
    tags=["Views"],
)
def get_view_folders(model_id: int, view_id: int, request: Request, db: Session = Depends(get_db)) -> Response:
    return _folder_path("views", model_id, view_id, request, db, every=True)


# ---------------------------------------------------------------------------
# Elements of a view
# ---------------------------------------------------------------------------

@router.get(
    "/{model_id}/views/{view_id}/elements",
    summary="List the elements a view shows",
    description=(
        "Each element once, whether a node draws it or a label names it as its concept, as a "
        "summary, ordered by name. With `positions=true` every item also has `position`: the "
        "box `{ nodeId, x, y, w, h }` of the first node that shows the element."
    ),
    tags=["Views"],
)
def list_view_elements(
    model_id: int,
    view_id: int,
    request: Request,
    positions: bool = Query(False, description="Add the position of each element in the view"),
    p: Paging = Depends(paging),
    db: Session = Depends(get_db),
) -> Response:
    model = get_or_404(db, ArchimateModel, id=model_id)
    get_or_404(db, View, id=view_id, model_id=model_id)

    def build() -> dict:
        shown = folders.view_elements(db, model_id, view_id)
        rows = summaries.elements(db, model_id, shown)
        ordered = sorted(rows.values(), key=lambda e: (e["name"] is None, (e["name"] or "").casefold(), e["id"]))
        page = ordered[p.offset : p.offset + p.limit]
        if positions:
            page = [{**element, "position": shown[element["id"]]} for element in page]
        return {"items": page, "total": len(ordered), "limit": p.limit, "offset": p.offset}

    params = {"view": view_id, "positions": positions, "limit": p.limit, "offset": p.offset}
    return conditional(request, model, "view-elements", params, build)


# ---------------------------------------------------------------------------
# Property index
# ---------------------------------------------------------------------------

_OWNER_COLUMN = {
    "element": PropertyValue.element_id,
    "relationship": PropertyValue.relationship_id,
    "view": PropertyValue.view_id,
    "model": PropertyValue.model_id,
}


@router.get(
    "/{model_id}/properties/index",
    summary="Get the index of the properties in use",
    description=(
        "One entry per property definition that has a value on the given kind of owner: how "
        "many values, how many different ones, the most frequent values with their counts, and "
        "the languages used. Ordered by name. Values are compared exactly: `Finance` and "
        "`finance` are two values."
    ),
    tags=["Properties"],
)
def get_property_index(
    model_id: int,
    request: Request,
    owner: str = Query("element", description="`element`, `relationship`, `view` or `model`"),
    max_values: int = Query(50, alias="maxValues", ge=0, le=1000, description="Most values listed per property; 0 lists none"),
    db: Session = Depends(get_db),
) -> Response:
    model = get_or_404(db, ArchimateModel, id=model_id)
    (owner,) = csv_choices("owner", owner, _OWNER_COLUMN) or ["element"]
    return conditional(request, model, "property-index", {"owner": owner, "maxValues": max_values},
                       lambda: property_index(db, model_id, owner, max_values))


def property_index(db: Session, model_id: int, owner: str = "element", max_values: int = 50) -> list:
    """The index of the properties in use on one kind of owner (also part of a model's snapshot, 3.14.0)."""
    definitions = db.execute(
        select(PropertyDefinition.id, PropertyDefinition.name, PropertyDefinition.data_type)
        .where(PropertyDefinition.model_id == model_id)
        .order_by(func.lower(PropertyDefinition.name), PropertyDefinition.id)
    ).all()
    # Counted here, not by the database: a GROUP BY would merge values
    # that differ only in case on MariaDB, and not on SQLite.
    values: dict[int, Counter] = {}
    langs: dict[int, set] = {}
    rows = db.execute(
        select(PropertyValue.property_definition_id, PropertyValue.value, PropertyValue.lang)
        .join(PropertyDefinition, PropertyDefinition.id == PropertyValue.property_definition_id)
        .where(PropertyDefinition.model_id == model_id, _OWNER_COLUMN[owner].is_not(None))
    )
    for definition_id, value, lang in rows:
        values.setdefault(definition_id, Counter())[value] += 1
        if lang:
            langs.setdefault(definition_id, set()).add(lang)

    index = []
    for definition in definitions:
        counter = values.get(definition.id)
        if not counter:
            continue
        most = sorted(counter.items(), key=lambda item: (-item[1], item[0]))[:max_values]
        index.append({
            "definitionId": definition.id,
            "name": definition.name,
            "dataType": definition.data_type,
            "count": sum(counter.values()),
            "distinctValues": len(counter),
            "values": [{"value": value, "count": count} for value, count in most],
            "langs": sorted(langs.get(definition.id, ())),
        })
    return sorted(index, key=lambda entry: (entry["name"].casefold(), entry["definitionId"]))


# ---------------------------------------------------------------------------
# Ids by XMI identifier (BL-35)
# ---------------------------------------------------------------------------

# Looked up in this order; the first kind that has an identifier wins. An
# exchange file cannot give two concepts the same identifier (xs:ID), but a
# model changed through the API can.
_RESOLVE_KINDS = (
    ("element", Element, None),
    ("relationship", Relationship, None),
    ("view", View, None),
    ("folder", Organization, Organization.label.is_not(None)),
)


@router.post(
    "/{model_id}/resolve",
    summary="Turn XMI identifiers into ids",
    description=(
        "For each of `xmiIdentifiers`: the kind (`element`, `relationship`, `view` or `folder`) and "
        "the id of the concept of this model that has it. Identifiers that name nothing are listed in "
        "`notFound`. With `folderPaths` (paths of folder labels from the top), `folderPaths` in the "
        "answer gives the id of each such folder, or null. Ids may change when a model is replaced "
        "with a new version of its file; XMI identifiers and folder paths do not, so a client can keep "
        "those and resolve them when it needs ids. The operation only reads; the `reader` role may "
        "call it."
    ),
)
def resolve_identifiers(
    model_id: int,
    body: ResolveRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> Response:
    model = get_or_404(db, ArchimateModel, id=model_id)

    def build() -> dict:
        result = _resolve_identifiers(db, model_id, body.xmi_identifiers) if body.xmi_identifiers else {}
        if body.folder_paths:
            result["folderPaths"] = _resolve_folder_paths(db, model_id, body.folder_paths)
        return result

    return conditional(request, model, "resolve", body.model_dump(mode="json"), build)


def _resolve_identifiers(db: Session, model_id: int, identifiers: list[str]) -> dict:
    """BL-35: kind and id of the concept that has each XMI identifier; the others in `notFound`."""
    wanted = list(dict.fromkeys(identifiers))
    found: dict[str, dict] = {}
    for kind, orm, extra in _RESOLVE_KINDS:
        rest = [x for x in wanted if x not in found]
        for start in range(0, len(rest), 500):
            query = select(orm.xmi_identifier, orm.id).where(
                orm.model_id == model_id, orm.xmi_identifier.in_(rest[start:start + 500]),
            )
            if extra is not None:
                query = query.where(extra)
            for xmi, item_id in db.execute(query.order_by(orm.id)):
                found.setdefault(xmi, {"kind": kind, "id": item_id})
    return {
        "items": {x: found[x] for x in wanted if x in found},
        "notFound": [x for x in wanted if x not in found],
    }


def _resolve_folder_paths(db: Session, model_id: int, paths: list[list[str]]) -> list:
    """
    BL-40: the id of the folder at each path of labels from the top, or None. Where
    sibling folders share a label, the first in document order is taken.
    """
    rows = db.execute(
        select(Organization.id, Organization.parent_id, Organization.label)
        .where(Organization.model_id == model_id, Organization.label.is_not(None))
        .order_by(Organization.sort_order, Organization.id)
    ).all()
    children: dict[tuple, int] = {}
    for folder_id, parent_id, label in rows:
        children.setdefault((parent_id, label), folder_id)
    found = []
    for path in paths:
        at = None
        for label in path:
            at = children.get((at, label))
            if at is None:
                break
        found.append(at)
    return found
