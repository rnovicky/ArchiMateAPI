"""
v2 endpoints for views: the connections list in the paged envelope, the
content of a view in one response, where an element or a relationship is
shown, and the drill-down links between views.
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy import func, literal, null, or_, select, union_all
from sqlalchemy.orm import Session

from app.auth import authorize
from app.config import settings
from app.database import get_db
from app.models.archimate_model import ArchimateModel
from app.models.connection import Connection
from app.models.element import Element
from app.models.node import Node
from app.models.relationship import Relationship
from app.models.view import View
from app.routers._utils import Paging, bump_revision, commit_or_409, csv_choices, get_or_404, make_response, paging
from app.routers.views import connection_to_schema, connections_of_view, load_node_tree
from app.schemas import (
    ConnectionList,
    ElementViewUsage,
    ElementViewUsageList,
    IncomingViewLink,
    OutgoingViewLink,
    RelationshipViewUsage,
    RelationshipViewUsageList,
    ViewContent,
    ViewLink,
    ViewLinkList,
    ViewLinks,
    ViewRead,
    ViewSummary,
)
from app.schemas.view import ViewContentIn
from app.services import created_views, versions

router = APIRouter(prefix="/models", tags=["Views"], dependencies=[Depends(authorize)])


# ===========================================================================
# Connections and content (API-2)
# ===========================================================================

@router.get(
    "/{model_id}/views/{view_id}/connections",
    response_model=ConnectionList,
    summary="List connections in a view",
    description="Returns the connections of the view, ordered by `sortOrder`, then `id`, each with its bendpoints.",
)
def list_connections(
    model_id: int,
    view_id: int,
    p: Paging = Depends(paging),
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, View, id=view_id, model_id=model_id)
    total = db.query(Connection).filter_by(view_id=view_id).count()
    rows = connections_of_view(db, view_id).offset(p.offset).limit(p.limit).all()
    payload = ConnectionList(
        items=[connection_to_schema(c) for c in rows],
        total=total,
        limit=p.limit,
        offset=p.offset,
    )
    return make_response(payload)


@router.get(
    "/{model_id}/views/{view_id}/content",
    response_model=ViewContent,
    summary="Get a view with its nodes and connections",
    description=(
        "Everything needed to draw one view, in one response: the view, its node tree as "
        "`GET …/nodes` returns it, and all of its connections as the items of "
        "`GET …/connections`. Not paged. A view with more nodes and connections than the "
        "server's limit (`MAX_VIEW_CONTENT_OBJECTS`, 20000 by default) is answered with 422; "
        "read such a view from the nodes and connections endpoints. With `include=concepts` the "
        "response also has `elements` and `relationships`: summaries of everything the nodes "
        "and connections of the view refer to."
    ),
)
def get_view_content(
    model_id: int,
    view_id: int,
    include: Optional[str] = Query(
        None,
        description=(
            "`concepts` adds `elements` and `relationships` to the response: a summary of every "
            "element and relationship that a node shows or names as its concept, or that a "
            "connection draws, each once, ordered by `id`."
        ),
    ),
    fields: Optional[str] = Query(
        None,
        description=(
            "With `include=concepts`: `summary` (default) or `full`, which returns the elements "
            "and relationships complete, with documentation and properties."
        ),
    ),
    db: Session = Depends(get_db),
) -> JSONResponse:
    with_concepts = "concepts" in csv_choices("include", include, ("concepts",))
    (fields,) = csv_choices("fields", fields, ("summary", "full")) or ["summary"]
    view = get_or_404(db, View, id=view_id, model_id=model_id)
    size = (
        db.query(Node).filter_by(view_id=view_id).count()
        + db.query(Connection).filter_by(view_id=view_id).count()
    )
    if size > settings.max_view_content_objects:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"The view has {size} nodes and connections; this endpoint returns at most "
                f"{settings.max_view_content_objects}. Read it from …/nodes and the paged …/connections."
            ),
        )
    payload = ViewContent(
        view=ViewRead.model_validate(view),
        nodes=load_node_tree(db, view_id),
        connections=[connection_to_schema(c) for c in connections_of_view(db, view_id).all()],
    )
    if not with_concepts:
        return make_response(payload)
    content = payload.model_dump(by_alias=True, mode="json")
    content.update(_concepts(db, model_id, view_id, fields))
    return JSONResponse(content)


def _content(db: Session, view: View) -> ViewContent:
    return ViewContent(
        view=ViewRead.model_validate(view),
        nodes=load_node_tree(db, view.id),
        connections=[connection_to_schema(c) for c in connections_of_view(db, view.id).all()],
    )


@router.put(
    "/{model_id}/views/{view_id}/content",
    response_model=ViewContent,
    summary="Replace what a created view shows",
    description=(
        "BL-56 (3.15.0): the nodes and connections of a created view, all at once and in one transaction: "
        "the ArchiMate Browser's *Save*. Nodes nest by `parentRef`; a connection's ends are nodes or earlier "
        "connections by `ref`, and for a relationship they must show the relationship's own source and "
        "target. Every element and relationship must be in the model. `lost` is cleared. A source view "
        "answers 409. With `If-Match` (the view's `version`), a view saved by someone else since answers 412. "
        "The answer is the view as `GET …/content` gives it."
    ),
)
def put_view_content(
    model_id: int,
    view_id: int,
    body: ViewContentIn,
    db: Session = Depends(get_db),
) -> JSONResponse:
    view = get_or_404(db, View, id=view_id, model_id=model_id)
    created_views.refuse_source(view)
    versions.check(db, model_id, "view", lambda: ViewRead.model_validate(view), row=view)
    created_views.save_content(db, model_id, view, body)
    bump_revision(db, model_id)
    commit_or_409(db, "A node or connection of the content has an xmiIdentifier the model already uses.")
    db.refresh(view)
    return make_response(_content(db, view))


def _concepts(db: Session, model_id: int, view_id: int, fields: str = "summary") -> dict:
    """BL-27, BL-32: the elements and relationships a view refers to, by id; summaries or complete."""
    from app.services import summaries

    nodes = db.execute(
        select(Node.element_ref_id, Node.concept_ref_element_id, Node.concept_ref_relationship_id).where(
            Node.model_id == model_id, Node.view_id == view_id
        )
    ).all()
    drawn = db.execute(
        select(Connection.relationship_ref_id).where(
            Connection.model_id == model_id, Connection.view_id == view_id, Connection.relationship_ref_id.is_not(None)
        )
    ).scalars()
    element_ids = {i for row in nodes for i in (row.element_ref_id, row.concept_ref_element_id) if i is not None}
    relationship_ids = {row.concept_ref_relationship_id for row in nodes if row.concept_ref_relationship_id is not None}
    relationship_ids.update(drawn)
    elements = summaries.elements(db, model_id, sorted(element_ids), fields)
    relationships = summaries.relationships(db, model_id, sorted(relationship_ids), fields)
    return {
        "elements": [elements[i] for i in sorted(elements)],
        "relationships": [relationships[i] for i in sorted(relationships)],
    }


# ===========================================================================
# Views that show an element or a relationship (API-4)
# ===========================================================================

_VIEW_SUMMARY = (View.id, View.xmi_identifier, View.name, View.type, View.viewpoint, View.sort_order)


def _summary(row) -> ViewSummary:
    return ViewSummary(
        id=row.id, xmi_identifier=row.xmi_identifier, name=row.name, type=row.type, viewpoint=row.viewpoint
    )


def _page(usages: dict[int, tuple], p: Paging) -> list:
    """`usages` maps a view id to (sort key of the view, usage); returns the page in view order."""
    ordered = [usage for _key, usage in sorted(usages.values(), key=lambda entry: entry[0])]
    return ordered[p.offset : p.offset + p.limit]


@router.get(
    "/{model_id}/elements/{element_id}/views",
    response_model=ElementViewUsageList,
    summary="List the views that show an element",
    description=(
        "One item per view, ordered by the view's `sortOrder`, then `id`. `nodeIds` are the "
        "nodes that draw the element; `labelNodeIds` are the label nodes whose `conceptRef` "
        "is the element. A view is listed when either list is not empty."
    ),
    tags=["Elements"],
)
def list_views_of_element(
    model_id: int,
    element_id: int,
    p: Paging = Depends(paging),
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, Element, id=element_id, model_id=model_id)
    rows = db.execute(
        select(Node.id.label("node_id"), Node.element_ref_id, *_VIEW_SUMMARY)
        .join(View, View.id == Node.view_id)
        .where(
            Node.model_id == model_id,
            or_(Node.element_ref_id == element_id, Node.concept_ref_element_id == element_id),
        )
        .order_by(Node.sort_order, Node.id)
    ).all()

    usages: dict[int, tuple] = {}
    for row in rows:
        if row.id not in usages:
            usages[row.id] = ((row.sort_order, row.id), ElementViewUsage(view=_summary(row)))
        usage = usages[row.id][1]
        (usage.node_ids if row.element_ref_id == element_id else usage.label_node_ids).append(row.node_id)

    payload = ElementViewUsageList(items=_page(usages, p), total=len(usages), limit=p.limit, offset=p.offset)
    return make_response(payload)


@router.get(
    "/{model_id}/relationships/{rel_id}/views",
    response_model=RelationshipViewUsageList,
    summary="List the views that show a relationship",
    description=(
        "One item per view, ordered by the view's `sortOrder`, then `id`. `connectionIds` are "
        "the connections that draw the relationship; `labelNodeIds` are the label nodes whose "
        "`conceptRef` is the relationship. A view is listed when either list is not empty."
    ),
    tags=["Relationships"],
)
def list_views_of_relationship(
    model_id: int,
    rel_id: int,
    p: Paging = Depends(paging),
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, Relationship, id=rel_id, model_id=model_id)
    usages: dict[int, tuple] = {}

    def _usage(row) -> RelationshipViewUsage:
        if row.id not in usages:
            usages[row.id] = ((row.sort_order, row.id), RelationshipViewUsage(view=_summary(row)))
        return usages[row.id][1]

    for row in db.execute(
        select(Connection.id.label("via_id"), *_VIEW_SUMMARY)
        .join(View, View.id == Connection.view_id)
        .where(Connection.model_id == model_id, Connection.relationship_ref_id == rel_id)
        .order_by(Connection.sort_order, Connection.id)
    ):
        _usage(row).connection_ids.append(row.via_id)

    for row in db.execute(
        select(Node.id.label("via_id"), *_VIEW_SUMMARY)
        .join(View, View.id == Node.view_id)
        .where(Node.model_id == model_id, Node.concept_ref_relationship_id == rel_id)
        .order_by(Node.sort_order, Node.id)
    ):
        _usage(row).label_node_ids.append(row.via_id)

    payload = RelationshipViewUsageList(
        items=_page(usages, p), total=len(usages), limit=p.limit, offset=p.offset
    )
    return make_response(payload)


# ===========================================================================
# Drill-down links (API-10)
# ===========================================================================

def _links(model_id: int):
    """
    Every drill-down link of a model as one selectable: the nodes and the
    connections that reference a view. `kind` is 0 for a node and 1 for a
    connection; it keeps the order fixed where a node and a connection have
    the same id.
    """
    from_nodes = select(
        literal(0).label("kind"),
        Node.id.label("via_id"),
        Node.view_id.label("from_view_id"),
        Node.view_ref_id.label("to_view_id"),
        Node.label.label("label"),
        Node.element_ref_id.label("element_ref_id"),
        Node.sort_order.label("via_sort_order"),
    ).where(Node.model_id == model_id, Node.view_ref_id.is_not(None))
    from_connections = select(
        literal(1).label("kind"),
        Connection.id.label("via_id"),
        Connection.view_id.label("from_view_id"),
        Connection.view_ref_id.label("to_view_id"),
        Connection.label.label("label"),
        null().label("element_ref_id"),
        Connection.sort_order.label("via_sort_order"),
    ).where(Connection.model_id == model_id, Connection.view_ref_id.is_not(None))
    return union_all(from_nodes, from_connections).subquery("links")


def _via(row) -> dict:
    return {
        "via_node_id": row.via_id if row.kind == 0 else None,
        "via_connection_id": row.via_id if row.kind == 1 else None,
        "label": row.label,
    }


@router.get(
    "/{model_id}/views/{view_id}/links",
    response_model=ViewLinks,
    summary="List the drill-down links of a view",
    description=(
        "`outgoing`: the nodes and connections of this view that link to another view, nodes "
        "first, each group by `sortOrder`, then `id`. `incoming`: the nodes and connections of "
        "other views that link to this one, ordered by the source view's `sortOrder`. Not paged. "
        "A node or connection links to at most one view."
    ),
)
def get_view_links(
    model_id: int,
    view_id: int,
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, View, id=view_id, model_id=model_id)
    links = _links(model_id)

    outgoing = db.execute(
        select(links, View.name.label("view_name"))
        .join(View, View.id == links.c.to_view_id)
        .where(links.c.from_view_id == view_id)
        .order_by(links.c.kind, links.c.via_sort_order, links.c.via_id)
    ).all()
    incoming = db.execute(
        select(links, View.name.label("view_name"))
        .join(View, View.id == links.c.from_view_id)
        .where(links.c.to_view_id == view_id)
        .order_by(View.sort_order, View.id, links.c.kind, links.c.via_sort_order, links.c.via_id)
    ).all()

    payload = ViewLinks(
        view_id=view_id,
        outgoing=[
            OutgoingViewLink(
                target_view_id=row.to_view_id, target_view_name=row.view_name,
                element_ref_id=row.element_ref_id, **_via(row),
            )
            for row in outgoing
        ],
        incoming=[
            IncomingViewLink(
                source_view_id=row.from_view_id, source_view_name=row.view_name,
                element_ref_id=row.element_ref_id, **_via(row),
            )
            for row in incoming
        ],
    )
    return make_response(payload)


@router.get(
    "/{model_id}/view-links",
    response_model=ViewLinkList,
    summary="List the drill-down links of a model",
    description=(
        "Every node and connection that links to a view, ordered by `fromViewId`, `toViewId`, "
        "nodes before connections, then `id`."
    ),
)
def list_view_links(
    model_id: int,
    p: Paging = Depends(paging),
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, ArchimateModel, id=model_id)
    links = _links(model_id)
    total = db.execute(select(func.count()).select_from(links)).scalar_one()
    rows = db.execute(
        select(links)
        .order_by(links.c.from_view_id, links.c.to_view_id, links.c.kind, links.c.via_id)
        .offset(p.offset)
        .limit(p.limit)
    ).all()
    payload = ViewLinkList(
        items=[ViewLink(from_view_id=row.from_view_id, to_view_id=row.to_view_id, **_via(row)) for row in rows],
        total=total,
        limit=p.limit,
        offset=p.offset,
    )
    return make_response(payload)
