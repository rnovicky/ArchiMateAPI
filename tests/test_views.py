def _element(client, model_id, xmi_id="el-1"):
    return client.post(
        f"/api/v2/models/{model_id}/elements",
        json={"xmiIdentifier": xmi_id, "type": "BusinessActor", "name": xmi_id},
    ).json()


def _relationship(client, model_id, source_id, target_id, xmi_id="rel-1"):
    return client.post(
        f"/api/v2/models/{model_id}/relationships",
        json={"xmiIdentifier": xmi_id, "type": "Serving", "sourceElementId": source_id, "targetElementId": target_id},
    ).json()


def _view(client, model_id, xmi_id="view-1"):
    return client.post(
        f"/api/v2/models/{model_id}/views",
        json={"xmiIdentifier": xmi_id, "name": "Main View"},
    ).json()


# ---------------------------------------------------------------------------
# Views
# ---------------------------------------------------------------------------


def test_create_view(client, model):
    resp = _view(client, model["id"])
    assert resp["name"] == "Main View"
    assert resp["type"] == "Diagram"
    assert resp["properties"] == []


def test_view_crud(client, model):
    view = _view(client, model["id"])

    get_resp = client.get(f"/api/v2/models/{model['id']}/views/{view['id']}")
    assert get_resp.status_code == 200

    put_resp = client.put(
        f"/api/v2/models/{model['id']}/views/{view['id']}", json={"name": "Renamed"}
    )
    assert put_resp.status_code == 200
    assert put_resp.json()["name"] == "Renamed"

    del_resp = client.delete(f"/api/v2/models/{model['id']}/views/{view['id']}")
    assert del_resp.status_code == 204
    assert client.get(f"/api/v2/models/{model['id']}/views/{view['id']}").status_code == 404


def test_duplicate_view_xmi_identifier_returns_409(client, model):
    """See IMPROVEMENTS.md BL-17."""
    _view(client, model["id"], xmi_id="dup-1")
    resp = client.post(
        f"/api/v2/models/{model['id']}/views",
        json={"xmiIdentifier": "dup-1", "name": "Another"},
    )
    assert resp.status_code == 409


def test_list_views_pagination(client, model):
    _view(client, model["id"], xmi_id="v1")
    _view(client, model["id"], xmi_id="v2")
    resp = client.get(f"/api/v2/models/{model['id']}/views")
    assert resp.status_code == 200
    assert resp.json()["total"] == 2


# ---------------------------------------------------------------------------
# Nodes
# ---------------------------------------------------------------------------


def test_create_element_node(client, model):
    view = _view(client, model["id"])
    el = _element(client, model["id"])
    resp = client.post(
        f"/api/v2/models/{model['id']}/views/{view['id']}/nodes",
        json={
            "xmiIdentifier": "node-1",
            "type": "Element",
            "x": 10, "y": 10, "w": 100, "h": 60,
            "elementRefId": el["id"],
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["elementRefId"] == el["id"]
    assert body["children"] == []


def test_create_element_node_without_element_ref_is_rejected(client, model):
    view = _view(client, model["id"])
    resp = client.post(
        f"/api/v2/models/{model['id']}/views/{view['id']}/nodes",
        json={"xmiIdentifier": "node-1", "type": "Element", "x": 0, "y": 0, "w": 10, "h": 10},
    )
    assert resp.status_code == 400


def test_duplicate_node_xmi_identifier_returns_409(client, model):
    """See IMPROVEMENTS.md BL-17."""
    view = _view(client, model["id"])
    payload = {"xmiIdentifier": "dup-1", "type": "Container", "x": 0, "y": 0, "w": 10, "h": 10}
    resp1 = client.post(f"/api/v2/models/{model['id']}/views/{view['id']}/nodes", json=payload)
    assert resp1.status_code == 201
    resp2 = client.post(f"/api/v2/models/{model['id']}/views/{view['id']}/nodes", json=payload)
    assert resp2.status_code == 409


def test_create_container_node_without_element_ref_is_allowed(client, model):
    view = _view(client, model["id"])
    resp = client.post(
        f"/api/v2/models/{model['id']}/views/{view['id']}/nodes",
        json={"xmiIdentifier": "grp-1", "type": "Container", "x": 0, "y": 0, "w": 200, "h": 200},
    )
    assert resp.status_code == 201, resp.text


def test_nested_node_tree(client, model):
    view = _view(client, model["id"])
    el = _element(client, model["id"])
    container = client.post(
        f"/api/v2/models/{model['id']}/views/{view['id']}/nodes",
        json={"xmiIdentifier": "grp-1", "type": "Container", "x": 0, "y": 0, "w": 200, "h": 200},
    ).json()
    child = client.post(
        f"/api/v2/models/{model['id']}/views/{view['id']}/nodes",
        json={
            "xmiIdentifier": "node-1", "type": "Element",
            "x": 10, "y": 10, "w": 50, "h": 30,
            "elementRefId": el["id"], "parentNodeId": container["id"],
        },
    ).json()

    resp = client.get(f"/api/v2/models/{model['id']}/views/{view['id']}/nodes")
    assert resp.status_code == 200
    tree = resp.json()
    assert len(tree) == 1
    assert tree[0]["id"] == container["id"]
    assert len(tree[0]["children"]) == 1
    assert tree[0]["children"][0]["id"] == child["id"]

    single_resp = client.get(
        f"/api/v2/models/{model['id']}/views/{view['id']}/nodes/{container['id']}"
    )
    assert len(single_resp.json()["children"]) == 1


def test_node_style_round_trip(client, model):
    view = _view(client, model["id"])
    el = _element(client, model["id"])
    style = {
        "lineColor": {"r": 45, "g": 45, "b": 45},
        "fillColor": {"r": 123, "g": 123, "b": 223, "a": 50},
        "font": {"name": "Arial", "size": 12.0, "style": "italic"},
        "lineWidth": 2,
    }
    resp = client.post(
        f"/api/v2/models/{model['id']}/views/{view['id']}/nodes",
        json={
            "xmiIdentifier": "node-1", "type": "Element",
            "x": 0, "y": 0, "w": 10, "h": 10,
            "elementRefId": el["id"], "style": style,
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["style"]["lineColor"] == {"r": 45, "g": 45, "b": 45, "a": None}
    assert body["style"]["fillColor"] == {"r": 123, "g": 123, "b": 223, "a": 50}
    assert body["style"]["font"]["name"] == "Arial"
    assert body["style"]["lineWidth"] == 2


def test_update_node_refs_validated(client, model):
    view = _view(client, model["id"])
    el = _element(client, model["id"])
    node = client.post(
        f"/api/v2/models/{model['id']}/views/{view['id']}/nodes",
        json={
            "xmiIdentifier": "node-1", "type": "Element",
            "x": 0, "y": 0, "w": 10, "h": 10, "elementRefId": el["id"],
        },
    ).json()
    resp = client.put(
        f"/api/v2/models/{model['id']}/views/{view['id']}/nodes/{node['id']}",
        json={"parentNodeId": 999999},
    )
    assert resp.status_code == 404


def test_delete_node_cascades_to_children(client, model):
    view = _view(client, model["id"])
    el = _element(client, model["id"])
    container = client.post(
        f"/api/v2/models/{model['id']}/views/{view['id']}/nodes",
        json={"xmiIdentifier": "grp-1", "type": "Container", "x": 0, "y": 0, "w": 200, "h": 200},
    ).json()
    child = client.post(
        f"/api/v2/models/{model['id']}/views/{view['id']}/nodes",
        json={
            "xmiIdentifier": "node-1", "type": "Element",
            "x": 10, "y": 10, "w": 50, "h": 30,
            "elementRefId": el["id"], "parentNodeId": container["id"],
        },
    ).json()

    resp = client.delete(f"/api/v2/models/{model['id']}/views/{view['id']}/nodes/{container['id']}")
    assert resp.status_code == 204

    assert client.get(
        f"/api/v2/models/{model['id']}/views/{view['id']}/nodes/{child['id']}"
    ).status_code == 404


# ---------------------------------------------------------------------------
# Connections
# ---------------------------------------------------------------------------


def _two_nodes(client, model_id, view_id):
    a = _element(client, model_id, xmi_id="a")
    b = _element(client, model_id, xmi_id="b")
    node_a = client.post(
        f"/api/v2/models/{model_id}/views/{view_id}/nodes",
        json={"xmiIdentifier": "node-a", "type": "Element", "x": 0, "y": 0, "w": 10, "h": 10, "elementRefId": a["id"]},
    ).json()
    node_b = client.post(
        f"/api/v2/models/{model_id}/views/{view_id}/nodes",
        json={"xmiIdentifier": "node-b", "type": "Element", "x": 100, "y": 100, "w": 10, "h": 10, "elementRefId": b["id"]},
    ).json()
    return a, b, node_a, node_b


def test_create_relationship_connection(client, model):
    view = _view(client, model["id"])
    a, b, node_a, node_b = _two_nodes(client, model["id"], view["id"])
    rel = _relationship(client, model["id"], a["id"], b["id"])

    resp = client.post(
        f"/api/v2/models/{model['id']}/views/{view['id']}/connections",
        json={
            "xmiIdentifier": "conn-1", "type": "Relationship",
            "sourceNodeId": node_a["id"], "targetNodeId": node_b["id"],
            "relationshipRefId": rel["id"],
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["sourceNodeId"] == node_a["id"]
    assert body["targetNodeId"] == node_b["id"]
    assert body["bendpoints"] == []


def test_duplicate_connection_xmi_identifier_returns_409(client, model):
    """See IMPROVEMENTS.md BL-17."""
    view = _view(client, model["id"])
    payload = {"xmiIdentifier": "dup-1", "type": "Line"}
    resp1 = client.post(f"/api/v2/models/{model['id']}/views/{view['id']}/connections", json=payload)
    assert resp1.status_code == 201
    resp2 = client.post(f"/api/v2/models/{model['id']}/views/{view['id']}/connections", json=payload)
    assert resp2.status_code == 409


def test_relationship_connection_requires_refs_unless_line(client, model):
    view = _view(client, model["id"])
    _, _, node_a, node_b = _two_nodes(client, model["id"], view["id"])

    resp = client.post(
        f"/api/v2/models/{model['id']}/views/{view['id']}/connections",
        json={
            "xmiIdentifier": "conn-1", "type": "Relationship",
            "sourceNodeId": node_a["id"], "targetNodeId": node_b["id"],
        },
    )
    assert resp.status_code == 400


def test_line_connection_does_not_require_refs(client, model):
    view = _view(client, model["id"])
    resp = client.post(
        f"/api/v2/models/{model['id']}/views/{view['id']}/connections",
        json={"xmiIdentifier": "conn-1", "type": "Line"},
    )
    assert resp.status_code == 201, resp.text


def test_connection_with_bendpoints(client, model):
    view = _view(client, model["id"])
    a, b, node_a, node_b = _two_nodes(client, model["id"], view["id"])
    rel = _relationship(client, model["id"], a["id"], b["id"])

    resp = client.post(
        f"/api/v2/models/{model['id']}/views/{view['id']}/connections",
        json={
            "xmiIdentifier": "conn-1", "type": "Relationship",
            "sourceNodeId": node_a["id"], "targetNodeId": node_b["id"],
            "relationshipRefId": rel["id"],
            "bendpoints": [{"x": 5, "y": 5}, {"x": 15, "y": 15}],
        },
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["bendpoints"] == [{"x": 5, "y": 5}, {"x": 15, "y": 15}]


def test_update_connection_replaces_bendpoints(client, model):
    view = _view(client, model["id"])
    a, b, node_a, node_b = _two_nodes(client, model["id"], view["id"])
    rel = _relationship(client, model["id"], a["id"], b["id"])
    conn = client.post(
        f"/api/v2/models/{model['id']}/views/{view['id']}/connections",
        json={
            "xmiIdentifier": "conn-1", "type": "Relationship",
            "sourceNodeId": node_a["id"], "targetNodeId": node_b["id"],
            "relationshipRefId": rel["id"],
            "bendpoints": [{"x": 1, "y": 1}],
        },
    ).json()

    resp = client.put(
        f"/api/v2/models/{model['id']}/views/{view['id']}/connections/{conn['id']}",
        json={"bendpoints": [{"x": 9, "y": 9}, {"x": 20, "y": 20}]},
    )
    assert resp.status_code == 200
    assert resp.json()["bendpoints"] == [{"x": 9, "y": 9}, {"x": 20, "y": 20}]

    # Omitting bendpoints in a subsequent PUT leaves the list untouched
    # (only fields explicitly present in the body are applied).
    resp2 = client.put(
        f"/api/v2/models/{model['id']}/views/{view['id']}/connections/{conn['id']}",
        json={"label": "renamed"},
    )
    assert resp2.json()["bendpoints"] == [{"x": 9, "y": 9}, {"x": 20, "y": 20}]


def test_delete_connection(client, model):
    view = _view(client, model["id"])
    a, b, node_a, node_b = _two_nodes(client, model["id"], view["id"])
    rel = _relationship(client, model["id"], a["id"], b["id"])
    conn = client.post(
        f"/api/v2/models/{model['id']}/views/{view['id']}/connections",
        json={
            "xmiIdentifier": "conn-1", "type": "Relationship",
            "sourceNodeId": node_a["id"], "targetNodeId": node_b["id"],
            "relationshipRefId": rel["id"],
        },
    ).json()
    resp = client.delete(f"/api/v2/models/{model['id']}/views/{view['id']}/connections/{conn['id']}")
    assert resp.status_code == 204
    assert client.get(
        f"/api/v2/models/{model['id']}/views/{view['id']}/connections/{conn['id']}"
    ).status_code == 404


def test_delete_view_cascades_to_nodes_and_connections(client, model):
    view = _view(client, model["id"])
    a, b, node_a, node_b = _two_nodes(client, model["id"], view["id"])
    rel = _relationship(client, model["id"], a["id"], b["id"])
    conn = client.post(
        f"/api/v2/models/{model['id']}/views/{view['id']}/connections",
        json={
            "xmiIdentifier": "conn-1", "type": "Relationship",
            "sourceNodeId": node_a["id"], "targetNodeId": node_b["id"],
            "relationshipRefId": rel["id"],
        },
    ).json()

    resp = client.delete(f"/api/v2/models/{model['id']}/views/{view['id']}")
    assert resp.status_code == 204

    # The element/relationship survive (only view-owned rows cascade), but
    # the view itself and everything nested under it is gone.
    assert client.get(f"/api/v2/models/{model['id']}/elements/{a['id']}").status_code == 200
    assert client.get(f"/api/v2/models/{model['id']}/views/{view['id']}").status_code == 404
    from app.database import SessionLocal
    from app.models.connection import Connection
    from app.models.node import Node
    with SessionLocal() as db:
        assert db.get(Connection, conn["id"]) is None
        assert db.get(Node, node_a["id"]) is None and db.get(Node, node_b["id"]) is None
