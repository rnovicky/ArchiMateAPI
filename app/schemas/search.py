from app.schemas.common import AppBaseModel
from app.schemas.element import ElementRead
from app.schemas.relationship import RelationshipRead


class NeighbourEntry(AppBaseModel):
    """
    One hop in the graph: a relationship + whatever is on the other end.
    Usually an element, but a relationship may itself be the source/target
    of another relationship (see RelationshipRead) — in that case
    `otherRelationship` is set instead of `element`.
    """

    relationship: RelationshipRead
    element: ElementRead | None = None
    other_relationship: RelationshipRead | None = None


class NeighboursResponse(AppBaseModel):
    """
    Response for GET …/elements/{id}/neighbours.
    outgoing: element is the source of the relationship.
    incoming: element is the target of the relationship.
    """

    element_id: int
    outgoing: list[NeighbourEntry] = []
    incoming: list[NeighbourEntry] = []

