"""
Release 3.14.0: a model's snapshot (GET /models/{id}/snapshot), everything the Browser's offline copy
needs in one answer. Each part must be what its own endpoint returns.
"""

from __future__ import annotations

from .conftest import READER_KEY


def _all(client, url, **params):
    items = []
    while True:
        page = client.get(url, params={**params, "limit": 1000, "offset": len(items)}).json()
        items += page["items"]
        if len(items) >= page["total"] or not page["items"]:
            return items


def test_every_part_of_a_snapshot_is_what_its_endpoint_answers(synthetic):
    client, base = synthetic.client, synthetic.base
    resp = client.get(f"{base}/snapshot")
    assert resp.status_code == 200, resp.text[:300]
    snap = resp.json()
    assert (snap["format"], snap["formatVersion"]) == ("archimate-api-snapshot", 1)
    assert snap["exportedBy"] == "default" and snap["exportedAt"].endswith("Z")
    assert snap["model"] == client.get(base).json()
    assert snap["elements"] == _all(client, f"{base}/elements")
    assert snap["relationships"] == _all(client, f"{base}/relationships")
    assert snap["views"] == _all(client, f"{base}/views")
    assert snap["views"], "the synthetic model has views"
    for view in snap["views"]:
        content = client.get(f"{base}/views/{view['id']}/content").json()
        assert snap["viewContents"][str(view["id"])] == {"nodes": content["nodes"], "connections": content["connections"]}
    assert snap["organizations"] == client.get(f"{base}/organizations").json()
    assert snap["propertyDefinitions"] == _all(client, f"{base}/property-definitions")
    assert snap["modelProperties"] == _all(client, f"{base}/properties")
    assert snap["metadata"] == client.get(f"{base}/metadata").json()
    assert snap["stats"] == client.get(f"{base}/stats").json()
    assert snap["propertyIndex"] == client.get(f"{base}/properties/index", params={"owner": "element", "maxValues": 1000}).json()
    report = client.get(f"{base}/analysis/quality", params={"limit": 1000}).json()["checks"]
    assert snap["quality"] == {check: answer["items"] for check, answer in report.items()}
    assert any(e["properties"] for e in snap["elements"]), "elements come complete, with their properties"


def test_a_snapshot_is_cached_by_the_models_revision(synthetic):
    client, base = synthetic.client, synthetic.base
    first = client.get(f"{base}/snapshot")
    again = client.get(f"{base}/snapshot", headers={"If-None-Match": first.headers["etag"]})
    assert again.status_code == 304


def test_a_reader_may_take_a_snapshot(synthetic, unauthenticated_client):
    resp = unauthenticated_client.get(f"{synthetic.base}/snapshot", headers={"X-API-Key": READER_KEY})
    assert resp.status_code == 200 and resp.json()["exportedBy"] == "test-reader"
