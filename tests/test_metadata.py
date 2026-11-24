def test_create_metadata_block(client, model):
    resp = client.post(
        f"/api/v2/models/{model['id']}/metadata",
        json={"schemaName": "Dublin Core", "schemaVersion": "1.1", "content": "<dc:title>x</dc:title>"},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["schemaName"] == "Dublin Core"
    assert body["content"] == "<dc:title>x</dc:title>"


def test_list_metadata_blocks_ordered_by_sort_order(client, model):
    client.post(
        f"/api/v2/models/{model['id']}/metadata",
        json={"content": "<a/>", "sortOrder": 1},
    )
    client.post(
        f"/api/v2/models/{model['id']}/metadata",
        json={"content": "<b/>", "sortOrder": 0},
    )
    resp = client.get(f"/api/v2/models/{model['id']}/metadata")
    assert resp.status_code == 200
    blocks = resp.json()
    assert len(blocks) == 2
    assert blocks[0]["content"] == "<b/>"
    assert blocks[1]["content"] == "<a/>"


def test_get_metadata_block_not_found(client, model):
    resp = client.get(f"/api/v2/models/{model['id']}/metadata/999999")
    assert resp.status_code == 404


def test_update_metadata_block(client, model):
    block = client.post(
        f"/api/v2/models/{model['id']}/metadata", json={"content": "<a/>"}
    ).json()
    resp = client.put(
        f"/api/v2/models/{model['id']}/metadata/{block['id']}",
        json={"content": "<b/>"},
    )
    assert resp.status_code == 200
    assert resp.json()["content"] == "<b/>"


def test_delete_metadata_block(client, model):
    block = client.post(
        f"/api/v2/models/{model['id']}/metadata", json={"content": "<a/>"}
    ).json()
    resp = client.delete(f"/api/v2/models/{model['id']}/metadata/{block['id']}")
    assert resp.status_code == 204
    assert client.get(f"/api/v2/models/{model['id']}/metadata/{block['id']}").status_code == 404
