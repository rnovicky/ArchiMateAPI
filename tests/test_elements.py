def _create_element(client, model_id, **overrides):
    payload = {"xmiIdentifier": "el-1", "type": "BusinessActor", "name": "Actor"}
    payload.update(overrides)
    resp = client.post(f"/api/v2/models/{model_id}/elements", json=payload)
    return resp


def test_create_element(client, model):
    resp = _create_element(client, model["id"])
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["type"] == "BusinessActor"
    assert body["name"] == "Actor"
    assert body["properties"] == []


def test_create_element_without_name_is_allowed(client, model):
    """Grouping/Location/AndJunction/OrJunction don't require <name> (see xmi-basic-description.md §2)."""
    resp = _create_element(client, model["id"], xmiIdentifier="grp-1", type="Grouping", name=None)
    assert resp.status_code == 201, resp.text
    assert resp.json()["name"] is None


def test_create_element_in_nonexistent_model_returns_404(client):
    resp = _create_element(client, 999999)
    assert resp.status_code == 404


def test_duplicate_xmi_identifier_via_create_returns_409(client, model):
    """See IMPROVEMENTS.md BL-17."""
    resp1 = _create_element(client, model["id"], xmiIdentifier="dup-1")
    assert resp1.status_code == 201
    resp2 = _create_element(client, model["id"], xmiIdentifier="dup-1")
    assert resp2.status_code == 409


def test_duplicate_xmi_identifier_via_update_returns_409(client, model):
    _create_element(client, model["id"], xmiIdentifier="dup-1")
    other = _create_element(client, model["id"], xmiIdentifier="dup-2").json()
    resp = client.put(
        f"/api/v2/models/{model['id']}/elements/{other['id']}",
        json={"xmiIdentifier": "dup-1"},
    )
    assert resp.status_code == 409


def test_get_element(client, model):
    created = _create_element(client, model["id"]).json()
    resp = client.get(f"/api/v2/models/{model['id']}/elements/{created['id']}")
    assert resp.status_code == 200
    assert resp.json()["id"] == created["id"]


def test_list_elements_filter_by_type_and_name(client, model):
    _create_element(client, model["id"], xmiIdentifier="a", type="BusinessActor", name="Alice")
    _create_element(client, model["id"], xmiIdentifier="b", type="BusinessRole", name="Bob")

    resp = client.get(f"/api/v2/models/{model['id']}/elements", params={"type": "BusinessActor"})
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert len(items) == 1
    assert items[0]["name"] == "Alice"

    resp = client.get(f"/api/v2/models/{model['id']}/elements", params={"name": "bob"})
    items = resp.json()["items"]
    assert len(items) == 1
    assert items[0]["name"] == "Bob"


def test_update_element(client, model):
    created = _create_element(client, model["id"]).json()
    resp = client.put(
        f"/api/v2/models/{model['id']}/elements/{created['id']}",
        json={"name": "Renamed Actor"},
    )
    assert resp.status_code == 200
    assert resp.json()["name"] == "Renamed Actor"
    assert resp.json()["type"] == "BusinessActor"


def test_delete_element(client, model):
    created = _create_element(client, model["id"]).json()
    resp = client.delete(f"/api/v2/models/{model['id']}/elements/{created['id']}")
    assert resp.status_code == 204
    assert client.get(f"/api/v2/models/{model['id']}/elements/{created['id']}").status_code == 404


def test_delete_element_cascades_to_relationships(client, model):
    source = _create_element(client, model["id"], xmiIdentifier="src", name="Source").json()
    target = _create_element(client, model["id"], xmiIdentifier="tgt", name="Target").json()
    rel = client.post(
        f"/api/v2/models/{model['id']}/relationships",
        json={
            "xmiIdentifier": "rel-1",
            "type": "Serving",
            "sourceElementId": source["id"],
            "targetElementId": target["id"],
        },
    ).json()

    client.delete(f"/api/v2/models/{model['id']}/elements/{source['id']}")

    resp = client.get(f"/api/v2/models/{model['id']}/relationships/{rel['id']}")
    assert resp.status_code == 404


def test_neighbours(client, model):
    source = _create_element(client, model["id"], xmiIdentifier="src", name="Source").json()
    target = _create_element(client, model["id"], xmiIdentifier="tgt", name="Target").json()
    client.post(
        f"/api/v2/models/{model['id']}/relationships",
        json={
            "xmiIdentifier": "rel-1",
            "type": "Serving",
            "sourceElementId": source["id"],
            "targetElementId": target["id"],
        },
    )

    out_resp = client.get(f"/api/v2/models/{model['id']}/elements/{source['id']}/neighbours")
    assert out_resp.status_code == 200
    out_body = out_resp.json()
    assert len(out_body["outgoing"]) == 1
    assert out_body["outgoing"][0]["element"]["id"] == target["id"]
    assert len(out_body["incoming"]) == 0

    in_resp = client.get(f"/api/v2/models/{model['id']}/elements/{target['id']}/neighbours")
    in_body = in_resp.json()
    assert len(in_body["incoming"]) == 1
    assert in_body["incoming"][0]["element"]["id"] == source["id"]


def test_neighbours_filter_by_relationship_type(client, model):
    a = _create_element(client, model["id"], xmiIdentifier="a", name="A").json()
    b = _create_element(client, model["id"], xmiIdentifier="b", name="B").json()
    c = _create_element(client, model["id"], xmiIdentifier="c", name="C").json()
    client.post(
        f"/api/v2/models/{model['id']}/relationships",
        json={"xmiIdentifier": "r1", "type": "Serving", "sourceElementId": a["id"], "targetElementId": b["id"]},
    )
    client.post(
        f"/api/v2/models/{model['id']}/relationships",
        json={"xmiIdentifier": "r2", "type": "Triggering", "sourceElementId": a["id"], "targetElementId": c["id"]},
    )

    resp = client.get(
        f"/api/v2/models/{model['id']}/elements/{a['id']}/neighbours",
        params={"relationshipType": "Serving"},
    )
    body = resp.json()
    assert len(body["outgoing"]) == 1
    assert body["outgoing"][0]["relationship"]["type"] == "Serving"
