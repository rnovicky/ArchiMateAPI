"""
A model's snapshot (3.14.0): everything an offline copy of the ArchiMate
Browser needs to show one model without the API, in one answer and so from
one state of the database.

The parts are the API's own answers, built by the code that builds them for
their endpoints, so that the copy shows what the API would:

* `model`, `elements`, `relationships`, `views`, `propertyDefinitions`,
  `modelProperties`, `metadata`: as their GET endpoints return them, complete
  (elements and relationships with their properties), every list by the
  endpoint's order;
* `viewContents`: per view id, `nodes` and `connections` as
  `GET …/views/{id}/content` returns them;
* `organizations`: the folder tree as `GET …/organizations`, with the items,
  without counts;
* `stats`: `GET …/stats`; `propertyIndex`: `GET …/properties/index` for
  elements with up to 1000 values per property;
* `quality`: per check, every item `GET …/analysis/quality` finds (the
  report depends on nothing but the model).

What a client asks with parameters (lists by type, the search, the graph
helpers, folder contents and paths, the views of an item) it works out from
these, as the Browser's offline copy does (its js/offline/).
"""

from __future__ import annotations

import datetime
from collections import Counter

from sqlalchemy.orm import Session

from app import context
from app.models.archimate_model import ArchimateModel
from app.models.element import Element
from app.models.model_metadata import ModelMetadata
from app.models.organization import Organization
from app.models.property_definition import PropertyDefinition
from app.models.property_value import PropertyValue
from app.models.relationship import Relationship
from app.models.view import View
from app.routers.organizations import _build_full_tree
from app.routers.properties import _PROP_LOAD
from app.routers.v2.helpers import property_index
from app.routers.v2.stats import model_stats
from app.routers.views import connection_to_schema, connections_of_view, load_node_tree
from app.schemas import ModelMetadataRead, ModelRead, PropertyDefinitionRead, PropertyValueRead, ViewRead
from app.services import quality, summaries
from app.services.layers import LAYER_OF, LAYERS
from app.version import APP_VERSION

FORMAT = "archimate-api-snapshot"
FORMAT_VERSION = 1


def _json(schema) -> dict:
    return schema.model_dump(by_alias=True, mode="json")


def build(db: Session, model: ArchimateModel) -> dict:
    model_id = model.id
    element_ids = [i for (i,) in db.query(Element.id).filter(Element.model_id == model_id).order_by(Element.id)]
    relationship_ids = [
        i for (i,) in db.query(Relationship.id).filter(Relationship.model_id == model_id).order_by(Relationship.id)
    ]
    elements = summaries.elements(db, model_id, element_ids, "full")
    relationships = summaries.relationships(db, model_id, relationship_ids, "full")
    views = db.query(View).filter(View.model_id == model_id).order_by(View.sort_order, View.id).all()
    folders = db.query(Organization).filter_by(model_id=model_id).order_by(Organization.sort_order).all()
    model_properties = (
        db.query(PropertyValue).filter_by(model_id=model_id).options(*_PROP_LOAD).order_by(PropertyValue.id).all()
    )
    return {
        "format": FORMAT,
        "formatVersion": FORMAT_VERSION,
        "apiVersion": APP_VERSION,
        "exportedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "exportedBy": context.current().user,
        "model": _json(ModelRead.model_validate(model)),
        "elements": [elements[i] for i in element_ids if i in elements],
        "relationships": [relationships[i] for i in relationship_ids if i in relationships],
        "views": [_json(ViewRead.model_validate(v)) for v in views],
        "viewContents": {
            str(v.id): {
                "nodes": [_json(n) for n in load_node_tree(db, v.id)],
                "connections": [_json(connection_to_schema(c)) for c in connections_of_view(db, v.id).all()],
            }
            for v in views
        },
        "organizations": [_json(node) for node in _build_full_tree(folders)],
        "propertyDefinitions": [
            _json(PropertyDefinitionRead.model_validate(d))
            for d in db.query(PropertyDefinition).filter_by(model_id=model_id).order_by(PropertyDefinition.id)
        ],
        "modelProperties": [_json(PropertyValueRead.model_validate(p)) for p in model_properties],
        "metadata": [
            _json(ModelMetadataRead.model_validate(m))
            for m in db.query(ModelMetadata).filter_by(model_id=model_id).order_by(ModelMetadata.sort_order)
        ],
        "stats": _json(model_stats(db, model)),
        "propertyIndex": property_index(db, model_id, "element", 1000),
        "quality": {check: quality.RUN[check](db, model_id) for check in quality.CHECKS},
    }


# ---------------------------------------------------------------- part of a model (3.19.0, BR-24)

def scoped(full: dict, folder_id: int | None, view_ids: list[int]) -> dict:
    """
    The snapshot of a part of a model (BR-24, the Browser's offline copy of a folder or some views): what is
    filed in the folder (and below it) and the given views; the elements and relationships the kept views
    show; the ends of every kept relationship; and the relationships among the kept elements. The folder
    tree keeps the folders on the way to what is kept. `stats` and `propertyIndex` are of the part; the
    `quality` items are the whole model's report restricted to the part (an element "in no view" is in no
    view of the model). `scope` says what was asked for.
    """
    elements: set[int] = set()
    relationships: set[int] = set()
    views: set[int] = set(view_ids)

    def gather(node: dict) -> None:
        if node.get("refElementId") is not None:
            elements.add(node["refElementId"])
        if node.get("refRelationshipId") is not None:
            relationships.add(node["refRelationshipId"])
        if node.get("refViewId") is not None:
            views.add(node["refViewId"])
        for child in node.get("children") or []:
            gather(child)

    def find(nodes: list[dict]) -> dict | None:
        for node in nodes:
            if node["id"] == folder_id:
                return node
            hit = find(node.get("children") or [])
            if hit is not None:
                return hit
        return None

    if folder_id is not None:
        gather(find(full["organizations"]) or {})

    def shown(nodes: list[dict]) -> None:
        """What the nodes of a kept view show."""
        for n in nodes:
            for key, into in (("elementRefId", elements), ("conceptRefElementId", elements),
                              ("conceptRefRelationshipId", relationships)):
                if n.get(key) is not None:
                    into.add(n[key])
            shown(n.get("children") or [])

    for v in views:
        content = full["viewContents"].get(str(v), {"nodes": [], "connections": []})
        shown(content["nodes"])
        relationships.update(c["relationshipRefId"] for c in content["connections"] if c.get("relationshipRefId") is not None)

    # the ends of the kept relationships, and the relationships among the kept elements, until nothing is added
    ends = (("sourceElementId", "sourceRelationshipId"), ("targetElementId", "targetRelationshipId"))
    known = {r["id"] for r in full["relationships"]}
    changed = True
    while changed:
        changed = False
        for r in full["relationships"]:
            if r["id"] in relationships:
                for e, rel in ends:
                    if r[e] is not None and r[e] not in elements:
                        elements.add(r[e])
                        changed = True
                    elif r[rel] is not None and r[rel] not in relationships and r[rel] in known:
                        relationships.add(r[rel])
                        changed = True
            elif all((r[e] in elements) if r[e] is not None else (r[rel] in relationships) for e, rel in ends):
                relationships.add(r["id"])
                changed = True

    def prune(nodes: list[dict]) -> list[dict]:
        """The folder tree with what is kept, and the folders on the way to it."""
        kept = []
        for n in nodes:
            if n.get("refElementId") is not None:
                keep = n["refElementId"] in elements
            elif n.get("refRelationshipId") is not None:
                keep = n["refRelationshipId"] in relationships
            elif n.get("refViewId") is not None:
                keep = n["refViewId"] in views
            else:  # a folder
                children = prune(n.get("children") or [])
                if children:
                    kept.append({**n, "children": children})
                continue
            if keep:
                kept.append(n)
        return kept

    part = {
        **full,
        "scope": {"folderId": folder_id, "viewIds": sorted(view_ids)},
        "elements": [e for e in full["elements"] if e["id"] in elements],
        "relationships": [r for r in full["relationships"] if r["id"] in relationships],
        "views": [v for v in full["views"] if v["id"] in views],
        "viewContents": {k: c for k, c in full["viewContents"].items() if int(k) in views},
        "organizations": prune(full["organizations"]),
    }
    part["stats"] = _stats_of(part, full["stats"])
    part["propertyIndex"] = _property_index_of(part["elements"], full["propertyIndex"])
    part["quality"] = _quality_of(full["quality"], elements, relationships, views)
    return part


def _by_type(items: list[dict]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in items:
        counts[item["type"]] = counts.get(item["type"], 0) + 1
    return dict(sorted(counts.items()))


def _stats_of(part: dict, whole: dict) -> dict:
    """GET …/stats of the part, worked out from it (the same fields)."""
    elements = _by_type(part["elements"])
    by_layer = dict.fromkeys(LAYERS, 0)
    for type_, count in elements.items():
        by_layer[LAYER_OF[type_]] += count
    totals = {"nodes": 0, "connections": 0, "links": 0, "folders": 0, "items": 0}

    def nodes(list_: list[dict]) -> None:
        for n in list_:
            totals["nodes"] += 1
            totals["links"] += n.get("viewRefId") is not None
            nodes(n.get("children") or [])

    for content in part["viewContents"].values():
        nodes(content["nodes"])
        totals["connections"] += len(content["connections"])
        totals["links"] += sum(c.get("viewRefId") is not None for c in content["connections"])

    def tree(list_: list[dict]) -> None:
        for n in list_:
            is_folder = n.get("refElementId") is None and n.get("refRelationshipId") is None and n.get("refViewId") is None
            totals["folders" if is_folder else "items"] += 1
            tree(n.get("children") or [])

    tree(part["organizations"])
    owners = {"model": len(part["modelProperties"]),
              "element": sum(len(e.get("properties") or []) for e in part["elements"]),
              "relationship": sum(len(r.get("properties") or []) for r in part["relationships"]),
              "view": sum(len(v.get("properties") or []) for v in part["views"])}
    return {
        **whole,
        "elements": {"total": sum(elements.values()), "byType": elements, "byLayer": by_layer},
        "relationships": {
            "total": len(part["relationships"]), "byType": _by_type(part["relationships"]),
            "onRelationships": sum(r["sourceRelationshipId"] is not None or r["targetRelationshipId"] is not None
                                   for r in part["relationships"]),
        },
        "views": {"total": len(part["views"]), "nodes": totals["nodes"], "connections": totals["connections"],
                  "drillDownLinks": totals["links"], "created": sum(v.get("origin") == "created" for v in part["views"])},
        "organizations": {"folders": totals["folders"], "items": totals["items"]},
        "propertyValues": {"total": sum(owners.values()), "byOwner": owners},
    }


def _property_index_of(elements: list[dict], whole: list[dict]) -> list[dict]:
    """GET …/properties/index of the part's elements: the whole model's entries, counted again over the part."""
    values: dict[int, Counter] = {}
    langs: dict[int, set] = {}
    for e in elements:
        for p in e.get("properties") or []:
            values.setdefault(p["propertyDefinitionId"], Counter())[p["value"]] += 1
            if p.get("lang"):
                langs.setdefault(p["propertyDefinitionId"], set()).add(p["lang"])
    index = []
    for entry in whole:
        counter = values.get(entry["definitionId"])
        if not counter:
            continue
        most = sorted(counter.items(), key=lambda item: (-item[1], item[0]))[:1000]
        index.append({**entry, "count": sum(counter.values()), "distinctValues": len(counter),
                      "values": [{"value": v, "count": c} for v, c in most],
                      "langs": sorted(langs.get(entry["definitionId"], set()))})
    return index


def _quality_of(whole: dict, elements: set[int], relationships: set[int], views: set[int]) -> dict:
    """The whole model's quality report, restricted to the part."""
    kept = {"elementsInNoView": elements, "elementsWithoutRelationships": elements, "unfiledElements": elements,
            "unfiledRelationships": relationships, "relationshipsNotAllowed": relationships,
            "unfiledViews": views, "emptyViews": views}
    out = {}
    for check, items in whole.items():
        if check in kept:
            out[check] = [i for i in items if i["id"] in kept[check]]
        elif check == "duplicateNames":
            groups = [{**g, "elements": [e for e in g["elements"] if e["id"] in elements]} for g in items]
            out[check] = [g for g in groups if len(g["elements"]) > 1]
        elif check == "emptyLabels":
            out[check] = [i for i in items if i["view"]["id"] in views]
        else:
            out[check] = items
    return out
