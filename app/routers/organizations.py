"""
CRUD endpoints for the organization (folder hierarchy) within a model.
Path prefix: /models/{model_id}/organizations

GET /  returns the full nested tree built in-memory from a flat DB query.
GET /{org_id} returns the node plus its direct children only.
"""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.auth import authorize
from app.database import get_db
from app.models.archimate_model import ArchimateModel
from app.models.element import Element
from app.models.organization import Organization
from app.models.relationship import Relationship
from app.models.view import View
from app.services import created_views, versions
from app.routers._utils import bump_revision, get_or_404, make_response
from app.schemas import OrganizationCreate, OrganizationRead, OrganizationUpdate
from app.services.folders import add_counts, folders_of

router = APIRouter(
    prefix="/models",
    tags=["Organizations"],
    dependencies=[Depends(authorize)],
)


# ---------------------------------------------------------------------------
# Tree-building helpers
# ---------------------------------------------------------------------------

def _orm_to_schema(org: Organization, children: list[OrganizationRead] | None = None) -> OrganizationRead:
    """Convert an ORM Organization row into an OrganizationRead schema instance."""
    return OrganizationRead(
        id=org.id,
        model_id=org.model_id,
        parent_id=org.parent_id,
        xmi_identifier=org.xmi_identifier,
        label=org.label,
        documentation=org.documentation,
        sort_order=org.sort_order,
        ref_element_id=org.ref_element_id,
        ref_relationship_id=org.ref_relationship_id,
        ref_view_id=org.ref_view_id,
        children=children if children is not None else [],
    )


_REF_FIELDS = {
    "ref_element_id": (Element, "refElementId"),
    "ref_relationship_id": (Relationship, "refRelationshipId"),
    "ref_view_id": (View, "refViewId"),
}


def _validate_refs(db: Session, model_id: int, values: dict) -> None:
    """Whatever a leaf references must exist in the same model; a created view is not filed (BL-56)."""
    for field, (orm_class, _) in _REF_FIELDS.items():
        if values.get(field) is not None:
            found = get_or_404(db, orm_class, id=values[field], model_id=model_id)
            if orm_class is View:
                created_views.refuse_filing(found)


def _require_at_most_one_ref(values: dict) -> None:
    """A row is a folder (no reference) or a leaf (one). Mirrors chk_organizations_single_ref."""
    given = [label for field, (_, label) in _REF_FIELDS.items() if values.get(field) is not None]
    if len(given) > 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"At most one of refElementId, refRelationshipId and refViewId may be set; got {', '.join(given)}.",
        )


def _require_no_folder_cycle(db: Session, org_id: int, parent_id: int) -> None:
    """
    BL-20: a node must not move below itself or below one of its own descendants. The two would
    then be each other's ancestors, hang below no root, and vanish from the tree and the export.
    """
    seen: set[int] = set()
    current: int | None = parent_id
    while current is not None and current not in seen:
        if current == org_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="An organization node cannot be moved below itself or below one of its own descendants.",
            )
        seen.add(current)
        current = db.query(Organization.parent_id).filter(Organization.id == current).scalar()


def _build_full_tree(all_orgs: list[Organization]) -> list[OrganizationRead]:
    """
    Convert a flat list of Organization ORM rows into a fully-nested tree.

    Uses an in-memory dict to avoid recursive SQLAlchemy lazy-loading, which
    is unreliable for arbitrary tree depths. Children are sorted by sort_order.
    """
    node_map: dict[int, OrganizationRead] = {
        org.id: _orm_to_schema(org)
        for org in all_orgs
    }

    roots: list[OrganizationRead] = []
    for org in all_orgs:
        node = node_map[org.id]
        if org.parent_id is None or org.parent_id not in node_map:
            # Top-level node or dangling reference (treat as root).
            roots.append(node)
        else:
            node_map[org.parent_id].children.append(node)

    # Sort every level by sort_order.
    def _sort(nodes: list[OrganizationRead]) -> None:
        nodes.sort(key=lambda n: n.sort_order)
        for n in nodes:
            _sort(n.children)

    _sort(roots)
    return roots


# ---------------------------------------------------------------------------
# List (full tree) / create
# ---------------------------------------------------------------------------

@router.get(
    "/{model_id}/organizations",
    response_model=list[OrganizationRead],
    summary="Get the full organization tree",
    description=(
        "Returns all organization nodes for the model as a fully nested tree. "
        "Top-level folder nodes appear at the root; their children are embedded recursively. "
        "With `counts=true` every folder also has `counts: { elements, relationships, views, "
        "folders }`: what it holds at any depth. With `foldersOnly=true` the tree holds the "
        "folders only, without the items that reference elements, relationships and views."
    ),
)
def list_organizations(
    model_id: int,
    counts: bool = Query(False, description="Add the recursive content counts to every folder"),
    folders_only: bool = Query(False, alias="foldersOnly", description="Leave out the items: folders only (BL-49)"),
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, ArchimateModel, id=model_id)
    all_orgs = (
        db.query(Organization)
        .filter_by(model_id=model_id)
        .order_by(Organization.sort_order)
        .all()
    )
    tree = _build_full_tree(all_orgs)
    # Serialize list manually so aliases (camelCase) are applied.
    content = [node.model_dump(by_alias=True, mode="json") for node in tree]
    if counts:
        add_counts(content)
    if folders_only:
        content = folders_of(content)
    return JSONResponse(content=content)


@router.post(
    "/{model_id}/organizations",
    response_model=OrganizationRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create an organization node",
    description=(
        "Creates either a folder node (label set, no reference) or a leaf (exactly one "
        "of refElementId / refRelationshipId / refViewId set, label null). A leaf is "
        "deleted together with the element, relationship or view it references."
    ),
)
def create_organization(
    model_id: int,
    body: OrganizationCreate,
    db: Session = Depends(get_db),
) -> JSONResponse:
    get_or_404(db, ArchimateModel, id=model_id)
    # Validate parent_id belongs to the same model if provided.
    if body.parent_id is not None:
        get_or_404(db, Organization, id=body.parent_id, model_id=model_id)
    values = body.model_dump()
    _require_at_most_one_ref(values)
    _validate_refs(db, model_id, values)
    obj = Organization(model_id=model_id, **values)
    db.add(obj)
    bump_revision(db, model_id)
    db.commit()
    db.refresh(obj)
    return make_response(_orm_to_schema(obj), status.HTTP_201_CREATED)


# ---------------------------------------------------------------------------
# Single node (with direct children)
# ---------------------------------------------------------------------------

@router.get(
    "/{model_id}/organizations/{org_id}",
    response_model=OrganizationRead,
    summary="Get an organization node",
    description="Returns the node plus its **direct** children (one level deep, not the full subtree).",
)
def get_organization(
    model_id: int,
    org_id: int,
    db: Session = Depends(get_db),
) -> JSONResponse:
    obj = get_or_404(db, Organization, id=org_id, model_id=model_id)
    direct_children = (
        db.query(Organization)
        .filter_by(parent_id=org_id)
        .order_by(Organization.sort_order)
        .all()
    )
    schema = _orm_to_schema(obj, children=[_orm_to_schema(c) for c in direct_children])
    return make_response(schema)


@router.put(
    "/{model_id}/organizations/{org_id}",
    response_model=OrganizationRead,
    summary="Update an organization node",
    description="Setting one of refElementId / refRelationshipId / refViewId clears the other two.",
)
def update_organization(
    model_id: int,
    org_id: int,
    body: OrganizationUpdate,
    db: Session = Depends(get_db),
) -> JSONResponse:
    obj = get_or_404(db, Organization, id=org_id, model_id=model_id)
    versions.check(db, model_id, "folder" if obj.label is not None else "filing", lambda: _orm_to_schema(obj), row=obj)
    updates = body.model_dump(exclude_unset=True)
    # Validate new parent_id if being changed.
    if "parent_id" in updates and updates["parent_id"] is not None:
        get_or_404(db, Organization, id=updates["parent_id"], model_id=model_id)
        _require_no_folder_cycle(db, org_id, updates["parent_id"])
    _require_at_most_one_ref(updates)
    _validate_refs(db, model_id, updates)
    # Pointing a leaf at something else replaces what it referenced before,
    # so the caller need not clear the other kinds of reference first.
    if any(updates.get(field) is not None for field in _REF_FIELDS):
        for field in _REF_FIELDS:
            updates.setdefault(field, None)
    for field, value in updates.items():
        setattr(obj, field, value)
    bump_revision(db, model_id)
    db.commit()
    db.refresh(obj)
    # Return with fresh direct children.
    direct_children = (
        db.query(Organization)
        .filter_by(parent_id=org_id)
        .order_by(Organization.sort_order)
        .all()
    )
    schema = _orm_to_schema(obj, children=[_orm_to_schema(c) for c in direct_children])
    return make_response(schema)


@router.delete(
    "/{model_id}/organizations/{org_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an organization node",
    description="Deletes the node. All descendant nodes are also deleted (DB-level CASCADE).",
)
def delete_organization(
    model_id: int,
    org_id: int,
    db: Session = Depends(get_db),
) -> None:
    obj = get_or_404(db, Organization, id=org_id, model_id=model_id)
    versions.check(db, model_id, "folder" if obj.label is not None else "filing", lambda: _orm_to_schema(obj), row=obj)
    db.delete(obj)
    bump_revision(db, model_id)
    db.commit()
