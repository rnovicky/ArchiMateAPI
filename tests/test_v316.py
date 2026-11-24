"""
Release 3.16.0: what a replace would undo (BL-57, BROWSER_EDITING.md).

A model that is not linked is mastered here once it is changed through the API: a replace from a file (an import
with replace=true, or linking it to a file) would undo those changes, and is refused unless overwriteChanges=true.
The answer says what would be undone; a dry run says it too. A linked model's own updates are not concerned.
"""

from __future__ import annotations

import pytest

from app.config import settings
from app.services import archi_cli, model_links

from .conftest import EDITOR_KEY
from .test_v315 import Shop, _create, _import, _xml


@pytest.fixture()
def shop(client) -> Shop:
    resp = _import(client, _xml())
    assert resp.status_code == 201, resp.text
    return Shop(client, resp.json()["model"])


def test_a_replace_of_a_model_changed_since_its_import_is_refused_and_says_what_it_would_undo(shop, unauthenticated_client):
    client = shop.client
    element = shop.ids("elements")["ba1"]
    assert client.put(f"{shop.base}/elements/{element}", json={"name": "Client"}).status_code == 200
    edited = unauthenticated_client.put(f"{shop.base}/elements/{shop.ids('elements')['br1']}", json={"name": "Purchaser"},
                                        headers={"X-API-Key": EDITOR_KEY, "X-Client": "ArchiMate Browser 2.23.0"})
    assert edited.status_code == 200, edited.text

    refused = _import(client, _xml(), replace="true")
    assert refused.status_code == 409, refused.text
    body = refused.json()
    assert "changed 2 time(s) through the API since its last import" in body["message"]
    assert "overwriteChanges=true" in body["message"]
    undoes = body["undoes"]
    assert undoes["count"] == 2 and undoes["users"] == ["default", "test-editor"]
    assert undoes["clients"] == ["ArchiMate Browser 2.23.0"] and undoes["since"].endswith("Z")
    assert [(e["kind"], e["name"]) for e in undoes["last"]] == [("element", "Purchaser"), ("element", "Client")]
    assert client.get(f"{shop.base}/elements/{element}").json()["name"] == "Client", "nothing changed"

    # a dry run says the same and changes nothing
    dry = _import(client, _xml(), replace="true", dryRun="true")
    assert dry.status_code == 200, dry.text
    assert dry.json()["changes"]["undoes"]["count"] == 2
    assert client.get(f"{shop.base}/elements/{element}").json()["name"] == "Client"

    # asked for: replaced, and the answer says what it undid
    done = _import(client, _xml(), replace="true", overwriteChanges="true")
    assert done.status_code == 200, done.text
    assert done.json()["changes"]["undoes"]["count"] == 2
    assert client.get(f"{shop.base}/elements/{shop.ids('elements')['ba1']}").json()["name"] == "Customer"
    history = client.get(f"{shop.base}/history", params={"kind": "model"}).json()["items"]
    assert history[0]["op"] == "replace" and history[0]["after"]["undid"] == 2

    # nothing changed since this replace: the next one goes ahead without being asked
    again = _import(client, _xml(), replace="true")
    assert again.status_code == 200, again.text
    assert again.json()["changes"].get("undoes") is None


def test_created_views_are_not_undone_by_a_replace(shop):
    client = shop.client
    view = _create(shop).json()
    client.put(f"{shop.base}/views/{view['id']}/content", json={"nodes": []})
    client.put(f"{shop.base}/views/{view['id']}", json={"name": "Renamed"})
    resp = _import(client, _xml(), replace="true")
    assert resp.status_code == 200, resp.text
    assert resp.json()["changes"].get("undoes") is None
    assert client.get(f"{shop.base}/views/{view['id']}").json()["name"] == "Renamed", "kept"


def test_a_model_made_through_the_api_is_mastered_here(client):
    model = client.post("/api/v2/models", json={"xmiIdentifier": "created-views-model", "name": "Made here"}).json()
    base = f"/api/v2/models/{model['id']}"
    client.post(f"{base}/elements", json={"xmiIdentifier": "e-1", "type": "BusinessActor", "name": "Actor"})
    refused = _import(client, _xml(), replace="true", modelId=model["id"])
    assert refused.status_code == 409, refused.text
    assert refused.json()["undoes"]["since"] is None and refused.json()["undoes"]["count"] == 1
    assert _import(client, _xml(), replace="true", modelId=model["id"], overwriteChanges="true").status_code == 200


@pytest.fixture()
def files(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "linked_files_dirs", str(tmp_path))
    monkeypatch.setattr(settings, "archi_path", str(tmp_path / "no-archi.exe"))
    monkeypatch.setattr(model_links, "require_archi", archi_cli.require_archi)
    return tmp_path


def test_linking_a_changed_model_to_a_file_needs_the_same_word(shop, files):
    client = shop.client
    client.put(f"{shop.base}/elements/{shop.ids('elements')['ba1']}", json={"name": "Client"})
    path = files / "Shop.xml"
    path.write_bytes(_xml())
    refused = client.post("/api/v2/models/linked", json={"path": str(path)})
    assert refused.status_code == 409, refused.text
    assert refused.json()["undoes"]["count"] == 1
    assert client.get(f"{shop.base}/link").status_code == 404, "not linked"
    linked = client.post("/api/v2/models/linked", json={"path": str(path)}, params={"overwriteChanges": "true"})
    assert linked.status_code == 200, linked.text

    # the linked model's own updates are not concerned: a created view is the only change it takes, and it is kept
    _create(shop)
    path.write_bytes(_xml(name="Shop 2"))
    update = client.post(f"{shop.base}/link/update")
    assert update.status_code == 200, update.text
    assert update.json()["status"] == "updated"


# ---------------------------------------------------------------- BL-58: the master of a model

def test_a_model_says_who_is_its_master_and_how_much_was_changed_here(shop, files):
    client = shop.client
    model = client.get(shop.base).json()
    assert (model["master"], model["editedSinceImport"]) == ("api", 0), "imported, not changed since"
    client.put(f"{shop.base}/elements/{shop.ids('elements')['ba1']}", json={"name": "Client"})
    model = client.get(shop.base).json()
    assert (model["master"], model["editedSinceImport"]) == ("api", 1)
    listed = next(m for m in client.get("/api/v2/models").json()["items"] if m["id"] == shop.id)
    assert (listed["master"], listed["editedSinceImport"]) == ("api", 1)

    made = client.post("/api/v2/models", json={"xmiIdentifier": "made-here", "name": "Made here"}).json()
    assert (made["master"], made["editedSinceImport"]) == ("api", 0)

    # linked: the file is the master; unlinked: mastered here again, and its ETag changes with it
    path = files / "Shop.xml"
    path.write_bytes(_xml())
    client.post("/api/v2/models/linked", json={"path": str(path)}, params={"overwriteChanges": "true"})
    linked = client.get(shop.base)
    assert (linked.json()["master"], linked.json()["editedSinceImport"]) == ("file", None)
    assert client.delete(f"{shop.base}/link").status_code == 204
    assert client.get(f"{shop.base}/history", params={"op": "unlink"}).json()["total"] == 1, "recorded (3.17.0)"
    after = client.get(shop.base, headers={"If-None-Match": linked.headers["etag"]})
    assert after.status_code == 200, "not 304: the master changed"
    assert (after.json()["master"], after.json()["editedSinceImport"]) == ("api", 0)


def test_the_changes_of_a_deleted_model_do_not_count_for_the_next_one_with_its_id(client):
    """SQLite gives the id of a deleted model to the next one; the record keeps the deleted model's entries."""
    first = _import(client, _xml()).json()["model"]
    base = f"/api/v2/models/{first['id']}"
    element = client.get(f"{base}/elements", params={"limit": 10}).json()["items"][0]
    client.put(f"{base}/elements/{element['id']}", json={"name": "Changed"})
    assert client.delete(base).status_code == 204
    second = _import(client, _xml()).json()["model"]
    if second["id"] != first["id"]:
        pytest.skip("this database did not give the id again")
    assert client.get(f"/api/v2/models/{second['id']}").json()["editedSinceImport"] == 0
    assert _import(client, _xml(), replace="true").status_code == 200
