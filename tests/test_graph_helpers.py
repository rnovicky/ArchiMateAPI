"""
HLP-1 to HLP-5: the graph helpers under /api/v2/models/{id}/graph/.

The parity tests send every case of tests/fixtures/parity/synthetic_parity.json
(the ArchiMate Browser's own results) through the endpoints. The other tests
use cases worked out by hand from tests/fixtures/build_synthetic_model.py.
"""

import os
import time

import pytest

from app.config import settings

from .conftest import READER_KEY
from .test_graph_parity import LAYER_KEY
from .test_parity_fixture import PARITY


@pytest.fixture()
def s(synthetic):
    """The synthetic model with reverse lookups and a POST helper."""
    synthetic.e_xmi = {v: k for k, v in synthetic.elements.items()}
    synthetic.r_xmi = {v: k for k, v in synthetic.relationships.items()}

    def post(path, body, **kwargs):
        return synthetic.client.post(f"{synthetic.base}/graph/{path}", json=body, **kwargs)

    synthetic.post = post
    return synthetic


def _filter_body(case, s) -> dict:
    return {
        "relationshipTypes": case.get("relationshipTypes"),
        "elementTypes": case.get("elementTypes"),
        "layers": [LAYER_KEY[k] for k in case["layers"]] if case.get("layers") else None,
    }


# ---------------------------------------------------------------- HLP-1: neighbourhood

def test_neighbourhood_parity(s):
    for case in PARITY["neighbourhoods"]:
        resp = s.post("neighbourhood", {
            "seeds": [s.elements[x] for x in case["seeds"]],
            "depth": case["depth"], "direction": case["direction"], **_filter_body(case, s),
        })
        assert resp.status_code == 200, resp.text
        body = resp.json()
        label = {k: case[k] for k in ("seeds", "depth", "direction", "elementTypes", "layers", "relationshipTypes")}
        assert sorted(e["xmiIdentifier"] for e in body["elements"]) == case["elements"], label
        assert sorted(r["xmiIdentifier"] for r in body["relationships"]) == case["relationships"], label
        assert body["truncated"] is False


def test_neighbourhood_response(s):
    """proc-order, one hop out: the junction chain is one hop; ordered by distance, then id."""
    order = s.elements["proc-order"]
    body = s.post("neighbourhood", {"seeds": [order], "depth": 1, "direction": "out"}).json()
    assert set(body) == {"seeds", "elements", "relationships", "truncated"}
    assert body["seeds"] == [order]

    first = body["elements"][0]
    assert first == {"id": order, "xmiIdentifier": "proc-order", "type": "BusinessProcess",
                     "name": "Create Order", "distance": 0}
    by_xmi = {e["xmiIdentifier"]: e for e in body["elements"]}
    assert {x: e["distance"] for x, e in by_xmi.items()} == {
        "proc-order": 0, "junc-and": 1, "junc-or": 1, "proc-invoice": 1, "proc-ship": 1,
        "svc-ordering": 1, "obj-order": 1, "cap-ordering": 1,
    }
    keys = [(e["distance"], e["id"]) for e in body["elements"]]
    assert keys == sorted(keys)
    assert [r["id"] for r in body["relationships"]] == sorted(r["id"] for r in body["relationships"])

    trigger = next(r for r in body["relationships"] if r["xmiIdentifier"] == "r-trig-order-and")
    assert trigger == {
        "id": s.relationships["r-trig-order-and"], "xmiIdentifier": "r-trig-order-and", "type": "Triggering",
        "name": None, "sourceElementId": order, "sourceRelationshipId": None,
        "targetElementId": s.elements["junc-and"], "targetRelationshipId": None,
        "accessType": None, "isDirected": None,
    }


def test_neighbourhood_distances_at_two_hops(s):
    """app-shop: kafka is one hop away, ERP two (through Kafka or the Order API)."""
    body = s.post("neighbourhood", {"seeds": [s.elements["app-shop"]], "depth": 2}).json()
    distance = {e["xmiIdentifier"]: e["distance"] for e in body["elements"]}
    assert distance["app-shop"] == 0
    assert distance["app-kafka"] == distance["svc-order-api"] == distance["proc-order"] == 1
    assert distance["app-erp"] == distance["grp-core"] == 2
    # proc-order is one hop away, so what its junctions lead to is two hops away.
    assert distance["junc-and"] == distance["proc-invoice"] == distance["proc-ship"] == 2


def test_depth_zero_returns_the_seeds_and_what_connects_them(s):
    body = s.post("neighbourhood", {"seeds": [s.elements["app-shop"], s.elements["app-kafka"]], "depth": 0}).json()
    assert sorted(e["xmiIdentifier"] for e in body["elements"]) == ["app-kafka", "app-shop"]
    assert [r["xmiIdentifier"] for r in body["relationships"]] == ["r-flow-shop-kafka"]


def test_relationship_on_a_relationship_is_returned_when_its_ends_are(s):
    """req-trace -> (the flow shop -> kafka): one hop reaches both ends, and three relationships are drawn."""
    body = s.post("neighbourhood", {"seeds": [s.elements["req-trace"]], "depth": 1, "direction": "out"}).json()
    assert sorted(e["xmiIdentifier"] for e in body["elements"]) == ["app-kafka", "app-shop", "goal-fast", "req-trace"]
    assert sorted(r["xmiIdentifier"] for r in body["relationships"]) == [
        "r-assoc-req-flow", "r-flow-shop-kafka", "r-infl-goal-assoc", "r-infl-req-goal",
    ]
    on_relationship = next(r for r in body["relationships"] if r["xmiIdentifier"] == "r-assoc-req-flow")
    assert on_relationship["targetElementId"] is None
    assert on_relationship["targetRelationshipId"] == s.relationships["r-flow-shop-kafka"]


def test_fields_full_and_degree(s):
    erp = s.elements["app-erp"]
    body = s.post("neighbourhood", {"seeds": [erp], "depth": 1, "fields": "full", "include": ["degree"]}).json()
    seed = body["elements"][0]
    assert seed["documentation"] == "System of record for orders and invoices."
    assert sorted(p["propertyDefinitionName"] for p in seed["properties"]) == ["Cost", "Go-live", "Owner"]
    assert seed["distance"] == 0
    # ERP is the source of 4 relationships (billing, stock, the API, the order record) and the
    # target of 6 (Kafka, the legacy batch, the database, the jar, Core Systems, the work package).
    assert seed["degree"] == {"outgoing": 4, "incoming": 6}
    assert "properties" in body["relationships"][0] and "documentation" in body["relationships"][0]


def test_unknown_seeds_are_named(s):
    resp = s.post("neighbourhood", {"seeds": [s.elements["app-erp"], 999999, 888888]})
    assert resp.status_code == 404
    assert resp.json()["message"] == "Seeds not found in this model: 888888, 999999."


def test_seed_of_another_model_is_unknown(s, model):
    resp = s.client.post(
        f"/api/v2/models/{model['id']}/graph/neighbourhood", json={"seeds": [s.elements["app-erp"]]}
    )
    assert resp.status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"seeds": []},
        {"seeds": list(range(1, 1002))},
        {"seeds": [1], "depth": 6},
        {"seeds": [1], "depth": -1},
        {"seeds": [1], "direction": "sideways"},
        {"seeds": [1], "elementTypes": ["Nonsense"]},
        {"seeds": [1], "relationshipTypes": ["Flows"]},
        {"seeds": [1], "layers": ["application"]},
        {"seeds": [1], "fields": "everything"},
        {"seeds": [1], "include": ["weight"]},
    ],
)
def test_invalid_neighbourhood_requests(s, body):
    resp = s.post("neighbourhood", body)
    assert resp.status_code == 422, resp.text
    assert resp.json()["code"] == "VALIDATION_ERROR"


def test_result_is_cut_at_the_limit(s, monkeypatch):
    monkeypatch.setattr(settings, "max_graph_elements", 5)
    body = s.post("neighbourhood", {"seeds": [s.elements["app-erp"]], "depth": 3}).json()
    assert body["truncated"] is True
    assert len(body["elements"]) == 5
    assert body["elements"][0]["xmiIdentifier"] == "app-erp"


def test_reader_may_call_the_helpers(s):
    reader = {"X-API-Key": READER_KEY}
    erp = s.elements["app-erp"]
    assert s.post("neighbourhood", {"seeds": [erp]}, headers=reader).status_code == 200
    assert s.post("subgraph", {"elementIds": [erp]}, headers=reader).status_code == 200
    assert s.post("impact", {"start": [erp]}, headers=reader).status_code == 200
    assert s.post("expansion-counts", {"elementIds": [erp]}, headers=reader).status_code == 200
    # ... and they change nothing.
    assert s.client.get(s.base).json()["revision"] == 0


# ---------------------------------------------------------------- ETag

def test_etag_on_a_helper(s):
    body = {"seeds": [s.elements["app-erp"]], "depth": 2}
    first = s.post("neighbourhood", body)
    etag = first.headers["etag"]
    assert etag.startswith(f'"m{s.id}-r0-') and first.headers["cache-control"] == "no-cache"

    again = s.post("neighbourhood", body, headers={"If-None-Match": etag})
    assert again.status_code == 304 and again.content == b""

    # Another request has another ETag, so the old one does not match it.
    other = s.post("neighbourhood", {**body, "depth": 1}, headers={"If-None-Match": etag})
    assert other.status_code == 200 and other.headers["etag"] != etag

    # A change to the model changes it as well.
    s.client.post(f"{s.base}/elements", json={"xmiIdentifier": "new", "type": "Goal", "name": "New"})
    after = s.post("neighbourhood", body, headers={"If-None-Match": etag})
    assert after.status_code == 200 and '-r1-' in after.headers["etag"]


def test_every_helper_sends_an_etag(s):
    erp, shop = s.elements["app-erp"], s.elements["app-shop"]
    folder = next(o for o in s.client.get(f"{s.base}/organizations").json() if o["label"] == "Application")
    responses = [
        s.post("neighbourhood", {"seeds": [erp]}),
        s.post("subgraph", {"elementIds": [erp, shop]}),
        s.post("impact", {"start": [erp]}),
        s.post("expansion-counts", {"elementIds": [erp]}),
        s.client.get(f"{s.base}/graph/paths", params={"from": erp, "to": shop}),
        s.client.get(f"{s.base}/organizations/{folder['id']}/contents"),
        s.client.get(f"{s.base}/elements/{erp}/folder"),
        s.client.get(f"{s.base}/views/{s.views['v-overview']}/elements"),
        s.client.get(f"{s.base}/properties/index"),
        s.client.get(f"{s.base}/stats"),
    ]
    etags = [r.headers["etag"] for r in responses]
    assert all(r.status_code == 200 for r in responses)
    assert len(set(etags)) == len(etags), "each endpoint has its own ETag"


# ---------------------------------------------------------------- HLP-2: subgraph

def test_subgraph_parity(s):
    """Rule 5 for the exported sets."""
    for case in PARITY["relationshipsOfSets"]:
        if not case["elements"]:
            continue
        body = s.post("subgraph", {
            "elementIds": [s.elements[x] for x in case["elements"]],
            "relationshipTypes": case["relationshipTypes"],
        }).json()
        assert sorted(e["xmiIdentifier"] for e in body["elements"]) == sorted(case["elements"])
        assert sorted(r["xmiIdentifier"] for r in body["relationships"]) == case["relationships"], case["elements"]


def test_nesting_parity(s):
    for case in PARITY["nestings"]:
        types = ["Composition", "Aggregation"] + (["Assignment"] if case["assignment"] else [])
        body = s.post("subgraph", {
            "elementIds": [s.elements[x] for x in case["elements"]], "nesting": {"types": types},
        }).json()
        nesting = body["nesting"]
        parent_of = {s.e_xmi[int(child)]: s.e_xmi[parent] for child, parent in nesting["parentOf"].items()}
        assert parent_of == case["parentOf"], case["elements"][:5]
        assert sorted(s.r_xmi[i] for i in nesting["nestedRelationshipIds"]) == case["nestedRelationships"]
        assert sorted(s.r_xmi[i] for i in nesting["hiddenRelationshipIds"]) == case["ancestorRelationships"]


def test_nesting_by_hand(s):
    """ERP contains Billing (Composition) and Stock (Aggregation); Core Systems aggregates ERP and Kafka."""
    ids = [s.elements[x] for x in ("grp-core", "app-erp", "app-erp-billing", "app-erp-stock", "app-kafka")]
    body = s.post("subgraph", {"elementIds": ids, "nesting": {}}).json()
    parent = {s.e_xmi[int(c)]: s.e_xmi[p] for c, p in body["nesting"]["parentOf"].items()}
    assert parent == {"app-erp-billing": "app-erp", "app-erp-stock": "app-erp",
                      "app-erp": "grp-core", "app-kafka": "grp-core"}
    assert sorted(s.r_xmi[i] for i in body["nesting"]["nestedRelationshipIds"]) == [
        "r-agg-erp-stock", "r-agg-grp-erp", "r-agg-grp-kafka", "r-comp-erp-billing",
    ]
    # The flow Kafka -> ERP joins two siblings: it stays a line.
    assert body["nesting"]["hiddenRelationshipIds"] == []
    assert "r-flow-kafka-erp" in {r["xmiIdentifier"] for r in body["relationships"]}
    assert "nesting" not in s.post("subgraph", {"elementIds": ids}).json()


def test_nesting_prefers_types_in_the_order_given(s):
    """A server both assigned to and aggregated by something: the first type listed wins."""
    base = s.base
    a = s.client.post(f"{base}/elements", json={"xmiIdentifier": "x-a", "type": "Node", "name": "A"}).json()["id"]
    b = s.client.post(f"{base}/elements", json={"xmiIdentifier": "x-b", "type": "Node", "name": "B"}).json()["id"]
    c = s.client.post(f"{base}/elements", json={"xmiIdentifier": "x-c", "type": "SystemSoftware", "name": "C"}).json()["id"]
    for xmi, type_, source in (("x-r1", "Assignment", a), ("x-r2", "Aggregation", b)):
        s.client.post(f"{base}/relationships", json={
            "xmiIdentifier": xmi, "type": type_, "sourceElementId": source, "targetElementId": c})

    def parent(types):
        body = s.post("subgraph", {"elementIds": [a, b, c], "nesting": {"types": types}}).json()
        return body["nesting"]["parentOf"]

    assert parent(["Aggregation", "Assignment"]) == {str(c): b}
    assert parent(["Assignment", "Aggregation"]) == {str(c): a}
    assert parent(["Composition"]) == {}


def test_subgraph_of_a_folder(s):
    """Application holds 7 elements itself and 3 in "ERP domain"."""
    tree = s.client.get(f"{s.base}/organizations").json()
    application = next(o for o in tree if o["label"] == "Application")
    body = s.post("subgraph", {"folderId": application["id"]}).json()
    assert sorted(e["xmiIdentifier"] for e in body["elements"]) == sorted([
        "app-shop", "app-kafka", "app-kafka-connect", "svc-order-api", "data-order",
        "app-discount", "app-legacy", "app-erp", "app-erp-billing", "app-erp-stock",
    ])
    assert "r-flow-shop-kafka" in {r["xmiIdentifier"] for r in body["relationships"]}
    assert s.post("subgraph", {"folderId": 999999}).status_code == 404


def test_subgraph_of_a_type_and_of_a_view(s):
    processes = s.post("subgraph", {"elementType": "BusinessProcess"}).json()
    assert sorted(e["name"] for e in processes["elements"]) == ["Create Order", "Ship Order", "Účtování objednávky"]
    assert processes["relationships"] == []   # they are connected through junctions only

    tech = s.post("subgraph", {"viewId": s.views["v-tech"]}).json()
    assert sorted(e["xmiIdentifier"] for e in tech["elements"]) == ["app-erp", "art-jar", "fac-dc", "node-srv", "sw-db"]
    assert sorted(r["xmiIdentifier"] for r in tech["relationships"]) == [
        "r-agg-dc-srv", "r-assign-srv-db", "r-real-jar-erp", "r-serv-db-erp",
    ]
    assert s.post("subgraph", {"viewId": 999999}).status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"elementIds": [1], "folderId": 2},
        {"elementType": "BusinessActor", "viewId": 1},
        {"elementType": "Nonsense"},
        {"elementIds": [1], "nesting": {"types": ["Flow"]}},
        {"elementIds": [1], "nesting": {"types": []}},
    ],
)
def test_invalid_subgraph_requests(s, body):
    resp = s.post("subgraph", body)
    assert resp.status_code == 422, resp.text
    assert resp.json()["code"] == "VALIDATION_ERROR"


def test_subgraph_limits(s, monkeypatch):
    assert s.post("subgraph", {"elementIds": [999999]}).status_code == 404
    monkeypatch.setattr(settings, "max_graph_elements", 3)
    too_many = s.post("subgraph", {"elementIds": [1, 2, 3, 4]})
    assert too_many.status_code == 422
    assert "at most 3 ids" in too_many.json()["details"][0]
    cut = s.post("subgraph", {"elementType": "ApplicationComponent"}).json()
    assert cut["truncated"] is True and len(cut["elements"]) == 3


# ---------------------------------------------------------------- HLP-3: impact

def _impact_body(case, s) -> dict:
    return {
        "start": [s.elements[x] for x in case["starts"]], "direction": case["direction"],
        "maxDepth": case["maxDepth"], "relationshipTypes": case["types"],
    }


def test_impact_parity(s):
    """Acceptance of HLP-3: equal to the browser's analyse() for every element, and more."""
    for case in PARITY["impacts"]:
        resp = s.post("impact", _impact_body(case, s))
        assert resp.status_code == 200, resp.text
        body = resp.json()
        label = (case["starts"], case["direction"], case["maxDepth"])
        results = {
            s.e_xmi[r["elementId"]]: {
                "level": r["level"], "via": s.r_xmi[r["viaRelationshipId"]], "from": s.e_xmi[r["fromElementId"]],
            }
            for r in body["results"]
        }
        assert results == case["results"], label
        assert (body["maxLevel"], body["truncated"]) == (case["maxLevel"], case["truncated"]), label
        keys = [(r["level"], r["elementId"]) for r in body["results"]]
        assert keys == sorted(keys)


def test_impact_csv_parity(s):
    """The CSV has the browser's rows; within a level the order of names may differ in non-ASCII letters."""
    for case in PARITY["impacts"]:
        resp = s.post("impact", _impact_body(case, s), headers={"Accept": "text/csv"})
        assert resp.status_code == 200, resp.text
        assert resp.headers["content-type"] == "text/csv; charset=utf-8"
        ours, theirs = resp.text.split("\r\n"), case["csv"].split("\r\n")
        assert ours[0] == theirs[0] == '"level","name","type","layer","via relationship","from","xmi identifier"'
        assert sorted(ours) == sorted(theirs), case["starts"]
        levels = [line.split(",")[0] for line in ours[1:]]
        assert levels == sorted(levels)


def test_impact_by_hand(s):
    """A change of Kafka affects the ERP (flow) and Core Systems (which aggregates it), then the Order API."""
    kafka = s.elements["app-kafka"]
    body = s.post("impact", {"start": [kafka], "maxDepth": 2}).json()
    assert body["start"] == [kafka]
    by_xmi = {s.e_xmi[r["elementId"]]: r for r in body["results"]}
    assert {x: r["level"] for x, r in by_xmi.items()} == {"app-erp": 1, "grp-core": 1, "svc-order-api": 2}
    assert by_xmi["app-erp"]["viaRelationshipId"] == s.relationships["r-flow-kafka-erp"]
    assert by_xmi["svc-order-api"]["fromElementId"] == s.elements["app-erp"]
    assert body["maxLevel"] == 2
    assert body["truncated"] is True          # the web shop uses the Order API: level 3
    assert sorted(s.r_xmi[i] for i in body["relationshipIds"]) == [
        "r-agg-grp-kafka", "r-flow-kafka-erp", "r-real-erp-api",
    ]


def test_dependencies_run_the_other_way(s):
    """Kafka depends on the shop that feeds it, and on what the shop depends on."""
    body = s.post("impact", {"start": [s.elements["app-kafka"]], "direction": "dependencies", "maxDepth": 1}).json()
    assert [s.e_xmi[r["elementId"]] for r in body["results"]] == ["app-shop"]


def test_impact_includes_the_relationship_a_followed_one_ends_on(s):
    """req-trace is associated with the flow shop -> kafka: following it draws the flow too."""
    body = s.post("impact", {
        "start": [s.elements["req-trace"]], "relationshipTypes": ["Association"], "maxDepth": 1,
    }).json()
    assert sorted(s.e_xmi[r["elementId"]] for r in body["results"]) == ["app-kafka", "app-shop"]
    assert sorted(s.r_xmi[i] for i in body["relationshipIds"]) == ["r-assoc-req-flow", "r-flow-shop-kafka"]


def test_propagation_can_be_overridden(s):
    """By default a change of the ERP does not reach the data it accesses; with Access both ways it does."""
    erp = s.elements["app-erp"]
    default = s.post("impact", {"start": [erp], "relationshipTypes": ["Access"]}).json()
    assert default["results"] == []
    both = s.post("impact", {"start": [erp], "relationshipTypes": ["Access"], "propagation": {"Access": "both"}}).json()
    assert [s.e_xmi[r["elementId"]] for r in both["results"]] == ["data-order"]


def test_impact_filters_and_errors(s):
    kafka = s.elements["app-kafka"]
    only_components = s.post("impact", {"start": [kafka], "elementTypes": ["ApplicationComponent"]}).json()
    # Core Systems is a Grouping and the Order API a service: neither is returned or passed through.
    assert [s.e_xmi[r["elementId"]] for r in only_components["results"]] == ["app-erp"]
    assert s.post("impact", {"start": [kafka], "layers": ["Motivation"]}).json()["results"] == []

    missing = s.post("impact", {"start": [999999]})
    assert missing.status_code == 404 and "Start elements not found" in missing.json()["message"]
    for body in ({}, {"start": []}, {"start": [kafka], "maxDepth": 0}, {"start": [kafka], "maxDepth": 11},
                 {"start": [kafka], "direction": "sideways"}, {"start": [kafka], "propagation": {"Access": "up"}}):
        assert s.post("impact", body).status_code == 422, body


def test_empty_impact_csv_has_only_the_header(s):
    resp = s.post("impact", {"start": [s.elements["app-orphan"]]}, headers={"Accept": "text/csv"})
    assert resp.text == '"level","name","type","layer","via relationship","from","xmi identifier"'
    assert 'filename="impact.csv"' in resp.headers["content-disposition"]


# ---------------------------------------------------------------- HLP-5: expansion counts

def test_expansion_counts_parity(s):
    for case in PARITY["expansions"]:
        element = s.elements[case["element"]]
        body = s.post("expansion-counts", {
            "elementIds": [element], "visibleIds": [s.elements[x] for x in case["visible"]],
        }).json()
        counts = body["counts"][str(element)]
        assert (counts["total"], counts["out"], counts["in"]) == (
            case["counts"]["both"], case["counts"]["out"], case["counts"]["in"]
        ), case["element"]
        assert counts["byType"] == case["byType"], case["element"]


def test_expansion_counts_for_several_elements(s):
    """
    proc-order: 7 out (the junction chain counts as one hop: 2 junctions, 2 processes; service,
    object, capability) and 2 in (the clerk, the web shop).
    """
    order, orphan = s.elements["proc-order"], s.elements["app-orphan"]
    body = s.post("expansion-counts", {"elementIds": [order, orphan], "visibleIds": [order, orphan]}).json()
    assert set(body["counts"]) == {str(order), str(orphan)}
    assert body["counts"][str(order)] == {
        "total": 9, "out": 7, "in": 2,
        "byType": [
            {"type": "Triggering", "direction": "out", "count": 4},
            {"type": "Realization", "direction": "out", "count": 2},
            {"type": "Access", "direction": "out", "count": 1},
            {"type": "Assignment", "direction": "in", "count": 1},
            {"type": "Serving", "direction": "in", "count": 1},
        ],
    }
    assert body["counts"][str(orphan)] == {"total": 0, "out": 0, "in": 0, "byType": []}


def test_expansion_count_options(s):
    order = s.elements["proc-order"]
    out = s.post("expansion-counts", {"elementIds": [order], "direction": "out", "byType": False}).json()
    assert out["counts"][str(order)] == {"total": 7, "out": 7, "in": 2}

    shown = [s.elements[x] for x in ("junc-and", "proc-invoice", "role-clerk")]
    fewer = s.post("expansion-counts", {"elementIds": [order], "visibleIds": shown}).json()["counts"][str(order)]
    assert (fewer["total"], fewer["out"], fewer["in"]) == (6, 5, 1)

    triggering = s.post("expansion-counts", {"elementIds": [order], "relationshipTypes": ["Triggering"]}).json()
    assert triggering["counts"][str(order)]["total"] == 4
    business = s.post("expansion-counts", {"elementIds": [order], "layers": ["Business"]}).json()
    # The junctions are in the layer "Other": they are not passed through, so the two processes behind them are not reached.
    assert business["counts"][str(order)]["total"] == 3

    assert s.post("expansion-counts", {"elementIds": [999999]}).status_code == 404
    assert s.post("expansion-counts", {"elementIds": []}).status_code == 422


# ---------------------------------------------------------------- HLP-4: paths

def _paths(s, start, goal, **params):
    resp = s.client.get(f"{s.base}/graph/paths", params={"from": s.elements[start], "to": s.elements[goal], **params})
    assert resp.status_code == 200, resp.text
    return resp.json()


def _named(s, path):
    return [s.e_xmi[step["elementId"]] if "elementId" in step else s.r_xmi[step["relationshipId"]] for step in path["steps"]]


def test_shortest_paths_ignoring_direction(s):
    """Web shop to ERP: through Kafka (two flows) or through the Order API (serving, realization)."""
    body = _paths(s, "app-shop", "app-erp", k=2)
    assert (body["from"], body["to"]) == (s.elements["app-shop"], s.elements["app-erp"])
    assert body["truncated"] is False
    assert [p["length"] for p in body["paths"]] == [2, 2]
    assert sorted(_named(s, p) for p in body["paths"]) == [
        ["app-shop", "r-flow-shop-kafka", "app-kafka", "r-flow-kafka-erp", "app-erp"],
        ["app-shop", "r-serv-api-shop", "svc-order-api", "r-real-erp-api", "app-erp"],
    ]
    steps = body["paths"][0]["steps"]
    assert [list(step) for step in steps] == [["elementId"], ["relationshipId"], ["elementId"], ["relationshipId"], ["elementId"]]


def test_longer_paths_follow_when_k_is_not_reached(s):
    body = _paths(s, "app-shop", "app-erp", k=10, maxLength=3)
    lengths = [p["length"] for p in body["paths"]]
    assert lengths == sorted(lengths) and lengths[:3] == [2, 2, 3]
    assert ["app-shop", "r-flow-shop-kafka", "app-kafka", "r-agg-grp-kafka", "grp-core", "r-agg-grp-erp", "app-erp"] in [
        _named(s, p) for p in body["paths"]
    ]
    for path in body["paths"]:
        elements = [step["elementId"] for step in path["steps"] if "elementId" in step]
        assert len(elements) == len(set(elements)), "a path visits no element twice"


def test_directed_paths(s):
    forward = _paths(s, "app-shop", "app-erp", direction="directed", k=10)
    assert [_named(s, p) for p in forward["paths"]] == [
        ["app-shop", "r-flow-shop-kafka", "app-kafka", "r-flow-kafka-erp", "app-erp"],
    ]
    back = _paths(s, "app-erp", "app-shop", direction="directed", k=10)
    assert [_named(s, p) for p in back["paths"]] == [
        ["app-erp", "r-real-erp-api", "svc-order-api", "r-serv-api-shop", "app-shop"],
    ]


def test_junctions_are_elements_of_a_path(s):
    body = _paths(s, "proc-order", "proc-ship", direction="directed")
    assert [_named(s, p) for p in body["paths"]] == [
        ["proc-order", "r-trig-order-and", "junc-and", "r-trig-and-or", "junc-or", "r-trig-or-ship", "proc-ship"],
    ]
    assert body["paths"][0]["length"] == 3


def test_a_step_along_a_relationship_on_a_relationship(s):
    """goal-fast influences the association that ends on the flow: one step reaches the shop."""
    body = _paths(s, "goal-fast", "app-shop", direction="directed", k=1)
    assert [_named(s, p) for p in body["paths"]] == [["goal-fast", "r-infl-goal-assoc", "app-shop"]]


def test_path_limits_and_filters(s):
    assert _paths(s, "app-shop", "app-erp", maxLength=1)["paths"] == []
    assert _paths(s, "app-orphan", "app-erp")["paths"] == []
    assert _paths(s, "app-erp", "app-orphan")["paths"] == []
    flows = _paths(s, "app-shop", "app-erp", relationshipTypes="Flow", k=10)
    assert [_named(s, p) for p in flows["paths"]] == [
        ["app-shop", "r-flow-shop-kafka", "app-kafka", "r-flow-kafka-erp", "app-erp"],
    ]
    assert len(_paths(s, "app-shop", "app-erp", k=1)["paths"]) == 1


def test_path_errors(s):
    url = f"{s.base}/graph/paths"
    erp = s.elements["app-erp"]
    assert s.client.get(url, params={"from": erp, "to": 999999}).status_code == 404
    for params in ({"from": erp}, {"from": erp, "to": erp}, {"from": erp, "to": 1, "k": 11},
                   {"from": erp, "to": 1, "maxLength": 0}, {"from": erp, "to": 1, "direction": "up"},
                   {"from": erp, "to": 1, "relationshipTypes": "Flows"}):
        resp = s.client.get(url, params=params)
        assert resp.status_code == 422, params
        assert resp.json()["code"] == "VALIDATION_ERROR"


def test_path_search_reports_a_cut(s, monkeypatch):
    monkeypatch.setattr(settings, "max_graph_elements", 2)
    assert _paths(s, "app-shop", "wp-migrate")["truncated"] is True


# ---------------------------------------------------------------- real model

@pytest.mark.real_model
def test_neighbourhood_acceptance_on_the_real_model(client, real_model):
    """
    Acceptance of HLP-1, with the numbers the specification quotes as the
    browser's results: the element named by REAL_MODEL_SEED gives 51 elements
    and 75 relationships at one hop, 109 and 158 at two; two hops answer in
    under 150 ms. The name is not in the code, since the model is not public.
    """
    name = os.environ.get("REAL_MODEL_SEED")
    if not name:
        pytest.skip("REAL_MODEL_SEED (the name of the element to start from) is not set")
    found = client.get(f"{real_model.base}/search", params={"q": name, "in": "name"}).json()["elements"]["items"]
    (seed,) = [e["id"] for e in found if e["name"] == name]
    url = f"{real_model.base}/graph/neighbourhood"
    for depth, elements, relationships in ((1, 51, 75), (2, 109, 158)):
        timings = []
        for _ in range(3):
            started = time.perf_counter()
            resp = client.post(url, json={"seeds": [seed], "depth": depth})
            timings.append(time.perf_counter() - started)
        body = resp.json()
        assert (len(body["elements"]), len(body["relationships"])) == (elements, relationships), depth
        assert body["truncated"] is False
        assert min(timings) < 0.15, (depth, timings)


@pytest.mark.real_model
def test_helpers_on_the_real_model(client, real_model):
    """The same time limit on the element with the most relationships, and the helpers agreeing with each other."""
    busiest = max(
        client.get(f"{real_model.base}/elements", params={"limit": 1000, "include": "degree"}).json()["items"],
        key=lambda e: e["degree"]["outgoing"] + e["degree"]["incoming"],
    )
    url = f"{real_model.base}/graph/neighbourhood"
    for depth in (1, 2):
        timings = []
        for _ in range(3):
            started = time.perf_counter()
            resp = client.post(url, json={"seeds": [busiest["id"]], "depth": depth})
            timings.append(time.perf_counter() - started)
        assert resp.status_code == 200
        body = resp.json()
        assert len(body["elements"]) > 1 and body["truncated"] is False
        assert min(timings) < 0.15, (depth, timings)

    impact = client.post(f"{real_model.base}/graph/impact", json={"start": [busiest["id"]]})
    assert impact.status_code == 200
    counts = client.post(
        f"{real_model.base}/graph/expansion-counts", json={"elementIds": [busiest["id"]], "visibleIds": [busiest["id"]]}
    ).json()["counts"][str(busiest["id"])]
    one_hop = client.post(url, json={"seeds": [busiest["id"]], "depth": 1}).json()
    assert counts["total"] == len(one_hop["elements"]) - 1
