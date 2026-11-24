"""v2: model statistics, counted by the database without loading the model."""

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from app.auth import authorize
from app.database import get_db
from app.models.archimate_model import ArchimateModel
from app.models.connection import Connection
from app.models.element import Element
from app.models.node import Node
from app.models.organization import Organization
from app.models.property_definition import PropertyDefinition
from app.models.property_value import PropertyValue
from app.models.relationship import Relationship
from app.models.view import View
from app.routers._utils import etag_for, get_or_404, make_response, not_modified
from app.schemas.stats import (
    ElementStats,
    ModelStats,
    OrganizationStats,
    PropertyValueStats,
    RelationshipStats,
    ViewStats,
)
from app.services.layers import LAYER_OF, LAYERS

router = APIRouter(prefix="/models", tags=["Models"], dependencies=[Depends(authorize)])


def _count_if(condition):
    """SUM(CASE …) that is 0, not NULL, on an empty table."""
    return func.coalesce(func.sum(case((condition, 1), else_=0)), 0)


def _by_type(db: Session, column, model_column, model_id: int) -> dict[str, int]:
    rows = db.execute(
        select(column, func.count()).where(model_column == model_id).group_by(column).order_by(column)
    ).all()
    return {type_: count for type_, count in rows}


def model_stats(db: Session, model: ArchimateModel) -> ModelStats:
    model_id = model.id

    elements_by_type = _by_type(db, Element.type, Element.model_id, model_id)
    by_layer = dict.fromkeys(LAYERS, 0)
    for type_, count in elements_by_type.items():
        by_layer[LAYER_OF[type_]] += count

    relationships_by_type = _by_type(db, Relationship.type, Relationship.model_id, model_id)
    on_relationships = db.execute(
        select(func.count()).where(
            Relationship.model_id == model_id,
            or_(
                Relationship.source_relationship_id.is_not(None),
                Relationship.target_relationship_id.is_not(None),
            ),
        )
    ).scalar_one()

    views, created_views = db.execute(
        select(func.count(), _count_if(View.origin == "created")).where(View.model_id == model_id)
    ).one()
    nodes, node_links = db.execute(
        select(func.count(), _count_if(Node.view_ref_id.is_not(None))).where(Node.model_id == model_id)
    ).one()
    connections, connection_links = db.execute(
        select(func.count(), _count_if(Connection.view_ref_id.is_not(None))).where(
            Connection.model_id == model_id
        )
    ).one()

    is_folder = (
        Organization.ref_element_id.is_(None)
        & Organization.ref_relationship_id.is_(None)
        & Organization.ref_view_id.is_(None)
    )
    organization_rows, folders = db.execute(
        select(func.count(), _count_if(is_folder)).where(Organization.model_id == model_id)
    ).one()

    definitions = db.execute(
        select(func.count()).where(PropertyDefinition.model_id == model_id)
    ).scalar_one()
    # Only a value owned by the model itself carries the model's id; the
    # others are found through their definition, which belongs to the model.
    values, of_model, of_element, of_relationship, of_view = db.execute(
        select(
            func.count(),
            _count_if(PropertyValue.model_id.is_not(None)),
            _count_if(PropertyValue.element_id.is_not(None)),
            _count_if(PropertyValue.relationship_id.is_not(None)),
            _count_if(PropertyValue.view_id.is_not(None)),
        )
        .join(PropertyDefinition, PropertyDefinition.id == PropertyValue.property_definition_id)
        .where(PropertyDefinition.model_id == model_id)
    ).one()

    return ModelStats(
        model_id=model_id,
        revision=model.revision,
        elements=ElementStats(
            total=sum(elements_by_type.values()), by_type=elements_by_type, by_layer=by_layer
        ),
        relationships=RelationshipStats(
            total=sum(relationships_by_type.values()),
            by_type=relationships_by_type,
            on_relationships=on_relationships,
        ),
        views=ViewStats(
            total=views,
            nodes=nodes,
            connections=connections,
            drill_down_links=int(node_links) + int(connection_links),
            created=int(created_views),
        ),
        organizations=OrganizationStats(
            folders=int(folders), items=organization_rows - int(folders)
        ),
        property_definitions=definitions,
        property_values=PropertyValueStats(
            total=values,
            by_owner={
                "model": int(of_model),
                "element": int(of_element),
                "relationship": int(of_relationship),
                "view": int(of_view),
            },
        ),
    )


@router.get(
    "/{model_id}/stats",
    response_model=ModelStats,
    summary="Get the statistics of a model",
    description=(
        "Counts per element type, layer and relationship type, and the sizes of the views, "
        "the folder tree and the properties. `byType` lists only the types that occur; "
        "`byLayer` and `byOwner` always list every key. The response carries an `ETag` that "
        "changes with the model's `revision`; send it back in `If-None-Match` to get `304` "
        "while the model is unchanged."
    ),
)
def get_model_stats(
    model_id: int,
    request: Request,
    db: Session = Depends(get_db),
) -> Response:
    model = get_or_404(db, ArchimateModel, id=model_id)
    headers = {"ETag": etag_for(model, endpoint="stats"), "Cache-Control": "no-cache"}
    if not_modified(request, headers["ETag"]):
        return Response(status_code=304, headers=headers)
    response = make_response(model_stats(db, model))
    response.headers.update(headers)
    return response
