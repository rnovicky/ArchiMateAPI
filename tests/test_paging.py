"""
API-1: every list endpoint takes `limit`/`offset` from the one shared
dependency (app/routers/_utils.py), with the same bounds.

The list endpoints are found by reading the route table, so a list endpoint
added later is tested without anyone remembering to add it here.
"""

import pytest

from app.main import app
from app.routers._utils import DEFAULT_PAGE_SIZE

from ._routes import api_routes, default_limit, fill, normalize, paged_routes, without_version

PAGED = [r.path for r in paged_routes()]
DEFAULT_LIMIT = {r.path: default_limit(r) for r in paged_routes()}
# The search pages each of its result groups; its default is smaller (decision D5).
SEARCH = "/api/v2/models/{model_id}/search"


@pytest.fixture()
def ids(client, model):
    """One object of each kind that a list endpoint's path can name."""
    base = f"/api/v2/models/{model['id']}"
    a = client.post(f"{base}/elements", json={"xmiIdentifier": "a", "type": "BusinessActor", "name": "A"}).json()
    b = client.post(f"{base}/elements", json={"xmiIdentifier": "b", "type": "BusinessRole", "name": "B"}).json()
    rel = client.post(
        f"{base}/relationships",
        json={"xmiIdentifier": "r", "type": "Assignment", "sourceElementId": a["id"], "targetElementId": b["id"]},
    ).json()
    view = client.post(f"{base}/views", json={"xmiIdentifier": "v", "name": "V"}).json()
    folder = client.post(f"{base}/organizations", json={"label": "F"}).json()
    return {
        "model_id": model["id"], "element_id": a["id"], "rel_id": rel["id"], "view_id": view["id"],
        "org_id": folder["id"],
    }


def test_there_are_paged_routes():
    assert len(PAGED) >= 15
    assert {p.split("/")[2] for p in PAGED} == {"v2"}


def test_no_route_declares_its_own_limit_or_offset():
    """`limit`/`offset` must come from the shared dependency, never from a handler's own parameters."""
    own = [
        r.path
        for r in api_routes()
        if {p.name for p in r.dependant.query_params} & {"limit", "offset"}
    ]
    assert own == []


@pytest.mark.parametrize("path", PAGED)
def test_maximum_limit_is_accepted(client, ids, path):
    resp = client.get(fill(path, ids), params={"limit": 1000})
    assert resp.status_code == 200, resp.text


@pytest.mark.parametrize("path", PAGED)
@pytest.mark.parametrize("params", [{"limit": 1001}, {"limit": 0}, {"offset": -1}, {"limit": "many"}])
def test_out_of_range_paging_is_rejected(client, ids, path, params):
    resp = client.get(fill(path, ids), params=params)
    assert resp.status_code == 422, resp.text
    assert resp.json()["code"] == "VALIDATION_ERROR"


@pytest.mark.parametrize("path", PAGED)
def test_default_limit(client, ids, path):
    expected = DEFAULT_LIMIT[path]
    assert expected == (50 if path == SEARCH else DEFAULT_PAGE_SIZE)
    # The search needs something to search for; its envelopes are one level down.
    body = client.get(fill(path, ids), params={"q": "a"} if path == SEARCH else None).json()
    # Some responses hold one envelope per kind instead of being one; the quality report one per check.
    groups = body.get("checks", body)
    envelopes = [body] if "limit" in body else [v for v in groups.values() if isinstance(v, dict)]
    assert envelopes
    for envelope in envelopes:
        assert envelope["limit"] == expected
        assert envelope["offset"] == 0


def test_paging_walks_every_item_once(client, model):
    base = f"/api/v2/models/{model['id']}/elements"
    for i in range(7):
        client.post(base, json={"xmiIdentifier": f"e{i}", "type": "BusinessActor", "name": f"E{i}"})

    seen = []
    for offset in (0, 3, 6):
        page = client.get(base, params={"limit": 3, "offset": offset}).json()
        assert page["total"] == 7
        seen += [e["xmiIdentifier"] for e in page["items"]]
    assert seen == [f"e{i}" for i in range(7)]


@pytest.mark.real_model
def test_last_page_of_the_real_model(client, real_model_xml):
    """The acceptance figure of API-1: 1,480 relationships load in two requests of 1,000."""
    imported = client.post(
        "/api/v2/models/import",
        files={"file": (real_model_xml.name, real_model_xml.read_bytes(), "application/xml")},
    ).json()["model"]
    page = client.get(
        f"/api/v2/models/{imported['id']}/relationships", params={"limit": 1000, "offset": 1000}
    ).json()
    assert page["total"] == 1480
    assert len(page["items"]) == 480


def test_openapi_documents_paging_on_exactly_the_paged_routes():
    spec = app.openapi()
    documented = set()
    for path, item in spec["paths"].items():
        refs = {p.get("$ref", "") for p in item.get("get", {}).get("parameters", [])}
        search_limit = "#/components/parameters/searchLimit" in refs
        assert search_limit == (normalize(path) == normalize(SEARCH)), path
        has_limit = "#/components/parameters/limit" in refs or search_limit
        has_offset = "#/components/parameters/offset" in refs
        assert has_limit == has_offset, path
        if has_limit:
            documented.add(normalize(path))
    assert documented == {normalize(p) for p in PAGED}


def test_openapi_limit_bounds_match_the_code():
    parameters = app.openapi()["components"]["parameters"]
    limit = parameters["limit"]["schema"]
    assert (limit["minimum"], limit["maximum"], limit["default"]) == (1, 1000, DEFAULT_PAGE_SIZE)
    search = parameters["searchLimit"]
    assert search["name"] == "limit"
    assert (search["schema"]["minimum"], search["schema"]["maximum"], search["schema"]["default"]) == (
        1, 1000, DEFAULT_LIMIT[SEARCH],
    )


def test_the_lists_v2_added_are_paged():
    paged = {without_version(path) for path in PAGED}
    assert {
        "/models/{model_id}/search",
        "/models/{model_id}/view-links",
        "/models/{model_id}/elements/{element_id}/views",
        "/models/{model_id}/relationships/{rel_id}/views",
        "/models/{model_id}/organizations/{org_id}/contents",
        "/models/{model_id}/views/{view_id}/elements",
    } <= paged
