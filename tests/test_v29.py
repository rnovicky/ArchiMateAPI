"""
Release 2.9.0: nesting only inside elements of given types (BL-44).
`nesting.containerTypes` on the graph helpers: only elements of those types
contain others, e.g. ["Grouping"]; the other nesting relationships stay lines.
"""

from __future__ import annotations

import pytest

from .test_graph_helpers import s  # noqa: F401  (the fixture)

CORE = ("grp-core", "app-erp", "app-erp-billing", "app-erp-stock", "app-kafka")


def _parents(s, body):
    return {s.e_xmi[int(c)]: s.e_xmi[p] for c, p in body["nesting"]["parentOf"].items()}


def test_only_groupings_contain(s):
    ids = [s.elements[x] for x in CORE]
    body = s.post("subgraph", {"elementIds": ids, "nesting": {"containerTypes": ["Grouping"]}}).json()
    assert _parents(s, body) == {"app-erp": "grp-core", "app-kafka": "grp-core"}
    assert sorted(s.r_xmi[i] for i in body["nesting"]["nestedRelationshipIds"]) == ["r-agg-grp-erp", "r-agg-grp-kafka"]
    # ERP's Composition and Aggregation stay lines between ERP and its parts
    drawn = {r["xmiIdentifier"] for r in body["relationships"]}
    assert {"r-comp-erp-billing", "r-agg-erp-stock"} <= drawn
    assert body["nesting"]["hiddenRelationshipIds"] == []


def test_without_container_types_any_element_contains(s):
    ids = [s.elements[x] for x in CORE]
    every = s.post("subgraph", {"elementIds": ids, "nesting": {}}).json()
    same = s.post("subgraph", {"elementIds": ids, "nesting": {"containerTypes": None}}).json()
    assert every["nesting"] == same["nesting"]
    assert _parents(s, every)["app-erp-billing"] == "app-erp"


def test_container_types_and_relationship_types_together(s):
    ids = [s.elements[x] for x in CORE]
    body = s.post("subgraph", {"elementIds": ids, "nesting": {
        "types": ["Composition"], "containerTypes": ["ApplicationComponent", "Grouping"]}}).json()
    assert _parents(s, body) == {"app-erp-billing": "app-erp"}, "only Composition, from a container type"


def test_neighbourhood_and_impact_take_it_too(s):
    body = s.post("neighbourhood", {
        "seeds": [s.elements["grp-core"]], "depth": 2, "direction": "out",
        "nesting": {"containerTypes": ["Grouping"]},
    }).json()
    assert set(_parents(s, body).values()) == {"grp-core"}
    impact = s.post("impact", {
        "start": [s.elements["grp-core"]], "direction": "impact", "maxDepth": 3,
        "nesting": {"containerTypes": ["Grouping"]},
    }).json()
    assert set(_parents(s, impact).values()) <= {"grp-core"}


@pytest.mark.parametrize("container_types", [[], ["NoSuchType"], "Grouping"])
def test_invalid_container_types(s, container_types):
    resp = s.client.post(f"{s.base}/graph/subgraph", json={
        "elementIds": [s.elements["grp-core"]], "nesting": {"containerTypes": container_types}})
    assert resp.status_code == 422
