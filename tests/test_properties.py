import pytest


def _propdef(client, model_id, xmi_id="pd-1"):
    return client.post(
        f"/api/v2/models/{model_id}/property-definitions",
        json={"xmiIdentifier": xmi_id, "name": "Owner", "dataType": "string"},
    ).json()


def _element(client, model_id):
    return client.post(
        f"/api/v2/models/{model_id}/elements",
        json={"xmiIdentifier": "el-1", "type": "BusinessActor", "name": "Actor"},
    ).json()


def _relationship(client, model_id, source_id, target_id):
    return client.post(
        f"/api/v2/models/{model_id}/relationships",
        json={"xmiIdentifier": "rel-1", "type": "Serving", "sourceElementId": source_id, "targetElementId": target_id},
    ).json()


def _view(client, model_id):
    return client.post(
        f"/api/v2/models/{model_id}/views",
        json={"xmiIdentifier": "view-1", "name": "Main View"},
    ).json()


OWNER_SCOPES = ["model", "element", "relationship", "view"]


def _owner_url_and_ids(client, model):
    """Build (base_url, owner setup) for each of the 4 owner scopes."""
    el = _element(client, model["id"])
    other_el = client.post(
        f"/api/v2/models/{model['id']}/elements",
        json={"xmiIdentifier": "el-2", "type": "BusinessActor", "name": "Actor2"},
    ).json()
    rel = _relationship(client, model["id"], el["id"], other_el["id"])
    view = _view(client, model["id"])

    return {
        "model": f"/api/v2/models/{model['id']}/properties",
        "element": f"/api/v2/models/{model['id']}/elements/{el['id']}/properties",
        "relationship": f"/api/v2/models/{model['id']}/relationships/{rel['id']}/properties",
        "view": f"/api/v2/models/{model['id']}/views/{view['id']}/properties",
    }


@pytest.mark.parametrize("scope", OWNER_SCOPES)
def test_create_and_get_property_value(client, model, scope):
    pd = _propdef(client, model["id"])
    urls = _owner_url_and_ids(client, model)

    resp = client.post(urls[scope], json={"propertyDefinitionId": pd["id"], "value": "Alice"})
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["value"] == "Alice"
    assert body["propertyDefinitionName"] == "Owner"

    get_resp = client.get(f"{urls[scope]}/{body['id']}")
    assert get_resp.status_code == 200
    assert get_resp.json()["value"] == "Alice"


@pytest.mark.parametrize("scope", OWNER_SCOPES)
def test_list_property_values(client, model, scope):
    pd = _propdef(client, model["id"])
    urls = _owner_url_and_ids(client, model)
    client.post(urls[scope], json={"propertyDefinitionId": pd["id"], "value": "Alice"})

    resp = client.get(urls[scope])
    assert resp.status_code == 200
    assert resp.json()["total"] == 1


@pytest.mark.parametrize("scope", OWNER_SCOPES)
def test_update_property_value(client, model, scope):
    pd = _propdef(client, model["id"])
    urls = _owner_url_and_ids(client, model)
    prop = client.post(urls[scope], json={"propertyDefinitionId": pd["id"], "value": "Alice"}).json()

    resp = client.put(f"{urls[scope]}/{prop['id']}", json={"value": "Bob"})
    assert resp.status_code == 200
    assert resp.json()["value"] == "Bob"


@pytest.mark.parametrize("scope", OWNER_SCOPES)
def test_delete_property_value(client, model, scope):
    pd = _propdef(client, model["id"])
    urls = _owner_url_and_ids(client, model)
    prop = client.post(urls[scope], json={"propertyDefinitionId": pd["id"], "value": "Alice"}).json()

    resp = client.delete(f"{urls[scope]}/{prop['id']}")
    assert resp.status_code == 204
    assert client.get(f"{urls[scope]}/{prop['id']}").status_code == 404


def test_multi_value_multi_lang_property(client, model):
    """A single propertyDefinition can have multiple PropertyValue rows,
    each carrying its own lang — mirrors <property><value xml:lang="..."> repetition."""
    pd = _propdef(client, model["id"])
    url = f"/api/v2/models/{model['id']}/properties"

    en = client.post(url, json={"propertyDefinitionId": pd["id"], "value": "Hello", "lang": "en"})
    cs = client.post(url, json={"propertyDefinitionId": pd["id"], "value": "Ahoj", "lang": "cs"})
    assert en.status_code == 201
    assert cs.status_code == 201
    assert en.json()["lang"] == "en"
    assert cs.json()["lang"] == "cs"

    resp = client.get(url)
    assert resp.json()["total"] == 2


def test_property_value_rejects_propdef_from_another_model(client, model):
    other_model = client.post(
        "/api/v2/models", json={"xmiIdentifier": "other-model", "name": "Other"}
    ).json()
    other_pd = _propdef(client, other_model["id"], xmi_id="other-pd")

    resp = client.post(
        f"/api/v2/models/{model['id']}/properties",
        json={"propertyDefinitionId": other_pd["id"], "value": "x"},
    )
    assert resp.status_code == 409
