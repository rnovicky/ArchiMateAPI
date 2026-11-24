"""
Release 2.2.0: what the ArchiMate Browser needed to draw its neighbourhood
and impact diagrams from one request each (BL-31), and a stored view with
the properties of what it shows (BL-32). Expected values are worked out by
hand from tests/fixtures/build_synthetic_model.py.
"""

import pytest


@pytest.fixture()
def s(synthetic):
    synthetic.e_xmi = {v: k for k, v in synthetic.elements.items()}
    synthetic.r_xmi = {v: k for k, v in synthetic.relationships.items()}

    def post(path, body, **kwargs):
        return synthetic.client.post(f"{synthetic.base}/graph/{path}", json=body, **kwargs)

    synthetic.post = post
    return synthetic


def _xmi(items) -> list[str]:
    return sorted(item["xmiIdentifier"] for item in items)


def _parents(s, nesting) -> dict[str, str]:
    return {s.e_xmi[int(child)]: s.e_xmi[parent] for child, parent in nesting["parentOf"].items()}


# ---------------------------------------------------------------- BL-31: nesting in a neighbourhood

def test_neighbourhood_with_nesting(s):
    """
    One hop around the ERP. It contains Billing (Composition) and Stock
    (Aggregation); the group Core Systems aggregates the ERP and Kafka, and
    all three are in the neighbourhood.
    """
    erp = s.elements["app-erp"]
    plain = s.post("neighbourhood", {"seeds": [erp], "depth": 1}).json()
    assert "nesting" not in plain

    body = s.post("neighbourhood", {"seeds": [erp], "depth": 1, "nesting": {}}).json()
    assert {k: body[k] for k in plain} == plain, "asking for nesting changes nothing else"
    assert _parents(s, body["nesting"]) == {
        "app-erp-billing": "app-erp", "app-erp-stock": "app-erp", "app-erp": "grp-core", "app-kafka": "grp-core",
    }
    nested = sorted(s.r_xmi[i] for i in body["nesting"]["nestedRelationshipIds"])
    assert nested == ["r-agg-erp-stock", "r-agg-grp-erp", "r-agg-grp-kafka", "r-comp-erp-billing"]
    # every relationship named under nesting is one of the returned ones
    returned = {r["id"] for r in body["relationships"]}
    assert set(body["nesting"]["nestedRelationshipIds"]) | set(body["nesting"]["hiddenRelationshipIds"]) <= returned


def test_neighbourhood_nesting_is_the_nesting_of_the_same_subgraph(s):
    for seed, depth in (("app-erp", 1), ("app-kafka", 2), ("proc-order", 1), ("fac-dc", 2)):
        for types in (["Composition", "Aggregation"], ["Composition", "Aggregation", "Assignment"], ["Assignment"]):
            near = s.post("neighbourhood", {"seeds": [s.elements[seed]], "depth": depth, "nesting": {"types": types}}).json()
            sub = s.post("subgraph", {"elementIds": [e["id"] for e in near["elements"]], "nesting": {"types": types}}).json()
            assert near["nesting"] == sub["nesting"], (seed, depth, types)


def test_neighbourhood_nesting_follows_the_filters(s):
    """Without Aggregation among the relationship types, only the Composition nests."""
    erp = s.elements["app-erp"]
    body = s.post("neighbourhood", {
        "seeds": [erp], "depth": 1, "relationshipTypes": ["Composition", "Flow"], "nesting": {},
    }).json()
    assert _xmi(body["elements"]) == ["app-erp", "app-erp-billing", "app-kafka"]
    assert _parents(s, body["nesting"]) == {"app-erp-billing": "app-erp"}
    assert s.post("neighbourhood", {"seeds": [erp], "nesting": {"types": ["Flow"]}}).status_code == 422


# ---------------------------------------------------------------- BL-31: the relationships and the nesting of an impact

ERP_NEEDS = ["app-erp-billing", "app-erp-stock", "app-kafka", "art-jar", "data-order", "sw-db"]


def test_impact_with_the_relationships_to_draw(s):
    """What the ERP needs, one level deep: its two parts, its data, the database, the jar, and Kafka."""
    erp = s.elements["app-erp"]
    request = {"start": [erp], "direction": "dependencies", "maxDepth": 1}
    plain = s.post("impact", request).json()
    assert sorted(s.e_xmi[r["elementId"]] for r in plain["results"]) == ERP_NEEDS
    assert "relationships" not in plain and "nesting" not in plain

    body = s.post("impact", {**request, "include": ["relationships"]}).json()
    assert {k: body[k] for k in plain} == plain
    assert _xmi(body["relationships"]) == [
        "r-access-erp-data", "r-agg-erp-stock", "r-comp-erp-billing", "r-flow-kafka-erp", "r-real-jar-erp", "r-serv-db-erp",
    ]
    assert [r["id"] for r in body["relationships"]] == sorted(body["relationshipIds"])
    assert "documentation" not in body["relationships"][0]
    full = s.post("impact", {**request, "include": ["relationships"], "fields": "full"}).json()
    assert "documentation" in full["relationships"][0] and "properties" in full["relationships"][0]


def test_impact_with_nesting(s):
    erp = s.elements["app-erp"]
    body = s.post("impact", {"start": [erp], "direction": "dependencies", "maxDepth": 1, "nesting": {}}).json()
    assert _parents(s, body["nesting"]) == {"app-erp-billing": "app-erp", "app-erp-stock": "app-erp"}
    assert sorted(s.r_xmi[i] for i in body["nesting"]["nestedRelationshipIds"]) == ["r-agg-erp-stock", "r-comp-erp-billing"]
    assert "relationships" not in body, "nesting alone does not add the relationships"

    # Only what the analysis walked along can nest: the group that aggregates the ERP is not part of the result.
    wide = s.post("impact", {"start": [erp], "direction": "dependencies", "maxDepth": 3, "nesting": {}, "include": ["relationships"]}).json()
    assert "grp-core" not in {s.e_xmi[r["elementId"]] for r in wide["results"]}
    drawn = {r["id"] for r in wide["relationships"]}
    assert set(wide["nesting"]["nestedRelationshipIds"]) <= drawn


def test_the_relationships_of_an_impact_have_both_ends_in_it(s):
    """
    The flow from the shop to Kafka is walked along, and an association ends
    on it. Whatever is returned to draw has its ends among the elements of
    the result, or on a relationship that is returned too.
    """
    for start, direction in (("app-shop", "impact"), ("app-erp", "impact"), ("proc-order", "impact"), ("svc-ordering", "dependencies")):
        body = s.post("impact", {"start": [s.elements[start]], "direction": direction, "include": ["relationships"]}).json()
        shown = set(body["start"]) | {r["elementId"] for r in body["results"]}
        drawn = {r["id"] for r in body["relationships"]}
        assert drawn <= set(body["relationshipIds"])
        for r in body["relationships"]:
            assert r["sourceElementId"] in shown if r["sourceElementId"] is not None else r["sourceRelationshipId"] in drawn
            assert r["targetElementId"] in shown if r["targetElementId"] is not None else r["targetRelationshipId"] in drawn
        # every relationship that reached an element is drawn
        assert {r["viaRelationshipId"] for r in body["results"]} <= drawn, (start, direction)


def test_the_csv_of_an_impact_is_not_changed_by_these(s):
    erp = s.elements["app-erp"]
    request = {"start": [erp], "direction": "dependencies", "maxDepth": 1}
    plain = s.post("impact", request, headers={"Accept": "text/csv"})
    more = s.post("impact", {**request, "include": ["relationships"], "nesting": {}}, headers={"Accept": "text/csv"})
    assert plain.status_code == more.status_code == 200 and plain.text == more.text


# ---------------------------------------------------------------- BL-32: a view with complete concepts

def test_view_content_with_complete_concepts(s):
    view = s.views["v-overview"]
    summary = s.client.get(f"{s.base}/views/{view}/content", params={"include": "concepts"}).json()
    full = s.client.get(f"{s.base}/views/{view}/content", params={"include": "concepts", "fields": "full"}).json()
    assert [e["id"] for e in full["elements"]] == [e["id"] for e in summary["elements"]]
    assert [r["id"] for r in full["relationships"]] == [r["id"] for r in summary["relationships"]]
    assert "properties" not in summary["elements"][0]

    erp = next(e for e in full["elements"] if e["xmiIdentifier"] == "app-erp")
    assert erp == s.client.get(f"{s.base}/elements/{erp['id']}").json(), "as the element endpoint returns it"
    assert {p["propertyDefinitionName"]: p["value"] for p in erp["properties"]} == {
        "Owner": "Finance", "Cost": "1200", "Go-live": "2021-03-01",
    }
    flow = next(r for r in full["relationships"] if r["xmiIdentifier"] == "r-flow-shop-kafka")
    assert [p["value"] for p in flow["properties"]] == ["Integration"]

    alone = s.client.get(f"{s.base}/views/{view}/content", params={"fields": "full"}).json()
    assert set(alone) == {"view", "nodes", "connections"}, "fields says how the concepts are returned, not whether"
    assert s.client.get(f"{s.base}/views/{view}/content", params={"include": "concepts", "fields": "all"}).status_code == 422
