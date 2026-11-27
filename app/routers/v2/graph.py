"""
v2 graph helpers: questions about the elements and relationships of a model
that a client would otherwise answer by loading the whole model. The rules
are in app/services/graph.py.

All of them only read. Four use POST because their input can be a long list
of ids; app/auth.py lists them as operations for the `reader` role.
"""

import csv
import io
import re
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from sqlalchemy import select, true
from sqlalchemy.orm import Session

from app.auth import authorize
from app.config import settings
from app.database import get_db
from app.models.archimate_model import ArchimateModel
from app.models.element import Element
from app.models.organization import Organization
from app.models.view import View
from app.services.predicates import property_condition
from app.routers._utils import conditional, csv_choices, get_or_404, invalid_query, not_found_ids
from app.schemas.enums import RelationshipType
from app.schemas.graph import (
    ExpansionCountsRequest,
    ImpactRequest,
    NeighbourhoodRequest,
    SubgraphRequest,
)
from app.services import folders, graph, summaries
from app.services.layers import LAYER_LABELS, LAYER_OF, types_in_layers

router = APIRouter(prefix="/models", tags=["Graph"], dependencies=[Depends(authorize)])


def _reader(db: Session, model_id: int, body) -> graph.GraphReader:
    """A reader for the request; it evaluates the request's `property` condition, if any (BL-22)."""
    wanted = getattr(body, "property", None)
    condition = None if wanted is None else property_condition(Element, wanted.name, wanted.op, wanted.value)
    return graph.GraphReader(db, model_id, element_condition=condition)


def _filters(body, reader: graph.GraphReader | None = None) -> graph.Filters:
    """
    Rule 4 from a request body: `layers`, `elementTypes` and `property`
    together mean that all must hold.
    """
    element_types = None
    if getattr(body, "element_types", None) is not None:
        element_types = {t.value for t in body.element_types}
    if getattr(body, "layers", None) is not None:
        in_layers = types_in_layers(body.layers)
        element_types = in_layers if element_types is None else element_types & in_layers
    relationship_types = getattr(body, "relationship_types", None)
    value = lambda v: getattr(v, "value", v)  # noqa: E731
    hidden = tuple((value(r.type), value(r.source_type), value(r.target_type))
                   for r in getattr(body, "hide_relationships", None) or [])
    return graph.Filters(
        element_types=None if element_types is None else frozenset(element_types),
        relationship_types=None if relationship_types is None else frozenset(t.value for t in relationship_types),
        by_property=getattr(body, "property", None) is not None,
        hidden=hidden, end_type=reader.type_of if reader is not None and hidden else None,
    )


def _require_elements(reader: graph.GraphReader, ids, what: str = "Elements") -> list[int]:
    ids = list(dict.fromkeys(ids))
    missing = reader.missing_elements(ids)
    if missing:
        raise not_found_ids(what, missing)
    return ids


def _filtered(reader: graph.GraphReader, candidates: int, kept, rels) -> dict:
    """
    BL-30: what the filters of a request left out. `elements`: how many more
    elements the same request returns without any filter. `relationships`: how many relationships among the returned
    elements are not returned, whatever left them out.
    """
    return {
        "elements": max(0, candidates - len(kept)),
        "relationships": len(graph.relationships_of(reader, kept)) - len(rels),
    }


def _nesting(reader: graph.GraphReader, ids, rels, wanted) -> dict:
    """The `nesting` of a response: which of the elements to draw inside which (BL-31)."""
    containers = None if wanted.container_types is None else {t.value for t in wanted.container_types}
    nesting = graph.nesting(reader, ids, rels, list(dict.fromkeys(wanted.types)), containers)
    return {
        "parentOf": {str(child): parent for child, parent in sorted(nesting.parent_of.items())},
        "nestedRelationshipIds": nesting.nested,
        "hiddenRelationshipIds": nesting.hidden,
    }


def _relationship_list(db: Session, model_id: int, rels, fields: str) -> list[dict]:
    payloads = summaries.relationships(db, model_id, [rel.id for rel in rels], fields)
    return [payloads[rel.id] for rel in rels]


# ---------------------------------------------------------------------------
# HLP-1: neighbourhood
# ---------------------------------------------------------------------------

@router.post(
    "/{model_id}/graph/neighbourhood",
    summary="Get the neighbourhood of elements",
    description=(
        "The elements within `depth` hops of the seeds, and the relationships to draw between "
        "them. A hop follows one relationship; a junction is passed through within the hop, and "
        "a relationship that ends on a relationship reaches that relationship's elements. An "
        "element that `elementTypes`, `layers` or `property` leaves out is neither returned nor "
        "passed through; the seeds are always kept. With `filtered` in `include`, the response "
        "says how much the filters left out."
    ),
)
def get_neighbourhood(
    model_id: int,
    body: NeighbourhoodRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> Response:
    model = get_or_404(db, ArchimateModel, id=model_id)

    def build() -> dict:
        reader = _reader(db, model_id, body)
        seeds = _require_elements(reader, body.seeds, "Seeds")
        filters = _filters(body, reader)
        walk = {"incoming_types": body.incoming_types, "outgoing_types": body.outgoing_types}
        distance, truncated = graph.neighbourhood(
            reader, seeds, body.depth,
            direction=body.direction, filters=filters, limit=settings.max_graph_elements, **walk,
        )
        payloads = summaries.elements(db, model_id, distance, body.fields, degree="degree" in body.include)
        ordered = sorted(distance, key=lambda i: (distance[i], i))
        rels = graph.relationships_of(reader, distance, filters.relationship_ok)
        result = {
            "seeds": seeds,
            "elements": [{**payloads[i], "distance": distance[i]} for i in ordered],
            "relationships": _relationship_list(db, model_id, rels, body.fields),
            "truncated": truncated,
        }
        if body.nesting is not None:
            result["nesting"] = _nesting(reader, distance, rels, body.nesting)
        if "filtered" in body.include:
            unfiltered, _ = graph.neighbourhood(
                reader, seeds, body.depth, direction=body.direction, limit=settings.max_graph_elements, **walk
            )
            result["filtered"] = _filtered(reader, len(unfiltered), distance, rels)
        return result

    return conditional(request, model, "neighbourhood", body.model_dump(mode="json"), build)


# ---------------------------------------------------------------------------
# HLP-2: subgraph of a set
# ---------------------------------------------------------------------------

def _resolve_set(db: Session, model_id: int, reader: graph.GraphReader, body: SubgraphRequest):
    """
    The element ids a subgraph request names, by id, and the condition that
    this way of naming the set puts on the relationships (None: no condition).
    """
    if body.element_ids is not None:
        return sorted(_require_elements(reader, body.element_ids)), None
    if body.view_id is not None:
        get_or_404(db, View, id=body.view_id, model_id=model_id)
        return sorted(folders.view_elements(db, model_id, body.view_id)), None
    if body.relationship_type is not None or body.on_relationships:
        if body.on_relationships:
            rels = reader.on_relationships()
            attached_to = reader.with_something_attached()
            listed = {rel.id for rel in rels}

            def set_ok(rel) -> bool:
                return rel.id in listed or rel.id in attached_to
        else:
            wanted = body.relationship_type.value
            rels = reader.of_type(wanted)

            def set_ok(rel) -> bool:
                return rel.type == wanted
        ends = sorted({e for rel in rels for e in reader.all_end_elements(rel)})
        reader.load_types(ends)
        return [e for e in ends if reader.type_of(e) is not None], set_ok

    if body.folder_id is not None:
        folder = get_or_404(db, Organization, id=body.folder_id, model_id=model_id)
        below = folders.folders_below(db, model_id, folder.id)
        condition = Element.id.in_(folders.filed_in(model_id, "elements", below))
    elif body.element_type is not None:
        condition = Element.type == body.element_type.value
    elif body.all_elements:
        condition = true()  # 3.20.0
    else:
        condition = Element.type.in_(types_in_layers([body.layer]))
    query = select(Element.id).where(Element.model_id == model_id, condition).order_by(Element.id)
    return list(db.execute(query).scalars()), None


@router.post(
    "/{model_id}/graph/subgraph",
    summary="Get the relationships among a set of elements",
    description=(
        "The elements of a set and the relationships to draw between them. The set is named by "
        "exactly one of `elementIds`, `folderId` (everything filed in the folder and below it), "
        "`elementType`, `layer`, `viewId` (the elements the view shows), `relationshipType` (the "
        "elements at the ends of every relationship of that type; only that type is returned) or "
        "`onRelationships` (the same for the relationships that end on a relationship) or `allElements` "
        "(every element of the model, 3.20.0). "
        "`elementTypes`, `layers` and `property` narrow the set; `relationshipTypes` and "
        "`excludeRelationshipIds` narrow the relationships. With `nesting`, the response also "
        "says which elements to draw inside which; with `filtered` in `include`, how much the "
        "filters left out."
    ),
)
def get_subgraph(
    model_id: int,
    body: SubgraphRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> Response:
    model = get_or_404(db, ArchimateModel, id=model_id)
    if body.element_ids is not None and len(body.element_ids) > settings.max_graph_elements:
        from fastapi.exceptions import RequestValidationError

        raise RequestValidationError([{
            "loc": ("body", "elementIds"), "type": "value_error",
            "msg": f"at most {settings.max_graph_elements} ids may be given, got {len(body.element_ids)}.",
        }])

    def build() -> dict:
        reader = _reader(db, model_id, body)
        candidates, set_ok = _resolve_set(db, model_id, reader, body)
        filters = _filters(body, reader)
        reader.load_types(candidates)
        passing = [i for i in candidates if reader.accepts(i, filters)]
        truncated = len(passing) > settings.max_graph_elements
        ids = passing[: settings.max_graph_elements]
        excluded = set(body.exclude_relationship_ids)

        def relationship_ok(rel) -> bool:
            return filters.relationship_ok(rel) and rel.id not in excluded and (set_ok is None or set_ok(rel))

        rels = graph.relationships_of(reader, ids, relationship_ok)
        payloads = summaries.elements(db, model_id, ids, body.fields, degree="degree" in body.include)
        result = {
            "elements": [payloads[i] for i in ids],
            "relationships": _relationship_list(db, model_id, rels, body.fields),
            "truncated": truncated,
        }
        if body.nesting is not None:
            result["nesting"] = _nesting(reader, ids, rels, body.nesting)
        if "filtered" in body.include:
            result["filtered"] = _filtered(reader, len(candidates) - (len(passing) - len(ids)), ids, rels)
        return result

    return conditional(request, model, "subgraph", body.model_dump(mode="json"), build)


# ---------------------------------------------------------------------------
# HLP-3: impact and dependency analysis
# ---------------------------------------------------------------------------

def _pretty_type(element_type: Optional[str]) -> str:
    """ "BusinessActor" -> "Business Actor", as the browser writes it."""
    return re.sub(r"([a-z])([A-Z])", r"\1 \2", element_type or "")


def _impact_csv(db: Session, model_id: int, reader: graph.GraphReader, reached, delimiter: str = ",") -> Response:
    """The browser's CSV: one row per element reached, by level, then name; fields separated by `delimiter`."""
    involved = {r.element_id for r in reached} | {r.origin for r in reached}
    rows = summaries.elements(db, model_id, involved)
    ordered = sorted(reached, key=lambda r: (r.level, (rows[r.element_id]["name"] or "").casefold(), r.element_id))

    out = io.StringIO()
    writer = csv.writer(out, delimiter=delimiter, quoting=csv.QUOTE_ALL, lineterminator="\r\n")
    writer.writerow(["level", "name", "type", "layer", "via relationship", "from", "xmi identifier"])
    for r in ordered:
        element, origin = rows[r.element_id], rows[r.origin]
        writer.writerow([
            r.level,
            element["name"] or "",
            _pretty_type(element["type"]),
            LAYER_LABELS[LAYER_OF[element["type"]]],
            reader.relationship(r.via).type,
            origin["name"] or "",
            element["xmiIdentifier"],
        ])
    return Response(
        content=out.getvalue().removesuffix("\r\n"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="impact.csv"'},
    )


@router.post(
    "/{model_id}/graph/impact",
    summary="Analyse impact or dependencies",
    description=(
        "What a change of the start elements affects (`impact`), or what they depend on "
        "(`dependencies`), found breadth-first along the given relationship types in the "
        "direction a change propagates. With `Accept: text/csv` the result is a CSV file, its fields "
        "separated by `csvDelimiter` (`,` or `;`). With "
        "`relationships` in `include`, the response also has the relationships to draw between "
        "the start and the reached elements; with `nesting`, which of those elements to draw "
        "inside which."
    ),
)
def get_impact(
    model_id: int,
    body: ImpactRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> Response:
    model = get_or_404(db, ArchimateModel, id=model_id)
    as_csv = "text/csv" in request.headers.get("accept", "")

    def build():
        reader = _reader(db, model_id, body)
        starts = _require_elements(reader, body.start, "Start elements")
        types = (
            graph.DEFAULT_IMPACT_TYPES if body.relationship_types is None
            else [t.value for t in body.relationship_types]
        )
        propagation = {t.value: rule for t, rule in (body.propagation or {}).items()}
        reached, truncated = graph.impact(
            reader, starts,
            direction=body.direction, types=types, max_depth=body.max_depth,
            propagation=propagation, filters=_filters(body), limit=settings.max_graph_elements,
        )
        if as_csv:
            return _impact_csv(db, model_id, reader, reached, body.csv_delimiter)
        relationship_ids = graph.with_attached_to(reader, {r.via for r in reached})
        result = {
            "start": starts,
            "results": [
                {"elementId": r.element_id, "level": r.level, "viaRelationshipId": r.via, "fromElementId": r.origin}
                for r in sorted(reached, key=lambda r: (r.level, r.element_id))
            ],
            "maxLevel": max((r.level for r in reached), default=0),
            "truncated": truncated,
            "relationshipIds": relationship_ids,
        }
        if "relationships" in body.include or body.nesting is not None:
            # What a diagram of the result draws: of the relationships walked along (and
            # those they are attached to), the ones whose two ends are both drawn.
            shown = [*starts, *(r.element_id for r in reached)]
            walked = set(relationship_ids)
            drawn = graph.relationships_of(reader, shown, lambda rel: rel.id in walked)
            if "relationships" in body.include:
                result["relationships"] = _relationship_list(db, model_id, drawn, body.fields)
            if body.nesting is not None:
                result["nesting"] = _nesting(reader, shown, drawn, body.nesting)
        return result

    params = {**body.model_dump(mode="json"), "csv": as_csv}
    return conditional(request, model, "impact", params, build)


# ---------------------------------------------------------------------------
# HLP-4: paths between two elements
# ---------------------------------------------------------------------------

@router.get(
    "/{model_id}/graph/paths",
    summary="Find paths between two elements",
    description=(
        "Up to `k` shortest paths from one element to another, each of at most `maxLength` "
        "relationships and visiting no element twice. Shorter paths come first. Junctions are "
        "named as elements of a path. No path gives an empty list."
    ),
)
def get_paths(
    model_id: int,
    request: Request,
    from_: int = Query(..., alias="from", description="Id of the element the paths start at"),
    to: int = Query(..., description="Id of the element the paths end at"),
    max_length: int = Query(6, alias="maxLength", ge=1, le=10, description="Longest path, in relationships"),
    k: int = Query(3, ge=1, le=10, description="Number of paths wanted"),
    direction: str = Query("any", description="`any` ignores the direction of relationships; `directed` follows source to target only"),
    relationship_types: Optional[str] = Query(
        None, alias="relationshipTypes", description="Comma-separated relationship types that a path may use"
    ),
    db: Session = Depends(get_db),
) -> Response:
    model = get_or_404(db, ArchimateModel, id=model_id)
    (direction,) = csv_choices("direction", direction, ("any", "directed")) or ["any"]
    types = csv_choices("relationshipTypes", relationship_types, [t.value for t in RelationshipType])
    if from_ == to:
        raise invalid_query("to", "must differ from `from`.")

    def build() -> dict:
        reader = graph.GraphReader(db, model_id)
        _require_elements(reader, [from_, to])
        found, truncated = graph.paths(
            reader, from_, to,
            max_length=max_length, k=k, directed=direction == "directed",
            filters=graph.Filters(relationship_types=frozenset(types) if types else None),
            limit=settings.max_graph_elements,
        )
        return {
            "from": from_,
            "to": to,
            "paths": [
                {
                    "length": len(path) // 2,
                    "steps": [
                        {"elementId": step} if index % 2 == 0 else {"relationshipId": step}
                        for index, step in enumerate(path)
                    ],
                }
                for path in found
            ],
            "truncated": truncated,
        }

    params = {"from": from_, "to": to, "maxLength": max_length, "k": k, "direction": direction, "types": sorted(types)}
    return conditional(request, model, "paths", params, build)


# ---------------------------------------------------------------------------
# HLP-5: expansion counts
# ---------------------------------------------------------------------------

@router.post(
    "/{model_id}/graph/expansion-counts",
    summary="Count the neighbours that are not shown",
    description=(
        "For each of `elementIds`: how many elements one hop away are not in `visibleIds`. "
        "`total` counts in the requested `direction`; `out` and `in` are always given, and can "
        "add up to more than a `total` for `both`, since an element related both ways is one "
        "element."
    ),
)
def get_expansion_counts(
    model_id: int,
    body: ExpansionCountsRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> Response:
    model = get_or_404(db, ArchimateModel, id=model_id)

    def build() -> dict:
        reader = _reader(db, model_id, body)
        ids = _require_elements(reader, body.element_ids)
        reader.load_adjacency(ids)
        visible = set(body.visible_ids)
        filters = _filters(body, reader)
        counts = {}
        for element_id in ids:
            def count(direction: str) -> int:
                return len(graph.hidden_neighbours(reader, element_id, visible, direction=direction, filters=filters))

            entry = {"total": count(body.direction), "out": count("out"), "in": count("in")}
            if body.by_type:
                entry["byType"] = graph.hidden_by_type(reader, element_id, visible, filters=filters)
            counts[str(element_id)] = entry
        return {"counts": counts}

    return conditional(request, model, "expansion-counts", body.model_dump(mode="json"), build)
