"""
API-4: the views that show an element or a relationship, and the
`elementId`/`relationshipId` filters on the views list.

From tests/fixtures/build_synthetic_model.py:

* app-shop is drawn once in Overview and twice in Order Process;
* app-erp is drawn in Overview and in Technology, and is the concept of the
  label n-ov-note in Overview;
* r-flow-kafka-erp is drawn by c-ov-kafka-erp and is the concept of the label
  n-ov-relnote, both in Overview;
* app-orphan is in no view.
"""

import pytest

from .conftest import writable


def _usage(model, kind: str, xmi: str, **params):
    ids = model.elements if kind == "elements" else model.relationships
    return model.client.get(f"{model.base}/{kind}/{ids[xmi]}/views", params=params)


# ---------------------------------------------------------------- elements

def test_element_drawn_several_times(client, synthetic):
    body = _usage(synthetic, "elements", "app-shop").json()
    assert (body["total"], body["limit"], body["offset"]) == (2, 100, 0)
    overview, order = body["items"]

    assert overview["view"] == {
        "id": synthetic.views["v-overview"], "xmiIdentifier": "v-overview",
        "name": "Overview", "type": "Diagram", "viewpoint": "Layered",
    }
    ov_nodes, or_nodes = synthetic.node_ids("v-overview"), synthetic.node_ids("v-order")
    assert overview["nodeIds"] == [ov_nodes["n-ov-shop"]]
    assert overview["labelNodeIds"] == []
    assert order["view"]["name"] == "Order Process"
    assert order["nodeIds"] == [or_nodes["n-or-shop"], or_nodes["n-or-shop2"]]


def test_element_drawn_and_named_by_a_label(client, synthetic):
    overview, tech = _usage(synthetic, "elements", "app-erp").json()["items"]
    ov_nodes, te_nodes = synthetic.node_ids("v-overview"), synthetic.node_ids("v-tech")
    assert overview["nodeIds"] == [ov_nodes["n-ov-erp"]]
    assert overview["labelNodeIds"] == [ov_nodes["n-ov-note"]]
    assert tech["view"]["name"] == "Technology"
    assert tech["nodeIds"] == [te_nodes["n-te-erp"]] and tech["labelNodeIds"] == []
    # The summary of a view leaves out what a list of views does not need.
    assert "documentation" not in tech["view"] and "properties" not in tech["view"]


def test_nested_node_counts(client, synthetic):
    """sw-db is drawn three levels deep in Technology."""
    (tech,) = _usage(synthetic, "elements", "sw-db").json()["items"]
    assert tech["nodeIds"] == [synthetic.node_ids("v-tech")["n-te-db"]]


def test_element_in_no_view(client, synthetic):
    assert _usage(synthetic, "elements", "app-orphan").json() == {
        "items": [], "total": 0, "limit": 100, "offset": 0
    }


def test_element_usage_is_paged_by_view(client, synthetic):
    first = _usage(synthetic, "elements", "app-shop", limit=1).json()
    second = _usage(synthetic, "elements", "app-shop", limit=1, offset=1).json()
    assert first["total"] == second["total"] == 2
    assert [i["view"]["name"] for i in first["items"]] == ["Overview"]
    assert [i["view"]["name"] for i in second["items"]] == ["Order Process"]
    assert _usage(synthetic, "elements", "app-shop", offset=2).json()["items"] == []


def test_views_follow_their_sort_order(client, synthetic):
    """Moving Order Process to the front changes the order of the usage list."""
    order = synthetic.views["v-order"]
    with writable(order):
        assert client.put(f"{synthetic.base}/views/{order}", json={"sortOrder": -1}).status_code == 200
    names = [i["view"]["name"] for i in _usage(synthetic, "elements", "app-shop").json()["items"]]
    assert names == ["Order Process", "Overview"]


def test_unknown_element_is_not_found(client, synthetic, model):
    assert client.get(f"{synthetic.base}/elements/999999/views").status_code == 404
    # An element of another model is not found under this one.
    other = f"/api/v2/models/{model['id']}/elements/{synthetic.elements['app-shop']}/views"
    assert client.get(other).status_code == 404


def _scan(model):
    """element id -> view ids and relationship id -> view ids, from reading every view."""
    by_element: dict[int, set[int]] = {}
    by_relationship: dict[int, set[int]] = {}

    def walk(nodes, view_id):
        for node in nodes:
            for key in ("elementRefId", "conceptRefElementId"):
                if node[key] is not None:
                    by_element.setdefault(node[key], set()).add(view_id)
            if node["conceptRefRelationshipId"] is not None:
                by_relationship.setdefault(node["conceptRefRelationshipId"], set()).add(view_id)
            walk(node["children"], view_id)

    for view_id in model.views.values():
        content = model.client.get(f"{model.base}/views/{view_id}/content").json()
        walk(content["nodes"], view_id)
        for connection in content["connections"]:
            if connection["relationshipRefId"] is not None:
                by_relationship.setdefault(connection["relationshipRefId"], set()).add(view_id)
    return by_element, by_relationship


def _assert_usage_equals_scan(model):
    by_element, by_relationship = _scan(model)
    for kind, ids, expected in (
        ("elements", model.elements, by_element),
        ("relationships", model.relationships, by_relationship),
    ):
        for xmi, item_id in ids.items():
            body = model.client.get(f"{model.base}/{kind}/{item_id}/views", params={"limit": 1000}).json()
            found = {item["view"]["id"] for item in body["items"]}
            assert found == expected.get(item_id, set()), (kind, xmi)
            assert body["total"] == len(found)
    return by_element, by_relationship


def test_every_usage_equals_a_scan_of_all_views(client, synthetic):
    """Acceptance of API-4, on the synthetic model."""
    by_element, by_relationship = _assert_usage_equals_scan(synthetic)
    # Elements shown: 8 in Overview, 7 more in Order Process, 4 more in
    # Technology. Relationships drawn: 5, 7 and 2.
    assert (len(by_element), len(by_relationship)) == (19, 14)


@pytest.mark.real_model
def test_every_usage_equals_a_scan_of_all_views_of_the_real_model(client, real_model):
    _assert_usage_equals_scan(real_model)


# ---------------------------------------------------------------- relationships

def test_relationship_drawn_and_named_by_a_label(client, synthetic):
    body = _usage(synthetic, "relationships", "r-flow-kafka-erp").json()
    assert body["total"] == 1
    (overview,) = body["items"]
    assert overview["view"]["name"] == "Overview"
    assert overview["connectionIds"] == [synthetic.connection_ids("v-overview")["c-ov-kafka-erp"]]
    assert overview["labelNodeIds"] == [synthetic.node_ids("v-overview")["n-ov-relnote"]]


def test_relationship_in_no_view(client, synthetic):
    body = _usage(synthetic, "relationships", "r-assoc-wp-erp").json()
    assert body["items"] == [] and body["total"] == 0


def test_relationship_shown_only_by_a_label(client, synthetic):
    """A label in Technology names a relationship that no connection there draws."""
    tech = synthetic.views["v-tech"]
    with writable(tech):
        label = client.post(
            f"{synthetic.base}/views/{tech}/nodes",
            json={"xmiIdentifier": "n-extra", "type": "Label", "x": 0, "y": 0, "w": 10, "h": 10,
                  "label": "see overview", "conceptRefRelationshipId": synthetic.relationships["r-flow-kafka-erp"]},
        ).json()
    overview, technology = _usage(synthetic, "relationships", "r-flow-kafka-erp").json()["items"]
    assert technology["view"]["name"] == "Technology"
    assert technology["connectionIds"] == [] and technology["labelNodeIds"] == [label["id"]]
    assert len(overview["connectionIds"]) == 1


def test_unknown_relationship_is_not_found(client, synthetic):
    assert client.get(f"{synthetic.base}/relationships/999999/views").status_code == 404


# ---------------------------------------------------------------- filters on the views list

def _view_names(model, **params):
    body = model.client.get(f"{model.base}/views", params=params).json()
    assert body["total"] == len(body["items"])
    return [v["name"] for v in body["items"]]


def test_views_list_filtered_by_element(client, synthetic):
    assert _view_names(synthetic, elementId=synthetic.elements["app-erp"]) == ["Overview", "Technology"]
    assert _view_names(synthetic, elementId=synthetic.elements["app-shop"]) == ["Overview", "Order Process"]
    assert _view_names(synthetic, elementId=synthetic.elements["app-orphan"]) == []
    assert _view_names(synthetic, elementId=999999) == []


def test_views_list_filtered_by_relationship(client, synthetic):
    assert _view_names(synthetic, relationshipId=synthetic.relationships["r-flow-kafka-erp"]) == ["Overview"]
    assert _view_names(synthetic, relationshipId=synthetic.relationships["r-serv-db-erp"]) == ["Technology"]
    assert _view_names(synthetic, relationshipId=synthetic.relationships["r-assoc-wp-erp"]) == []


def test_views_list_filters_are_combined(client, synthetic):
    erp = synthetic.elements["app-erp"]
    assert _view_names(synthetic, elementId=erp, relationshipId=synthetic.relationships["r-serv-db-erp"]) == ["Technology"]
    assert _view_names(
        synthetic, elementId=synthetic.elements["app-shop"],
        relationshipId=synthetic.relationships["r-serv-db-erp"],
    ) == []
    # The filtered list returns full views and is paged like the unfiltered one.
    page = client.get(f"{synthetic.base}/views", params={"elementId": erp, "limit": 1, "offset": 1}).json()
    assert page["total"] == 2 and [v["name"] for v in page["items"]] == ["Technology"]
    assert "properties" in page["items"][0]


def test_views_list_filter_works_in_v1_too(client, synthetic):
    """The list handler is shared by both versions."""
    body = client.get(
        f"/api/v2/models/{synthetic.id}/views", params={"elementId": synthetic.elements["app-erp"]}
    ).json()
    assert [v["name"] for v in body["items"]] == ["Overview", "Technology"]
