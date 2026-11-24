"""
API-10: drill-down links between views.

The synthetic model has three (tests/fixtures/build_synthetic_model.py):

* node n-ov-link in Overview -> Order Process, label "Order process ↗";
* connection c-ov-kafka-erp in Overview -> Technology, label "order events";
* node n-or-back in Order Process -> Overview, label "Back to overview".
"""

import pytest

from .conftest import writable


def _links(model, view: str) -> dict:
    resp = model.client.get(f"{model.base}/views/{model.views[view]}/links")
    assert resp.status_code == 200, resp.text
    return resp.json()


# ---------------------------------------------------------------- model-wide index

def test_view_links_of_the_model(client, synthetic):
    body = client.get(f"{synthetic.base}/view-links").json()
    assert (body["total"], body["limit"], body["offset"]) == (3, 100, 0)

    views = synthetic.views
    ov_nodes, or_nodes = synthetic.node_ids("v-overview"), synthetic.node_ids("v-order")
    kafka_erp = synthetic.connection_ids("v-overview")["c-ov-kafka-erp"]
    # Ordered by fromViewId, toViewId; the views were imported in this order.
    assert body["items"] == [
        {"fromViewId": views["v-overview"], "toViewId": views["v-order"],
         "viaNodeId": ov_nodes["n-ov-link"], "viaConnectionId": None, "label": "Order process ↗"},
        {"fromViewId": views["v-overview"], "toViewId": views["v-tech"],
         "viaNodeId": None, "viaConnectionId": kafka_erp, "label": "order events"},
        {"fromViewId": views["v-order"], "toViewId": views["v-overview"],
         "viaNodeId": or_nodes["n-or-back"], "viaConnectionId": None, "label": "Back to overview"},
    ]


def test_view_links_are_paged(client, synthetic):
    url = f"{synthetic.base}/view-links"
    everything = client.get(url).json()["items"]
    pages = [client.get(url, params={"limit": 1, "offset": i}).json() for i in range(4)]
    assert [p["total"] for p in pages] == [3, 3, 3, 3]
    assert [item for p in pages for item in p["items"]] == everything


def test_model_without_views_has_no_links(client, model):
    body = client.get(f"/api/v2/models/{model['id']}/view-links").json()
    assert body == {"items": [], "total": 0, "limit": 100, "offset": 0}
    assert client.get("/api/v2/models/999999/view-links").status_code == 404


# ---------------------------------------------------------------- per view

def test_links_of_a_view(client, synthetic):
    views = synthetic.views
    body = _links(synthetic, "v-overview")
    assert body["viewId"] == views["v-overview"]

    # Outgoing: the node first, then the connection.
    assert body["outgoing"] == [
        {"targetViewId": views["v-order"], "targetViewName": "Order Process",
         "viaNodeId": synthetic.node_ids("v-overview")["n-ov-link"], "viaConnectionId": None,
         "label": "Order process ↗", "elementRefId": None},
        {"targetViewId": views["v-tech"], "targetViewName": "Technology",
         "viaNodeId": None, "viaConnectionId": synthetic.connection_ids("v-overview")["c-ov-kafka-erp"],
         "label": "order events", "elementRefId": None},
    ]
    assert body["incoming"] == [
        {"sourceViewId": views["v-order"], "sourceViewName": "Order Process",
         "viaNodeId": synthetic.node_ids("v-order")["n-or-back"], "viaConnectionId": None,
         "label": "Back to overview", "elementRefId": None},
    ]


def test_view_that_is_only_linked_to(client, synthetic):
    body = _links(synthetic, "v-tech")
    assert body["outgoing"] == []
    assert [(l["sourceViewName"], l["viaNodeId"]) for l in body["incoming"]] == [("Overview", None)]


def test_view_without_links(client, synthetic):
    assert _links(synthetic, "v-empty") == {
        "viewId": synthetic.views["v-empty"], "outgoing": [], "incoming": []
    }


def test_links_of_an_unknown_view_are_not_found(client, synthetic, model):
    assert client.get(f"{synthetic.base}/views/999999/links").status_code == 404
    other = f"/api/v2/models/{model['id']}/views/{synthetic.views['v-overview']}/links"
    assert client.get(other).status_code == 404


def test_link_from_an_element_node_names_the_element(client, synthetic):
    """A box that draws an element and links to a view: elementRefId is set."""
    erp, tech = synthetic.elements["app-erp"], synthetic.views["v-tech"]
    with writable(synthetic.views["v-order"]):
        node = client.post(
            f"{synthetic.base}/views/{synthetic.views['v-order']}/nodes",
            json={"xmiIdentifier": "n-extra", "type": "Element", "x": 0, "y": 0, "w": 10, "h": 10,
                  "elementRefId": erp, "viewRefId": tech},
        )
    assert node.status_code == 201, node.text
    (outgoing,) = [l for l in _links(synthetic, "v-order")["outgoing"] if l["targetViewId"] == tech]
    assert outgoing["elementRefId"] == erp and outgoing["viaNodeId"] == node.json()["id"]
    incoming = _links(synthetic, "v-tech")["incoming"]
    # Incoming links follow the order of their source views: Overview, then Order Process.
    assert [l["sourceViewName"] for l in incoming] == ["Overview", "Order Process"]
    assert incoming[1]["elementRefId"] == erp


def test_view_that_links_to_itself(client, synthetic):
    empty = synthetic.views["v-empty"]
    with writable(empty):
        client.post(
            f"{synthetic.base}/views/{empty}/nodes",
            json={"xmiIdentifier": "n-self", "type": "Label", "x": 0, "y": 0, "w": 10, "h": 10,
                  "label": "top", "viewRefId": empty},
        )
    body = _links(synthetic, "v-empty")
    assert [l["targetViewId"] for l in body["outgoing"]] == [empty]
    assert [l["sourceViewId"] for l in body["incoming"]] == [empty]


def test_deleting_the_target_view_removes_the_link(client, synthetic):
    with writable(synthetic.views["v-tech"]):
        assert client.delete(f"{synthetic.base}/views/{synthetic.views['v-tech']}").status_code == 204
    assert client.get(f"{synthetic.base}/view-links").json()["total"] == 2
    assert [l["targetViewName"] for l in _links(synthetic, "v-overview")["outgoing"]] == ["Order Process"]


def _assert_per_view_links_equal_the_index(model):
    """Acceptance of API-10: for every view, both lists equal the matching part of the index."""
    index = model.all("view-links")

    def key(view_id, link):
        return (view_id, link["viaNodeId"], link["viaConnectionId"], link["label"])

    for view_id in model.views.values():
        body = model.client.get(f"{model.base}/views/{view_id}/links").json()
        outgoing = sorted(key(l["targetViewId"], l) for l in body["outgoing"])
        incoming = sorted(key(l["sourceViewId"], l) for l in body["incoming"])
        assert outgoing == sorted(key(l["toViewId"], l) for l in index if l["fromViewId"] == view_id)
        assert incoming == sorted(key(l["fromViewId"], l) for l in index if l["toViewId"] == view_id)
    return index


def test_per_view_links_equal_the_index(client, synthetic):
    assert len(_assert_per_view_links_equal_the_index(synthetic)) == 3


def test_stats_count_the_same_links(client, synthetic):
    stats = client.get(f"{synthetic.base}/stats").json()
    assert stats["views"]["drillDownLinks"] == client.get(f"{synthetic.base}/view-links").json()["total"] == 3


@pytest.mark.real_model
def test_view_links_of_the_real_model(client, real_model, real_model_xml):
    """
    Acceptance of API-10. Every <viewRef> of the file is a link: each of its
    owners carries one, so none is lost to the "first viewRef only" rule. The
    specification quotes 75 for this model; the file checked on 2026-10-10
    has 76, all on label nodes.
    """
    from lxml import etree

    tags = etree.parse(str(real_model_xml)).xpath(
        "//a:viewRef", namespaces={"a": "http://www.opengroup.org/xsd/archimate/3.0/"}
    )
    owners = {tag.getparent().get("identifier") for tag in tags}
    assert len(owners) == len(tags)

    index = _assert_per_view_links_equal_the_index(real_model)
    assert len(index) == len(tags) == 76
    assert all(link["viaNodeId"] is not None for link in index)
    assert real_model.client.get(f"{real_model.base}/stats").json()["views"]["drillDownLinks"] == 76
