"""
API-5: model statistics, and the ETag built from the model's revision (HLP-0).

The numbers for the synthetic model are counted from the lists in
tests/fixtures/build_synthetic_model.py:

* elements: 30. Strategy 1, Business 7, Application 11, Technology 3,
  Physical 1, Motivation 2, ImplementationMigration 1, Other 4 (Grouping,
  Location and the two junctions).
* relationships: 31, two of which end on a relationship.
* views: 4, with 12 + 10 + 5 nodes and 7 + 7 + 2 connections; 3 links.
* folders: 8 at the top and 6 nested (Junctions, ERP domain, Flows, Overviews,
  Details, Process). Items: 3 + 9 + 10 + 4 + 3 elements, 3 relationships,
  3 views.
* property values: 1 on the model, 12 on elements, 1 on a relationship, 2 on
  views.
"""

import time
from collections import Counter

import pytest

from .test_synthetic_model import generator

LAYERS = ["Strategy", "Business", "Application", "Technology", "Physical", "Motivation",
          "ImplementationMigration", "Other"]


def _stats(model):
    resp = model.client.get(f"{model.base}/stats")
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_stats_of_the_synthetic_model(client, synthetic):
    assert _stats(synthetic) == {
        "modelId": synthetic.id,
        "revision": 0,
        "elements": {
            "total": 30,
            "byType": dict(sorted(Counter(e[1] for e in generator.ELEMENTS).items())),
            "byLayer": {"Strategy": 1, "Business": 7, "Application": 11, "Technology": 3, "Physical": 1,
                        "Motivation": 2, "ImplementationMigration": 1, "Other": 4},
        },
        "relationships": {
            "total": 31,
            "byType": dict(sorted(Counter(r[1] for r in generator.RELATIONSHIPS).items())),
            "onRelationships": 2,
        },
        "views": {"total": 4, "nodes": 27, "connections": 16, "drillDownLinks": 3, "created": 0},
        "organizations": {"folders": 14, "items": 35},
        "propertyDefinitions": 3,
        "propertyValues": {"total": 16, "byOwner": {"model": 1, "element": 12, "relationship": 1, "view": 2}},
    }


def test_some_type_counts_by_hand(client, synthetic):
    stats = _stats(synthetic)
    by_type = stats["elements"]["byType"]
    assert by_type["ApplicationComponent"] == 9 and by_type["BusinessProcess"] == 3
    assert "Device" not in by_type, "types that do not occur are left out"
    assert stats["relationships"]["byType"]["Triggering"] == 4
    assert stats["relationships"]["byType"]["Flow"] == 2
    assert list(stats["elements"]["byLayer"]) == LAYERS


def _assert_counts_equal_the_lists(model):
    """Acceptance of API-5: every count equals the length of the matching list."""
    stats = _stats(model)
    client, base = model.client, model.base

    def total(path, **params):
        return client.get(f"{base}/{path}", params={**params, "limit": 1}).json()["total"]

    assert stats["elements"]["total"] == total("elements") == len(model.elements)
    assert stats["relationships"]["total"] == total("relationships") == len(model.relationships)
    assert stats["views"]["total"] == total("views") == len(model.views)
    assert stats["propertyDefinitions"] == total("property-definitions")
    assert stats["views"]["drillDownLinks"] == total("view-links")
    for type_, count in stats["elements"]["byType"].items():
        assert count == total("elements", type=type_), type_
    for type_, count in stats["relationships"]["byType"].items():
        assert count == total("relationships", type=type_), type_
    assert sum(stats["elements"]["byLayer"].values()) == stats["elements"]["total"]
    assert sum(stats["propertyValues"]["byOwner"].values()) == stats["propertyValues"]["total"]
    assert stats["propertyValues"]["byOwner"]["model"] == total("properties")

    def walk(items):
        folders = leaves = 0
        for item in items:
            is_leaf = any(item[k] is not None for k in ("refElementId", "refRelationshipId", "refViewId"))
            leaves += is_leaf
            folders += not is_leaf
            f, l = walk(item["children"])
            folders, leaves = folders + f, leaves + l
        return folders, leaves

    folders, leaves = walk(client.get(f"{base}/organizations").json())
    assert (stats["organizations"]["folders"], stats["organizations"]["items"]) == (folders, leaves)

    nodes = connections = 0

    def count(tree):
        return sum(1 + count(n["children"]) for n in tree)

    for view_id in model.views.values():
        content = client.get(f"{base}/views/{view_id}/content").json()
        nodes += count(content["nodes"])
        connections += len(content["connections"])
    assert (stats["views"]["nodes"], stats["views"]["connections"]) == (nodes, connections)
    return stats


def test_counts_equal_the_lists(client, synthetic):
    _assert_counts_equal_the_lists(synthetic)


def test_empty_model(client, model):
    stats = client.get(f"/api/v2/models/{model['id']}/stats").json()
    assert stats == {
        "modelId": model["id"],
        "revision": 0,
        "elements": {"total": 0, "byType": {}, "byLayer": dict.fromkeys(LAYERS, 0)},
        "relationships": {"total": 0, "byType": {}, "onRelationships": 0},
        "views": {"total": 0, "nodes": 0, "connections": 0, "drillDownLinks": 0, "created": 0},
        "organizations": {"folders": 0, "items": 0},
        "propertyDefinitions": 0,
        "propertyValues": {"total": 0, "byOwner": {"model": 0, "element": 0, "relationship": 0, "view": 0}},
    }


def test_stats_count_one_model_only(client, synthetic, model):
    """A second model in the same database changes nothing."""
    base = f"/api/v2/models/{model['id']}"
    client.post(f"{base}/elements", json={"xmiIdentifier": "x", "type": "Goal", "name": "X"})
    assert _stats(synthetic)["elements"]["total"] == 30
    other = client.get(f"{base}/stats").json()
    assert other["elements"] == {
        "total": 1, "byType": {"Goal": 1}, "byLayer": {**dict.fromkeys(LAYERS, 0), "Motivation": 1}
    }
    assert other["propertyValues"]["total"] == 0


def test_unknown_model_is_not_found(client):
    assert client.get("/api/v2/models/999999/stats").status_code == 404


# ---------------------------------------------------------------- ETag

def test_etag_and_not_modified(client, synthetic):
    url = f"{synthetic.base}/stats"
    first = client.get(url)
    etag = first.headers["etag"]
    assert etag.startswith(f'"m{synthetic.id}-r0-') and etag.endswith('"')
    assert first.headers["cache-control"] == "no-cache"

    again = client.get(url, headers={"If-None-Match": etag})
    assert again.status_code == 304
    assert again.content == b""
    assert again.headers["etag"] == etag

    # A weak validator and a list of validators are understood as well.
    assert client.get(url, headers={"If-None-Match": f'"other", W/{etag}'}).status_code == 304
    assert client.get(url, headers={"If-None-Match": '"something-else"'}).status_code == 200


def test_etag_changes_when_the_model_changes(client, synthetic):
    url = f"{synthetic.base}/stats"
    etag = client.get(url).headers["etag"]
    created = client.post(
        f"{synthetic.base}/elements", json={"xmiIdentifier": "new", "type": "Goal", "name": "New"}
    )
    assert created.status_code == 201

    after = client.get(url, headers={"If-None-Match": etag})
    assert after.status_code == 200
    assert after.headers["etag"] != etag
    body = after.json()
    assert body["revision"] == 1
    assert body["elements"]["total"] == 31 and body["elements"]["byLayer"]["Motivation"] == 3


def test_etag_differs_between_models(client, synthetic, model):
    other = client.get(f"/api/v2/models/{model['id']}/stats").headers["etag"]
    assert client.get(f"{synthetic.base}/stats", headers={"If-None-Match": other}).status_code == 200


def test_etag_can_be_read_and_sent_from_another_origin(client, synthetic):
    """A browser on an allowed origin may send If-None-Match and read ETag."""
    from .conftest import CORS_ORIGIN

    url = f"{synthetic.base}/stats"
    preflight = client.options(url, headers={
        "Origin": CORS_ORIGIN,
        "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "x-api-key,if-none-match",
    })
    assert preflight.status_code == 200
    assert "if-none-match" in preflight.headers["access-control-allow-headers"].lower()
    resp = client.get(url, headers={"Origin": CORS_ORIGIN})
    assert "etag" in resp.headers["access-control-expose-headers"].lower()


# ---------------------------------------------------------------- real model

@pytest.mark.real_model
def test_stats_of_the_real_model(client, real_model):
    """The totals the specification quotes for this model, and its time limit of 200 ms."""
    stats = _assert_counts_equal_the_lists(real_model)
    assert stats["elements"]["total"] == 1057
    assert stats["relationships"]["total"] == 1480
    assert stats["views"]["total"] == 72
    assert stats["organizations"]["folders"] == 161
    assert stats["relationships"]["onRelationships"] == 7

    timings = []
    for _ in range(5):
        started = time.perf_counter()
        assert client.get(f"{real_model.base}/stats").status_code == 200
        timings.append(time.perf_counter() - started)
    assert min(timings) < 0.2, timings
