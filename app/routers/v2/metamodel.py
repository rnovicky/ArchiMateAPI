"""
v2: the ArchiMate metamodel as this API uses it (BL-50): the layer of every
element type, the relationship types, and how the impact analysis lets a
change propagate along each of them; and which relationships ArchiMate
allows between two concepts (BL-51). Fixed data, the same for every model.
"""

from typing import Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from app.auth import authorize
from app.routers._utils import invalid_query
from app.schemas.enums import RelationshipType
from app.services import rules
from app.services.graph import DEFAULT_IMPACT_TYPES, PROPAGATION
from app.services.layers import LAYER_LABELS, LAYERS

router = APIRouter(tags=["Metamodel"], dependencies=[Depends(authorize)])


@router.get(
    "/metamodel",
    summary="Get the ArchiMate metamodel the API uses",
    description=(
        "The layers with their element types (the `layers` filters and the statistics use these keys), "
        "the relationship types, and the impact analysis's defaults: how a change propagates along each "
        "relationship type, and which types it follows when the request names none. Any role may call it."
    ),
)
def get_metamodel() -> JSONResponse:
    return JSONResponse({
        "layers": [
            {"key": key, "label": LAYER_LABELS[key], "elementTypes": [t.value for t in types]}
            for key, types in LAYERS.items()
        ],
        "relationshipTypes": [t.value for t in RelationshipType],
        "impact": {
            "propagation": {t.value: PROPAGATION.get(t.value, "both") for t in RelationshipType},
            "defaultRelationshipTypes": list(DEFAULT_IMPACT_TYPES),
        },
    })


_CONCEPT_DESCRIPTION = "An element type, or `Relationship` for a relationship as the end of another one"


def _concept(name: str, value: Optional[str]) -> Optional[str]:
    if value is not None and value not in rules.CONCEPTS:
        raise invalid_query(name, f"must be an element type or {rules.RELATIONSHIP!r}.")
    return value


@router.get(
    "/metamodel/relationships",
    summary="Get the relationships ArchiMate allows between two concepts",
    description=(
        "The table of Appendix B of the ArchiMate 3.2 specification, as Archi has it: which relationship "
        "types may go from a source concept to a target concept. A concept is an element type, or "
        "`Relationship` for a relationship that is the source or target of another one. With `source` "
        "and `target`: `{ source, target, allowed }`. With one of them: every concept on the other side "
        "with what it allows (`targets` or `sources`; concepts that allow nothing are left out). With "
        "neither: the whole table as `rules: { source: { target: [types] } }`. Types are listed in the "
        "order of `relationshipTypes` of `GET /metamodel`. Any role may call it."
    ),
)
def get_relationship_rules(
    source: Optional[str] = Query(None, description=_CONCEPT_DESCRIPTION),
    target: Optional[str] = Query(None, description=_CONCEPT_DESCRIPTION),
) -> JSONResponse:
    source, target = _concept("source", source), _concept("target", target)
    if source and target:
        return JSONResponse({"source": source, "target": target, "allowed": list(rules.allowed(source, target))})
    if source:
        found = {t: list(rules.allowed(source, t)) for t in rules.CONCEPTS}
        return JSONResponse({"source": source, "targets": {t: v for t, v in found.items() if v}})
    if target:
        found = {s: list(rules.allowed(s, target)) for s in rules.CONCEPTS}
        return JSONResponse({"target": target, "sources": {s: v for s, v in found.items() if v}})
    table = {s: {t: list(rules.allowed(s, t)) for t in rules.CONCEPTS if rules.allowed(s, t)} for s in rules.CONCEPTS}
    return JSONResponse({"concepts": list(rules.CONCEPTS), "rules": table})
