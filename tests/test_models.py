def test_create_model(client):
    resp = client.post(
        "/api/v2/models",
        json={"xmiIdentifier": "m-1", "name": "My Model", "version": "1.0", "documentation": "doc"},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["xmiIdentifier"] == "m-1"
    assert body["name"] == "My Model"
    assert body["version"] == "1.0"
    assert body["documentation"] == "doc"
    assert isinstance(body["id"], int)


def test_create_model_missing_required_field_returns_422(client):
    resp = client.post("/api/v2/models", json={"name": "No identifier"})
    assert resp.status_code == 422


def test_duplicate_xmi_identifier_via_create_returns_409(client):
    """See IMPROVEMENTS.md BL-17 — this used to be a bare 500."""
    payload = {"xmiIdentifier": "dup-1", "name": "First"}
    resp1 = client.post("/api/v2/models", json=payload)
    assert resp1.status_code == 201
    resp2 = client.post("/api/v2/models", json={"xmiIdentifier": "dup-1", "name": "Second"})
    assert resp2.status_code == 409


def test_duplicate_xmi_identifier_via_update_returns_409(client):
    client.post("/api/v2/models", json={"xmiIdentifier": "dup-a", "name": "A"})
    m2 = client.post("/api/v2/models", json={"xmiIdentifier": "dup-b", "name": "B"}).json()
    resp = client.put(f"/api/v2/models/{m2['id']}", json={"xmiIdentifier": "dup-a"})
    assert resp.status_code == 409


def test_list_models_pagination(client):
    for i in range(3):
        client.post("/api/v2/models", json={"xmiIdentifier": f"list-{i}", "name": f"Model {i}"})
    resp = client.get("/api/v2/models", params={"limit": 2, "offset": 0})
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] >= 3
    assert len(body["items"]) == 2
    assert body["limit"] == 2
    assert body["offset"] == 0


def test_get_model(client, model):
    resp = client.get(f"/api/v2/models/{model['id']}")
    assert resp.status_code == 200
    assert resp.json()["id"] == model["id"]


def test_get_nonexistent_model_returns_404(client):
    resp = client.get("/api/v2/models/999999")
    assert resp.status_code == 404


def test_update_model_partial(client, model):
    resp = client.put(f"/api/v2/models/{model['id']}", json={"name": "Renamed"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["name"] == "Renamed"
    # Untouched fields survive the partial update.
    assert body["xmiIdentifier"] == model["xmiIdentifier"]


def test_delete_model(client, model):
    resp = client.delete(f"/api/v2/models/{model['id']}")
    assert resp.status_code == 204
    resp = client.get(f"/api/v2/models/{model['id']}")
    assert resp.status_code == 404


def test_delete_model_cascades_to_elements(client, model):
    el_resp = client.post(
        f"/api/v2/models/{model['id']}/elements",
        json={"xmiIdentifier": "el-1", "type": "BusinessActor", "name": "Actor"},
    )
    assert el_resp.status_code == 201
    element_id = el_resp.json()["id"]

    client.delete(f"/api/v2/models/{model['id']}")

    resp = client.get(f"/api/v2/models/{model['id']}/elements/{element_id}")
    assert resp.status_code == 404

