"""
Release 3.5.0: corrections that predate v2.

* BL-21: every property operation on an element, relationship or view checks
  that the owner belongs to the model in the URL (a regression test: the
  handlers did so already, which the backlog item had not noticed).
* BL-20: an organization node cannot be moved below itself or below one of
  its own descendants.
* BL-2: what clients send is held to the value ranges of the XSD; values
  stored before stay readable.
"""

from __future__ import annotations

import pytest

from .test_properties import _element, _propdef, _relationship, _view

# ---------------------------------------------------------------- BL-21


def _other_model(client):
    resp = client.post("/api/v2/models", json={"xmiIdentifier": "other-model", "name": "Other Model"})
    assert resp.status_code == 201, resp.text
    return resp.json()


@pytest.mark.parametrize("owner", ["elements", "relationships", "views"])
def test_property_operations_check_the_model_in_the_url(client, model, owner):
    pd = _propdef(client, model["id"])
    el = _element(client, model["id"])
    other_el = client.post(f"/api/v2/models/{model['id']}/elements",
                           json={"xmiIdentifier": "el-2", "type": "BusinessActor", "name": "Actor2"}).json()
    owner_id = {"elements": el["id"], "relationships": _relationship(client, model["id"], el["id"], other_el["id"])["id"],
                "views": _view(client, model["id"])["id"]}[owner]
    own = f"/api/v2/models/{model['id']}/{owner}/{owner_id}/properties"
    prop = client.post(own, json={"propertyDefinitionId": pd["id"], "value": "Alice"}).json()
    revision = client.get(f"/api/v2/models/{model['id']}").json()["revision"]

    other = _other_model(client)
    wrong = f"/api/v2/models/{other['id']}/{owner}/{owner_id}/properties"
    assert client.get(wrong).status_code == 404
    assert client.post(wrong, json={"propertyDefinitionId": pd["id"], "value": "Bob"}).status_code == 404
    assert client.get(f"{wrong}/{prop['id']}").status_code == 404
    assert client.put(f"{wrong}/{prop['id']}", json={"value": "Mallory"}).status_code == 404
    assert client.delete(f"{wrong}/{prop['id']}").status_code == 404

    # nothing changed, in either model
    assert client.get(f"{own}/{prop['id']}").json()["value"] == "Alice"
    assert client.get(f"/api/v2/models/{model['id']}").json()["revision"] == revision
    assert client.get(f"/api/v2/models/{other['id']}").json()["revision"] == other["revision"]


def test_a_model_property_of_another_model_is_not_found(client, model):
    pd = _propdef(client, model["id"])
    prop = client.post(f"/api/v2/models/{model['id']}/properties",
                       json={"propertyDefinitionId": pd["id"], "value": "Alice"}).json()
    other = _other_model(client)
    wrong = f"/api/v2/models/{other['id']}/properties/{prop['id']}"
    assert client.get(wrong).status_code == 404
    assert client.put(wrong, json={"value": "Mallory"}).status_code == 404
    assert client.delete(wrong).status_code == 404


# ---------------------------------------------------------------- BL-20


def _folder(client, model_id, label, parent=None):
    resp = client.post(f"/api/v2/models/{model_id}/organizations", json={"label": label, "parentId": parent})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def test_a_folder_cannot_move_below_itself_or_its_descendants(client, model):
    mid = model["id"]
    a = _folder(client, mid, "A")
    b = _folder(client, mid, "B", a)
    c = _folder(client, mid, "C", b)
    url = f"/api/v2/models/{mid}/organizations"
    before = client.get(url).json()
    revision = client.get(f"/api/v2/models/{mid}").json()["revision"]
    for parent in (a, b, c):
        resp = client.put(f"{url}/{a}", json={"parentId": parent})
        assert resp.status_code == 400, (parent, resp.text)
        assert "below itself or below one of its own descendants" in resp.json()["message"]
    assert client.put(f"{url}/{b}", json={"parentId": c}).status_code == 400
    assert client.get(url).json() == before
    assert client.get(f"/api/v2/models/{mid}").json()["revision"] == revision


def test_a_folder_can_still_move_elsewhere(client, model):
    mid = model["id"]
    a = _folder(client, mid, "A")
    b = _folder(client, mid, "B", a)
    d = _folder(client, mid, "D")
    url = f"/api/v2/models/{mid}/organizations"
    assert client.put(f"{url}/{b}", json={"parentId": d}).json()["parentId"] == d
    assert client.put(f"{url}/{a}", json={"parentId": d}).json()["parentId"] == d   # a sibling of b now
    assert client.put(f"{url}/{a}", json={"parentId": None}).json()["parentId"] is None
    assert [n["label"] for n in client.get(url).json()] == ["A", "D"]


# ---------------------------------------------------------------- BL-2


def _node(client, model_id, view_id, **values):
    body = {"xmiIdentifier": "n-1", "type": "Container", "x": 0, "y": 0, "w": 10, "h": 10, **values}
    return client.post(f"/api/v2/models/{model_id}/views/{view_id}/nodes", json=body)


@pytest.mark.parametrize("values", [
    {"x": -1}, {"y": -5}, {"w": 0}, {"h": -10},
    {"style": {"fillColor": {"r": 256, "g": 0, "b": 0}}},
    {"style": {"lineColor": {"r": 0, "g": -1, "b": 0}}},
    {"style": {"fillColor": {"r": 0, "g": 0, "b": 0, "a": 101}}},
    {"style": {"font": {"size": 0}}},
    {"style": {"font": {"size": 9.3}}},
    {"style": {"font": {"color": {"r": 300, "g": 0, "b": 0}}}},
    {"style": {"lineWidth": 0}},
    {"style": {"font": {"style": "bold heavy"}}},
    {"style": {"font": {"style": "  "}}},
])
def test_nodes_out_of_range_are_refused(client, model, values):
    view = _view(client, model["id"])
    resp = _node(client, model["id"], view["id"], **values)
    assert resp.status_code == 422, resp.text
    assert resp.json()["code"] == "VALIDATION_ERROR"


def test_nodes_at_the_edges_of_the_ranges_are_taken(client, model):
    view = _view(client, model["id"])
    style = {"fillColor": {"r": 255, "g": 0, "b": 0, "a": 100}, "lineColor": {"r": 0, "g": 0, "b": 0, "a": 0},
             "font": {"size": 9.5, "style": "bold italic", "color": {"r": 0, "g": 0, "b": 255}}, "lineWidth": 1}
    resp = _node(client, model["id"], view["id"], x=0, y=0, w=1, h=1, style=style)
    assert resp.status_code == 201, resp.text
    assert resp.json()["style"]["font"]["size"] == 9.5
    node = resp.json()["id"]
    url = f"/api/v2/models/{model['id']}/views/{view['id']}/nodes/{node}"
    assert client.put(url, json={"w": 0}).status_code == 422
    assert client.put(url, json={"x": 5, "w": 20}).status_code == 200


def test_connections_out_of_range_are_refused(client, model):
    view = _view(client, model["id"])
    vid = view["id"]
    url = f"/api/v2/models/{model['id']}/views/{vid}/connections"
    base = {"xmiIdentifier": "c-1", "type": "Line"}
    assert client.post(url, json={**base, "bendpoints": [{"x": -1, "y": 0}]}).status_code == 422
    assert client.post(url, json={**base, "sourceAttachment": {"x": 0, "y": -1}}).status_code == 422
    assert client.post(url, json={**base, "style": {"lineColor": {"r": 0, "g": 0, "b": 999}}}).status_code == 422
    created = client.post(url, json={**base, "bendpoints": [{"x": 0, "y": 0}]})
    assert created.status_code == 201, created.text
    assert client.put(f"{url}/{created.json()['id']}", json={"bendpoints": [{"x": 1, "y": -2}]}).status_code == 422


def test_values_stored_before_stay_readable(client, model):
    """A node stored out of range (before 3.5.0, or imported without XSD validation) is still answered."""
    from app.database import SessionLocal
    from app.models.node import Node

    view = _view(client, model["id"])
    node = _node(client, model["id"], view["id"]).json()
    with SessionLocal() as db:
        row = db.get(Node, node["id"])
        row.x, row.w = -3, 0
        row.fill_color_r, row.fill_color_g, row.fill_color_b = 300, 0, 0
        db.commit()
    resp = client.get(f"/api/v2/models/{model['id']}/views/{view['id']}/nodes/{node['id']}")
    assert resp.status_code == 200, resp.text
    assert (resp.json()["x"], resp.json()["w"], resp.json()["style"]["fillColor"]["r"]) == (-3, 0, 300)
