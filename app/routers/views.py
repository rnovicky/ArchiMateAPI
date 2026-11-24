"""
CRUD endpoints for views (diagrams), and their nested nodes and connections.

Path prefixes:
  /models/{model_id}/views
  /models/{model_id}/views/{view_id}/nodes
  /models/{model_id}/views/{view_id}/connections

View-level properties live in properties.py (shares the PropertyValue owner
mechanism with models/elements/relationships).
"""

from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Query as OrmQuery
from sqlalchemy.orm import Session, selectinload

from app.auth import authorize
from app.database import get_db
from app.models.archimate_model import ArchimateModel
from app.models.bendpoint import Bendpoint
from app.models.connection import Connection
from app.models.element import Element
from app.models.node import Node
from app.models.relationship import Relationship
from app.models.view import View
from app.services import created_views, versions
from app.routers._utils import (
    IDS_DESCRIPTION,
    PROPERTY_OP_DESCRIPTION,
    property_filter,
    Paging,
    bump_revision,
    commit_or_409,
    csv_ids,
    get_or_404,
    make_response,
    paging,
)
from app.schemas import (
    ConnectionCreate,
    ConnectionRead,
    ConnectionType,
    ConnectionUpdate,
    NodeCreate,
    NodeRead,
    NodeType,
    NodeUpdate,
    Point,
    ViewCreate,
    ViewList,
    ViewRead,
    ViewUpdate,
)
from app.schemas.connection import BendpointSchema
from app.schemas.style import style_from_orm, style_to_columns

router = APIRouter(
    prefix="/models",
    tags=["Views"],
    dependencies=[Depends(authorize)],
)


# ===========================================================================
# Views
# ===========================================================================

@router.get(
    "/{model_id}/views",
    response_model=ViewList,
    summary="List views",
    description=(
        "Returns the views of the model, ordered by `sortOrder`, then `id`. `elementId` and "
        "`relationshipId` keep the views that show that element or relationship, as a node, a "
        "connection or the concept of a label; `ids` keeps the views with these ids; `property`, "
        "`propertyValue` and `propertyOp` keep the views whose property meets a condition. The "
        "filters are combined with AND. `origin` (3.15.0) keeps the source views or the created ones."
    ),
)
def list_views(
    model_id: int,
    element_id: Optional[int] = Query(
        None, alias="elementId", description="Only views that show this element"
    ),
    relationship_id: Optional[int] = Query(
        None, alias="relationshipId", description="Only views that show this relationship"
    ),
    ids: Optional[str] = Query(None, description=IDS_DESCRIPTION),
    property: Optional[str] = Query(
        None, description="Name of a property; keeps the views that have it, or whose value meets `propertyValue`"
    ),
    property_value: Optional[str] = Query(None, alias="propertyValue", description="Value to compare the property with"),
    property_op: Optional[str] = Query(None, alias="propertyOp", description=PROPERTY_OP_DESCRIPTION),
    origin: Optional[Literal["source", "created"]] = Query(
        None, description="BL-56 (3.15.0): only the views of the model's source, or only the created ones"),
    p: Paging = Depends(paging),
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, ArchimateModel, id=model_id)
    q = db.query(View).filter(View.model_id == model_id)
    if origin is not None:
        q = q.filter(View.origin == origin)
    condition = property_filter(View, property, property_value, property_op)
    if condition is not None:
        q = q.filter(condition)
    if element_id is not None:
        q = q.filter(View.id.in_(
            select(Node.view_id).where(
                Node.model_id == model_id,
                or_(Node.element_ref_id == element_id, Node.concept_ref_element_id == element_id),
            )
        ))
    if relationship_id is not None:
        q = q.filter(or_(
            View.id.in_(
                select(Connection.view_id).where(
                    Connection.model_id == model_id,
                    Connection.relationship_ref_id == relationship_id,
                )
            ),
            View.id.in_(
                select(Node.view_id).where(
                    Node.model_id == model_id,
                    Node.concept_ref_relationship_id == relationship_id,
                )
            ),
        ))
    wanted = csv_ids("ids", ids)
    if wanted is not None:
        q = q.filter(View.id.in_(wanted))
    total = q.count()
    rows = q.order_by(View.sort_order, View.id).offset(p.offset).limit(p.limit).all()
    payload = ViewList(
        items=[ViewRead.model_validate(r) for r in rows],
        total=total,
        limit=p.limit,
        offset=p.offset,
    )
    return make_response(payload)


@router.post(
    "/{model_id}/views",
    response_model=ViewRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a view",
    description=(
        "Since 3.15.0 (BL-56) a view made here is a *created view* (`origin: created`): a model linked to a "
        "file allows it, the next update from the source keeps it, and an export holds it only with "
        "`include=created`. `content` gives its nodes and connections, written with it in one transaction "
        "(as `PUT …/content`); `basedOn` names the source view it copies. `xmiIdentifier` may be left out."
    ),
)
def create_view(
    model_id: int,
    body: ViewCreate,
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, ArchimateModel, id=model_id)
    values = body.model_dump(exclude={"content"})
    if body.recipe is not None:
        # 3.22.0: a recipe holds no drawing
        if body.content is not None or body.based_on is not None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                                "A recipe has no content and copies no view: give recipe, or content (and basedOn).")
        values["recipe"] = created_views.clean_recipe(body.recipe)
    values["xmi_identifier"] = values["xmi_identifier"] or created_views.new_identifier()
    obj = View(model_id=model_id, **values)
    created_views.stamp(obj)
    db.add(obj)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"A view with xmiIdentifier '{values['xmi_identifier']}' already exists in this model.")
    if body.content is not None:
        created_views.save_content(db, model_id, obj, body.content, op="createContent")
    bump_revision(db, model_id)
    commit_or_409(db, f"A view, node or connection with this xmiIdentifier ('{values['xmi_identifier']}' "
                      "or one of the content's) already exists in this model.")
    db.refresh(obj)
    return make_response(ViewRead.model_validate(obj), status.HTTP_201_CREATED)


@router.get(
    "/{model_id}/views/{view_id}",
    response_model=ViewRead,
    summary="Get a view",
    description="Returns the view including its property values. Fetch nodes/connections from the nested endpoints.",
)
def get_view(
    model_id: int,
    view_id: int,
    db: Session = Depends(get_db),
) -> JSONResponse:
    obj = get_or_404(db, View, id=view_id, model_id=model_id)
    return make_response(ViewRead.model_validate(obj))


@router.put(
    "/{model_id}/views/{view_id}",
    response_model=ViewRead,
    summary="Update a view",
)
def update_view(
    model_id: int,
    view_id: int,
    body: ViewUpdate,
    db: Session = Depends(get_db),
) -> JSONResponse:
    obj = get_or_404(db, View, id=view_id, model_id=model_id)
    versions.check(db, model_id, "view", lambda: ViewRead.model_validate(obj), row=obj)
    changes = body.model_dump(exclude_unset=True)
    created_views.refuse_source_change(db, obj, changes)  # 3.23.0: a source view: its name, on a model mastered here
    if "recipe" in changes:
        changes["recipe"] = created_views.check_recipe_change(obj, changes["recipe"])
    for field, value in changes.items():
        setattr(obj, field, value)
    bump_revision(db, model_id)
    commit_or_409(db, "A view with this xmiIdentifier already exists in this model.")
    db.refresh(obj)
    return make_response(ViewRead.model_validate(obj))


@router.delete(
    "/{model_id}/views/{view_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a view",
    description="Deletes the view and cascades to all of its nodes, connections, bendpoints, and property values.",
)
def delete_view(
    model_id: int,
    view_id: int,
    db: Session = Depends(get_db),
) -> None:
    obj = get_or_404(db, View, id=view_id, model_id=model_id)
    created_views.refuse_source_change(db, obj)  # 3.23.0: a source view is deleted on a model mastered here
    versions.check(db, model_id, "view", lambda: ViewRead.model_validate(obj), row=obj)
    db.delete(obj)
    bump_revision(db, model_id)
    db.commit()


# ===========================================================================
# Nodes
# ===========================================================================

def _node_to_schema(node: Node, children: list[NodeRead] | None = None) -> NodeRead:
    return NodeRead(
        id=node.id,
        model_id=node.model_id,
        view_id=node.view_id,
        parent_node_id=node.parent_node_id,
        xmi_identifier=node.xmi_identifier,
        type=node.type,
        x=node.x,
        y=node.y,
        w=node.w,
        h=node.h,
        element_ref_id=node.element_ref_id,
        concept_ref_element_id=node.concept_ref_element_id,
        concept_ref_relationship_id=node.concept_ref_relationship_id,
        xpath_part=node.xpath_part,
        label=node.label,
        documentation=node.documentation,
        view_ref_id=node.view_ref_id,
        sort_order=node.sort_order,
        style=style_from_orm(node),
        children=children if children is not None else [],
    )


def build_node_tree(all_nodes: list[Node]) -> list[NodeRead]:
    """Convert a flat list of Node ORM rows into a fully-nested tree, mirroring
    the organizations tree builder (see organizations.py)."""
    node_map: dict[int, NodeRead] = {n.id: _node_to_schema(n) for n in all_nodes}

    roots: list[NodeRead] = []
    for n in all_nodes:
        node = node_map[n.id]
        if n.parent_node_id is None or n.parent_node_id not in node_map:
            roots.append(node)
        else:
            node_map[n.parent_node_id].children.append(node)

    def _sort(nodes: list[NodeRead]) -> None:
        nodes.sort(key=lambda x: x.sort_order)
        for n in nodes:
            _sort(n.children)

    _sort(roots)
    return roots


def load_node_tree(db: Session, view_id: int) -> list[NodeRead]:
    """The complete node tree of a view, from one query."""
    all_nodes = (
        db.query(Node)
        .filter_by(view_id=view_id)
        .order_by(Node.sort_order, Node.id)
        .all()
    )
    return build_node_tree(all_nodes)


_LABEL_ONLY_FIELDS = {
    "concept_ref_element_id": "conceptRefElementId",
    "concept_ref_relationship_id": "conceptRefRelationshipId",
    "xpath_part": "xpathPart",
}


def _require_label_for_concept_ref(node_type: str, values: dict) -> None:
    """
    The XSD declares conceptRef and xpathPart on Label nodes only. On any
    other node they could be stored but not exported as valid XML.
    """
    if node_type == NodeType.Label.value:
        return
    given = [label for field, label in _LABEL_ONLY_FIELDS.items() if values.get(field) is not None]
    if given:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{', '.join(given)} may be set only when type is 'Label'; this node is '{node_type}'.",
        )


def _validate_node_refs(db: Session, model_id: int, view_id: int, values: dict) -> None:
    """Validate FK references supplied for a node create/update payload."""
    if values.get("parent_node_id") is not None:
        get_or_404(db, Node, id=values["parent_node_id"], view_id=view_id)
    if values.get("element_ref_id") is not None:
        get_or_404(db, Element, id=values["element_ref_id"], model_id=model_id)
    if values.get("concept_ref_element_id") is not None:
        get_or_404(db, Element, id=values["concept_ref_element_id"], model_id=model_id)
    if values.get("concept_ref_relationship_id") is not None:
        get_or_404(db, Relationship, id=values["concept_ref_relationship_id"], model_id=model_id)
    if values.get("view_ref_id") is not None:
        get_or_404(db, View, id=values["view_ref_id"], model_id=model_id)


@router.get(
    "/{model_id}/views/{view_id}/nodes",
    response_model=list[NodeRead],
    summary="Get the node tree for a view",
    description="Returns all top-level nodes with their full nested `children` subtree.",
)
def list_nodes(
    model_id: int,
    view_id: int,
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, View, id=view_id, model_id=model_id)
    tree = load_node_tree(db, view_id)
    content = [n.model_dump(by_alias=True, mode="json") for n in tree]
    return JSONResponse(content=content)


@router.post(
    "/{model_id}/views/{view_id}/nodes",
    response_model=NodeRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a node",
    description="Set `parentNodeId` to nest this node inside an existing Container or Element node; omit for a top-level node.",
)
def create_node(
    model_id: int,
    view_id: int,
    body: NodeCreate,
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, View, id=view_id, model_id=model_id)
    values = body.model_dump(exclude={"style"})
    _validate_node_refs(db, model_id, view_id, values)
    if body.type == NodeType.Element and body.element_ref_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="elementRefId is required when type is 'Element'.",
        )
    _require_label_for_concept_ref(body.type.value, values)

    values.update(style_to_columns(body.style))
    obj = Node(model_id=model_id, view_id=view_id, **values)
    db.add(obj)
    bump_revision(db, model_id)
    commit_or_409(db, f"A node with xmiIdentifier '{body.xmi_identifier}' already exists in this model.")
    db.refresh(obj)
    return make_response(_node_to_schema(obj), status.HTTP_201_CREATED)


@router.get(
    "/{model_id}/views/{view_id}/nodes/{node_id}",
    response_model=NodeRead,
    summary="Get a node",
    description="Returns the node plus its direct children only (one level deep).",
)
def get_node(
    model_id: int,
    view_id: int,
    node_id: int,
    db: Session = Depends(get_db),
) -> JSONResponse:
    obj = get_or_404(db, Node, id=node_id, view_id=view_id, model_id=model_id)
    direct_children = (
        db.query(Node)
        .filter_by(parent_node_id=node_id)
        .order_by(Node.sort_order)
        .all()
    )
    schema = _node_to_schema(obj, children=[_node_to_schema(c) for c in direct_children])
    return make_response(schema)


@router.put(
    "/{model_id}/views/{view_id}/nodes/{node_id}",
    response_model=NodeRead,
    summary="Update a node",
)
def update_node(
    model_id: int,
    view_id: int,
    node_id: int,
    body: NodeUpdate,
    db: Session = Depends(get_db),
) -> JSONResponse:
    obj = get_or_404(db, Node, id=node_id, view_id=view_id, model_id=model_id)
    versions.check(db, model_id, "node", lambda: _node_to_schema(obj), row=obj)
    updates = body.model_dump(exclude_unset=True, exclude={"style"})
    _validate_node_refs(db, model_id, view_id, updates)
    if updates.get("type") == NodeType.Element.value and updates.get("element_ref_id") is None and obj.element_ref_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="elementRefId is required when type is 'Element'.",
        )
    # Judge the node as it will be after the update.
    _require_label_for_concept_ref(
        updates.get("type", obj.type),
        {field: updates.get(field, getattr(obj, field)) for field in _LABEL_ONLY_FIELDS},
    )
    for field, value in updates.items():
        setattr(obj, field, value)
    if "style" in body.model_fields_set:
        for col, val in style_to_columns(body.style).items():
            setattr(obj, col, val)
    bump_revision(db, model_id)
    commit_or_409(db, "A node with this xmiIdentifier already exists in this model.")
    db.refresh(obj)
    direct_children = (
        db.query(Node)
        .filter_by(parent_node_id=node_id)
        .order_by(Node.sort_order)
        .all()
    )
    schema = _node_to_schema(obj, children=[_node_to_schema(c) for c in direct_children])
    return make_response(schema)


@router.delete(
    "/{model_id}/views/{view_id}/nodes/{node_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a node",
    description="Deletes the node, all of its descendant nodes, and any connections referencing it as source or target.",
)
def delete_node(
    model_id: int,
    view_id: int,
    node_id: int,
    db: Session = Depends(get_db),
) -> None:
    obj = get_or_404(db, Node, id=node_id, view_id=view_id, model_id=model_id)
    versions.check(db, model_id, "node", lambda: _node_to_schema(obj), row=obj)
    db.delete(obj)
    bump_revision(db, model_id)
    db.commit()


# ===========================================================================
# Connections
# ===========================================================================

def connections_of_view(db: Session, view_id: int) -> OrmQuery:
    """
    The connections of a view in their fixed order, bendpoints loaded with
    them in one further query instead of one query per connection.
    """
    return (
        db.query(Connection)
        .options(selectinload(Connection.bendpoints))
        .filter_by(view_id=view_id)
        .order_by(Connection.sort_order, Connection.id)
    )


def connection_to_schema(conn: Connection) -> ConnectionRead:
    source_attachment = None
    if conn.source_attachment_x is not None:
        source_attachment = Point(x=conn.source_attachment_x, y=conn.source_attachment_y)
    target_attachment = None
    if conn.target_attachment_x is not None:
        target_attachment = Point(x=conn.target_attachment_x, y=conn.target_attachment_y)

    bendpoints = sorted(conn.bendpoints, key=lambda bp: bp.sort_order)

    return ConnectionRead(
        id=conn.id,
        model_id=conn.model_id,
        view_id=conn.view_id,
        xmi_identifier=conn.xmi_identifier,
        type=conn.type,
        source_node_id=conn.source_node_id,
        target_node_id=conn.target_node_id,
        source_connection_id=conn.source_connection_id,
        target_connection_id=conn.target_connection_id,
        relationship_ref_id=conn.relationship_ref_id,
        label=conn.label,
        documentation=conn.documentation,
        source_attachment=source_attachment,
        target_attachment=target_attachment,
        view_ref_id=conn.view_ref_id,
        sort_order=conn.sort_order,
        style=style_from_orm(conn),
        bendpoints=[BendpointSchema(x=bp.x, y=bp.y) for bp in bendpoints],
    )


def _validate_connection_refs(db: Session, model_id: int, view_id: int, values: dict) -> None:
    if values.get("source_node_id") is not None:
        get_or_404(db, Node, id=values["source_node_id"], view_id=view_id)
    if values.get("target_node_id") is not None:
        get_or_404(db, Node, id=values["target_node_id"], view_id=view_id)
    # A connection may end on another connection of the same view only.
    if values.get("source_connection_id") is not None:
        get_or_404(db, Connection, id=values["source_connection_id"], view_id=view_id)
    if values.get("target_connection_id") is not None:
        get_or_404(db, Connection, id=values["target_connection_id"], view_id=view_id)
    if values.get("relationship_ref_id") is not None:
        get_or_404(db, Relationship, id=values["relationship_ref_id"], model_id=model_id)
    if values.get("view_ref_id") is not None:
        get_or_404(db, View, id=values["view_ref_id"], model_id=model_id)


def _require_valid_ends(conn_type: str, ends: dict) -> None:
    """
    Each end is a node or a connection, never both; anything but a Line needs
    both ends and a relationship. Mirrors chk_connections_endpoints.
    """
    for end in ("source", "target"):
        if ends.get(f"{end}_node_id") is not None and ends.get(f"{end}_connection_id") is not None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Only one of {end}NodeId and {end}ConnectionId may be set.",
            )
    if conn_type == ConnectionType.Line.value:
        return
    missing = [
        f"{end}NodeId or {end}ConnectionId"
        for end in ("source", "target")
        if ends.get(f"{end}_node_id") is None and ends.get(f"{end}_connection_id") is None
    ]
    if ends.get("relationship_ref_id") is None:
        missing.append("relationshipRefId")
    if missing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Required unless type is 'Line': {'; '.join(missing)}.",
        )


def _require_no_connection_cycle(db: Session, connection_id: int, ends: dict) -> None:
    """A connection must not end on itself, directly or through other connections."""
    to_visit = [ends.get("source_connection_id"), ends.get("target_connection_id")]
    seen: set[int] = set()
    while to_visit:
        current = to_visit.pop()
        if current is None or current in seen:
            continue
        if current == connection_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A connection must not end on itself, directly or through other connections.",
            )
        seen.add(current)
        row = (
            db.query(Connection.source_connection_id, Connection.target_connection_id)
            .filter(Connection.id == current)
            .first()
        )
        if row is not None:
            to_visit.extend(row)


_END_FIELDS = ("source_node_id", "source_connection_id", "target_node_id", "target_connection_id")


@router.post(
    "/{model_id}/views/{view_id}/connections",
    response_model=ConnectionRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a connection",
    description=(
        "Each end is a node (`sourceNodeId`, `targetNodeId`) or another connection of the "
        "same view (`sourceConnectionId`, `targetConnectionId`), never both. Ends reference "
        "nodes and connections, not elements and relationships. Both ends and "
        "`relationshipRefId` are required unless `type` is `Line`."
    ),
)
def create_connection(
    model_id: int,
    view_id: int,
    body: ConnectionCreate,
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, View, id=view_id, model_id=model_id)

    values = body.model_dump(exclude={"style", "bendpoints", "source_attachment", "target_attachment"})
    _require_valid_ends(body.type.value, values)
    _validate_connection_refs(db, model_id, view_id, values)
    values.update(style_to_columns(body.style))
    values["source_attachment_x"] = body.source_attachment.x if body.source_attachment else None
    values["source_attachment_y"] = body.source_attachment.y if body.source_attachment else None
    values["target_attachment_x"] = body.target_attachment.x if body.target_attachment else None
    values["target_attachment_y"] = body.target_attachment.y if body.target_attachment else None

    obj = Connection(model_id=model_id, view_id=view_id, **values)
    obj.bendpoints = [
        Bendpoint(x=bp.x, y=bp.y, sort_order=i) for i, bp in enumerate(body.bendpoints)
    ]
    db.add(obj)
    bump_revision(db, model_id)
    commit_or_409(db, f"A connection with xmiIdentifier '{body.xmi_identifier}' already exists in this model.")
    db.refresh(obj)
    return make_response(connection_to_schema(obj), status.HTTP_201_CREATED)


@router.get(
    "/{model_id}/views/{view_id}/connections/{connection_id}",
    response_model=ConnectionRead,
    summary="Get a connection",
)
def get_connection(
    model_id: int,
    view_id: int,
    connection_id: int,
    db: Session = Depends(get_db),
) -> JSONResponse:
    obj = get_or_404(db, Connection, id=connection_id, view_id=view_id, model_id=model_id)
    return make_response(connection_to_schema(obj))


@router.put(
    "/{model_id}/views/{view_id}/connections/{connection_id}",
    response_model=ConnectionRead,
    summary="Update a connection",
    description=(
        "If `bendpoints` is supplied, it replaces the full ordered waypoint list. Setting "
        "`sourceConnectionId` clears `sourceNodeId` and the other way round; likewise for the target."
    ),
)
def update_connection(
    model_id: int,
    view_id: int,
    connection_id: int,
    body: ConnectionUpdate,
    db: Session = Depends(get_db),
) -> JSONResponse:
    obj = get_or_404(db, Connection, id=connection_id, view_id=view_id, model_id=model_id)
    versions.check(db, model_id, "connection", lambda: connection_to_schema(obj), row=obj)
    fields_set = body.model_fields_set
    updates = body.model_dump(
        exclude_unset=True,
        exclude={"style", "bendpoints", "source_attachment", "target_attachment"},
    )
    # Giving an end as one kind replaces the other kind on that end, unless
    # the caller set both, which is then rejected below.
    for end in ("source", "target"):
        node, conn = f"{end}_node_id", f"{end}_connection_id"
        if updates.get(node) is not None and conn not in updates:
            updates[conn] = None
        elif updates.get(conn) is not None and node not in updates:
            updates[node] = None

    _validate_connection_refs(db, model_id, view_id, updates)
    # Judge the connection as it will be after the update.
    final = {
        field: updates.get(field, getattr(obj, field))
        for field in (*_END_FIELDS, "relationship_ref_id")
    }
    _require_valid_ends(updates.get("type", obj.type), final)
    _require_no_connection_cycle(db, obj.id, final)
    for field, value in updates.items():
        setattr(obj, field, value)

    if "style" in fields_set:
        for col, val in style_to_columns(body.style).items():
            setattr(obj, col, val)
    if "source_attachment" in fields_set:
        obj.source_attachment_x = body.source_attachment.x if body.source_attachment else None
        obj.source_attachment_y = body.source_attachment.y if body.source_attachment else None
    if "target_attachment" in fields_set:
        obj.target_attachment_x = body.target_attachment.x if body.target_attachment else None
        obj.target_attachment_y = body.target_attachment.y if body.target_attachment else None
    if "bendpoints" in fields_set:
        obj.bendpoints = [
            Bendpoint(x=bp.x, y=bp.y, sort_order=i)
            for i, bp in enumerate(body.bendpoints or [])
        ]

    bump_revision(db, model_id)
    commit_or_409(db, "A connection with this xmiIdentifier already exists in this model.")
    db.refresh(obj)
    return make_response(connection_to_schema(obj))


@router.delete(
    "/{model_id}/views/{view_id}/connections/{connection_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a connection",
    description="Deletes the connection, its bendpoints, and every connection that ends on it.",
)
def delete_connection(
    model_id: int,
    view_id: int,
    connection_id: int,
    db: Session = Depends(get_db),
) -> None:
    obj = get_or_404(db, Connection, id=connection_id, view_id=view_id, model_id=model_id)
    versions.check(db, model_id, "connection", lambda: connection_to_schema(obj), row=obj)
    db.delete(obj)
    bump_revision(db, model_id)
    db.commit()
