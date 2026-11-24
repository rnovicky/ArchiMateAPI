def _element(client, model_id, xmi_id="el-1"):
    return client.post(
        f"/api/v2/models/{model_id}/elements",
        json={"xmiIdentifier": xmi_id, "type": "BusinessActor", "name": xmi_id},
    ).json()


def test_create_folder_organization(client, model):
    resp = client.post(
        f"/api/v2/models/{model['id']}/organizations",
        json={"label": "Business"},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["label"] == "Business"
    assert body["children"] == []


def test_create_leaf_reference_organization(client, model):
    el = _element(client, model["id"])
    resp = client.post(
        f"/api/v2/models/{model['id']}/organizations",
        json={"refElementId": el["id"]},
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["refElementId"] == el["id"]
    assert resp.json()["label"] is None


def test_full_tree_nesting(client, model):
    root = client.post(
        f"/api/v2/models/{model['id']}/organizations", json={"label": "Root", "sortOrder": 0}
    ).json()
    child = client.post(
        f"/api/v2/models/{model['id']}/organizations",
        json={"label": "Child", "parentId": root["id"], "sortOrder": 0},
    ).json()
    el = _element(client, model["id"])
    client.post(
        f"/api/v2/models/{model['id']}/organizations",
        json={"refElementId": el["id"], "parentId": child["id"], "sortOrder": 0},
    )

    resp = client.get(f"/api/v2/models/{model['id']}/organizations")
    assert resp.status_code == 200
    tree = resp.json()
    assert len(tree) == 1
    assert tree[0]["label"] == "Root"
    assert len(tree[0]["children"]) == 1
    assert tree[0]["children"][0]["label"] == "Child"
    assert len(tree[0]["children"][0]["children"]) == 1
    assert tree[0]["children"][0]["children"][0]["refElementId"] == el["id"]


def test_get_single_organization_returns_direct_children_only(client, model):
    root = client.post(f"/api/v2/models/{model['id']}/organizations", json={"label": "Root"}).json()
    child = client.post(
        f"/api/v2/models/{model['id']}/organizations",
        json={"label": "Child", "parentId": root["id"]},
    ).json()
    client.post(
        f"/api/v2/models/{model['id']}/organizations",
        json={"label": "Grandchild", "parentId": child["id"]},
    )

    resp = client.get(f"/api/v2/models/{model['id']}/organizations/{root['id']}")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["children"]) == 1
    # One level deep only — grandchild is not expanded.
    assert body["children"][0]["children"] == []


def test_update_organization_validates_new_parent(client, model):
    root = client.post(f"/api/v2/models/{model['id']}/organizations", json={"label": "Root"}).json()
    resp = client.put(
        f"/api/v2/models/{model['id']}/organizations/{root['id']}",
        json={"parentId": 999999},
    )
    assert resp.status_code == 404


def test_delete_organization_cascades_to_children(client, model):
    root = client.post(f"/api/v2/models/{model['id']}/organizations", json={"label": "Root"}).json()
    child = client.post(
        f"/api/v2/models/{model['id']}/organizations",
        json={"label": "Child", "parentId": root["id"]},
    ).json()

    resp = client.delete(f"/api/v2/models/{model['id']}/organizations/{root['id']}")
    assert resp.status_code == 204

    assert client.get(f"/api/v2/models/{model['id']}/organizations/{child['id']}").status_code == 404
