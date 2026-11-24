"""
API-2: the connections list in the paged envelope (v2), and the content of a
view in one response.

Sizes of the synthetic model's views (tests/fixtures/build_synthetic_model.py):
Overview 12 nodes and 7 connections, Order Process 10 and 7, Technology 5 and
2, Empty View none.
"""

import pytest
from sqlalchemy import event

from app.config import settings
from app.database import engine

VIEWS = {"v-overview": (12, 7), "v-order": (10, 7), "v-tech": (5, 2), "v-empty": (0, 0)}


def _count(nodes):
    return sum(1 + _count(n["children"]) for n in nodes)


# ---------------------------------------------------------------- connections envelope

def test_v2_connections_are_paged_with_a_total(client, synthetic):
    url = f"{synthetic.base}/views/{synthetic.views['v-overview']}/connections"
    page = client.get(url, params={"limit": 3}).json()
    assert (page["total"], page["limit"], page["offset"]) == (7, 3, 0)
    assert len(page["items"]) == 3

    rest = client.get(url, params={"limit": 3, "offset": 6}).json()
    assert rest["total"] == 7 and len(rest["items"]) == 1


def test_v2_connections_keep_document_order_across_pages(client, synthetic):
    url = f"{synthetic.base}/views/{synthetic.views['v-overview']}/connections"
    seen = []
    for offset in (0, 3, 6):
        seen += [c["xmiIdentifier"] for c in client.get(url, params={"limit": 3, "offset": offset}).json()["items"]]
    assert seen == [
        "c-ov-goal-assoc", "c-ov-req-flow", "c-ov-shop-kafka", "c-ov-kafka-erp",
        "c-ov-spec", "c-ov-bent", "c-ov-line",
    ]


def test_empty_view_has_an_empty_envelope(client, synthetic):
    page = client.get(f"{synthetic.base}/views/{synthetic.views['v-empty']}/connections").json()
    assert page == {"items": [], "total": 0, "limit": 100, "offset": 0}


def test_connections_of_an_unknown_view_are_not_found(client, synthetic):
    assert client.get(f"{synthetic.base}/views/999999/connections").status_code == 404


# ---------------------------------------------------------------- content

def _assert_content_matches(client, model, view_id):
    view_url = f"{model.base}/views/{view_id}"
    content = client.get(f"{view_url}/content")
    assert content.status_code == 200, content.text
    body = content.json()
    assert set(body) == {"view", "nodes", "connections"}
    assert body["view"] == client.get(view_url).json()
    assert body["nodes"] == client.get(f"{view_url}/nodes").json()
    assert body["connections"] == model.all(f"views/{view_id}/connections")
    return body


@pytest.mark.parametrize("view", list(VIEWS))
def test_content_equals_the_separate_responses(client, synthetic, view):
    body = _assert_content_matches(client, synthetic, synthetic.views[view])
    assert (_count(body["nodes"]), len(body["connections"])) == VIEWS[view]


def test_content_carries_what_a_drawing_needs(client, synthetic):
    body = client.get(f"{synthetic.base}/views/{synthetic.views['v-overview']}/content").json()
    assert body["view"]["name"] == "Overview"
    assert [p["value"] for p in body["view"]["properties"]] == ["Architecture team"]

    erp = next(n for n in body["nodes"] if n["xmiIdentifier"] == "n-ov-erp")
    assert [c["xmiIdentifier"] for c in erp["children"]] == ["n-ov-billing", "n-ov-stock"]
    shop = next(n for n in body["nodes"] if n["xmiIdentifier"] == "n-ov-shop")
    assert shop["style"]["lineWidth"] == 2

    by_xmi = {c["xmiIdentifier"]: c for c in body["connections"]}
    assert by_xmi["c-ov-shop-kafka"]["bendpoints"] == [{"x": 160, "y": 30}, {"x": 200, "y": 30}]
    # A connection that ends on another connection, declared before it in the file.
    assert by_xmi["c-ov-req-flow"]["targetConnectionId"] == by_xmi["c-ov-shop-kafka"]["id"]
    assert by_xmi["c-ov-req-flow"]["targetNodeId"] is None


def test_content_of_an_unknown_view_is_not_found(client, synthetic, model):
    assert client.get(f"{synthetic.base}/views/999999/content").status_code == 404
    # A view of another model is not found under this one.
    other = f"/api/v2/models/{model['id']}/views/{synthetic.views['v-overview']}/content"
    assert client.get(other).status_code == 404
    assert client.get(f"/api/v2/models/999999/views/{synthetic.views['v-overview']}/content").status_code == 404


def test_content_above_the_size_limit_is_refused(client, synthetic, monkeypatch):
    monkeypatch.setattr(settings, "max_view_content_objects", 7)
    # Technology has 5 nodes and 2 connections: exactly at the limit.
    assert client.get(f"{synthetic.base}/views/{synthetic.views['v-tech']}/content").status_code == 200
    refused = client.get(f"{synthetic.base}/views/{synthetic.views['v-overview']}/content")
    assert refused.status_code == 422
    assert "19 nodes and connections" in refused.json()["message"]
    assert "at most 7" in refused.json()["message"]


def test_content_needs_a_fixed_number_of_queries(client, synthetic):
    """No query per connection or per node: Overview has 7 connections and 12 nodes."""
    statements = []

    def record(_conn, _cursor, statement, *_rest):
        statements.append(statement)

    url = f"{synthetic.base}/views/{synthetic.views['v-overview']}/content"
    event.listen(engine, "before_cursor_execute", record)
    try:
        assert client.get(url).status_code == 200
    finally:
        event.remove(engine, "before_cursor_execute", record)
    selects = [s for s in statements if s.lstrip().upper().startswith("SELECT")]
    # The view, two counts, its property values and their definition, the
    # nodes, the connections, the bendpoints.
    assert len(selects) <= 9, selects


# ---------------------------------------------------------------- real model

@pytest.mark.real_model
def test_content_equals_the_separate_responses_for_every_view_of_the_real_model(client, real_model):
    """Acceptance of API-2: all 72 views."""
    assert len(real_model.views) == 72
    for view_id in real_model.views.values():
        _assert_content_matches(client, real_model, view_id)
