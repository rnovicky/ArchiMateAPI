def test_create_property_definition(client, model):
    resp = client.post(
        f"/api/v2/models/{model['id']}/property-definitions",
        json={"xmiIdentifier": "pd-1", "name": "Owner", "dataType": "string"},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["name"] == "Owner"
    assert body["dataType"] == "string"


def test_list_property_definitions(client, model):
    client.post(
        f"/api/v2/models/{model['id']}/property-definitions",
        json={"xmiIdentifier": "pd-1", "name": "Owner", "dataType": "string"},
    )
    resp = client.get(f"/api/v2/models/{model['id']}/property-definitions")
    assert resp.status_code == 200
    assert resp.json()["total"] == 1


def test_duplicate_xmi_identifier_via_create_returns_409(client, model):
    """See IMPROVEMENTS.md BL-17."""
    payload = {"xmiIdentifier": "dup-1", "name": "Owner", "dataType": "string"}
    resp1 = client.post(f"/api/v2/models/{model['id']}/property-definitions", json=payload)
    assert resp1.status_code == 201
    resp2 = client.post(f"/api/v2/models/{model['id']}/property-definitions", json=payload)
    assert resp2.status_code == 409


def test_get_property_definition_not_found(client, model):
    resp = client.get(f"/api/v2/models/{model['id']}/property-definitions/999999")
    assert resp.status_code == 404


def test_update_property_definition(client, model):
    pd = client.post(
        f"/api/v2/models/{model['id']}/property-definitions",
        json={"xmiIdentifier": "pd-1", "name": "Owner", "dataType": "string"},
    ).json()
    resp = client.put(
        f"/api/v2/models/{model['id']}/property-definitions/{pd['id']}",
        json={"name": "Responsible"},
    )
    assert resp.status_code == 200
    assert resp.json()["name"] == "Responsible"


def test_delete_property_definition_cascades_to_values(client, model):
    pd = client.post(
        f"/api/v2/models/{model['id']}/property-definitions",
        json={"xmiIdentifier": "pd-1", "name": "Owner", "dataType": "string"},
    ).json()
    prop = client.post(
        f"/api/v2/models/{model['id']}/properties",
        json={"propertyDefinitionId": pd["id"], "value": "Alice"},
    ).json()

    resp = client.delete(f"/api/v2/models/{model['id']}/property-definitions/{pd['id']}")
    assert resp.status_code == 204

    assert client.get(f"/api/v2/models/{model['id']}/properties/{prop['id']}").status_code == 404
