"""
Release 3.23.0, for the ArchiMate Browser 2.31.0 and the MCP server 1.14.0: on a model mastered here, a view of
the model's source is renamed (name, documentation, viewpoint) and deleted like any item; what it shows stays as the
source has it, and on a model linked to a file it is changed in that file.
"""

from __future__ import annotations

import pytest

from .conftest import READER_KEY
from .test_v315 import Shop, _flat, _import, _xml, linked  # noqa: F401  (linked: a fixture)


@pytest.fixture()
def shop(client) -> Shop:
    resp = _import(client, _xml())
    assert resp.status_code == 201, resp.text
    return Shop(client, resp.json()["model"])


def test_a_source_view_is_renamed(shop):
    view_id = shop.ids("views")["view1"]
    url = f"{shop.base}/views/{view_id}"
    v = shop.client.get(url).json()
    resp = shop.client.put(url, json={"name": "Renamed", "documentation": "Ours now", "viewpoint": "Layered"},
                           headers={"If-Match": f'"{v["version"]}"'})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert (body["name"], body["documentation"], body["viewpoint"], body["origin"]) == ("Renamed", "Ours now", "Layered", "source")
    assert body["version"] != v["version"]
    # what it shows stays
    assert len(list(_flat(shop.client.get(f"{url}/nodes").json()))) == 3


@pytest.mark.parametrize("field, value", [("xmiIdentifier", "other"), ("sortOrder", 5), ("recipe", "d=ty~BusinessActor")])
def test_only_the_name_documentation_and_viewpoint_of_a_source_view(shop, field, value):
    url = f"{shop.base}/views/{shop.ids('views')['view1']}"
    resp = shop.client.put(url, json={field: value})
    assert resp.status_code == 409, resp.text
    assert shop.client.get(url).json()["name"] == "Source view"


def test_a_source_view_is_deleted_with_its_folder_entry_and_the_links_to_it(shop):
    client = shop.client
    source = shop.ids("views")["view1"]
    # a created view that links to it, and the source view filed in a folder
    other = client.post(f"{shop.base}/views", json={"name": "Detail", "content": {"nodes": [
        {"ref": "to", "type": "Label", "label": "Source", "viewId": source, "x": 0, "y": 0, "w": 90, "h": 30}]}}).json()
    folder = client.post(f"{shop.base}/organizations", json={"label": "Views"}).json()
    filed = client.post(f"{shop.base}/changes", json={"operations": [
        {"op": "fileItem", "item": {"kind": "view", "id": source}, "folderId": folder["id"]}]})
    assert filed.status_code == 200, filed.text
    assert client.delete(f"{shop.base}/views/{source}").status_code == 204
    assert client.get(f"{shop.base}/views/{source}").status_code == 404
    nodes = list(_flat(client.get(f"{shop.base}/views/{other['id']}/nodes").json()))
    assert [n["viewRefId"] for n in nodes] == [None], "the drill-down link to it is cleared"
    contents = client.get(f"{shop.base}/organizations/{folder['id']}/contents").json()
    assert contents["views"]["total"] == 0, contents


def test_source_views_in_the_changes(shop):
    client = shop.client
    source = shop.ids("views")["view1"]
    resp = client.post(f"{shop.base}/changes", json={"operations": [
        {"op": "updateView", "view": {"id": source}, "name": "Via changes", "documentation": "x"}]})
    assert resp.status_code == 200, resp.text
    assert client.get(f"{shop.base}/views/{source}").json()["name"] == "Via changes"
    resp = client.post(f"{shop.base}/changes", json={"operations": [{"op": "deleteView", "view": {"id": source}}]})
    assert resp.status_code == 200, resp.text
    assert client.get(f"{shop.base}/views/{source}").status_code == 404


def test_a_reader_renames_no_view(shop, unauthenticated_client):
    unauthenticated_client.headers.update({"X-API-Key": READER_KEY})
    url = f"{shop.base}/views/{shop.ids('views')['view1']}"
    assert unauthenticated_client.put(url, json={"name": "x"}).status_code == 403
    assert unauthenticated_client.delete(url).status_code == 403


def test_on_a_linked_model_the_source_view_is_changed_in_the_file(linked):  # noqa: F811
    shop, _ = linked
    source = shop.ids("views")["view1"]
    url = f"{shop.base}/views/{source}"
    for resp in (shop.client.put(url, json={"name": "Y"}), shop.client.delete(url),
                 shop.client.post(f"{shop.base}/changes", json={"operations": [{"op": "deleteView", "view": {"id": source}}]})):
        assert resp.status_code == 409 and "rename or delete it there" in resp.text, resp.text
    assert shop.client.get(url).json()["name"] == "Source view"
