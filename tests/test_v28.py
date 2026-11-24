"""
Release 2.8.0: .archimate files and linked models (BL-42).

Most tests put a stand-in for Archi in place: their ".archimate" files hold
exchange XML, which the stand-in returns as it is, so they run in no time and
without Archi. The tests at the end run the real Archi and are skipped where
it is not installed.
"""

from __future__ import annotations

import datetime
import shutil

import pytest
from lxml import etree

from app.config import settings
from app.services import model_links
from app.services.archi_cli import archi_executable, is_archimate

from .conftest import EDITOR_KEY, FIXTURES_DIR, READER_KEY

SYNTHETIC = (FIXTURES_DIR / "Synthetic_Model.xml").read_bytes()
SYNTHETIC_ARCHIMATE = FIXTURES_DIR / "Synthetic_Model.archimate"
AM = "{http://www.opengroup.org/xsd/archimate/3.0/}"


def ids(change: dict) -> dict:
    """What `changes` said before BL-36 added the items by name (3.10.0)."""
    return {k: change[k] for k in ("added", "removed", "kept")}


def renamed(xml: bytes, old: str, new: str) -> bytes:
    """The file with one element's name changed: a new version of the model."""
    root = etree.fromstring(xml)
    for name in root.iter(f"{AM}name"):
        if name.text == old:
            name.text = new
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


class Folder:
    """A folder whose files may be linked; `calls` lists the files the stand-in for Archi converted."""

    def __init__(self, path):
        self.path, self.calls = path, []

    def __truediv__(self, name):
        return self.path / name

    def __str__(self):
        return str(self.path)


@pytest.fixture()
def folder(tmp_path, monkeypatch):
    """A folder whose files may be linked, and the stand-in for Archi."""
    monkeypatch.setattr(settings, "linked_files_dirs", str(tmp_path))
    found = Folder(tmp_path)

    def convert(path):
        found.calls.append(path)
        return path.read_bytes()

    monkeypatch.setattr(model_links, "archimate_file_to_exchange", convert)
    monkeypatch.setattr(model_links, "require_archi", lambda: None)
    return found


@pytest.fixture()
def linked(client, folder):
    """The synthetic model, imported from a linked file that is updated by hand."""
    path = folder / "model.archimate"
    path.write_bytes(SYNTHETIC)
    resp = client.post("/api/v2/models/linked", json={"path": str(path)})
    assert resp.status_code == 201, resp.text
    body = resp.json()
    body["path"] = path
    body["base"] = f"/api/v2/models/{body['model']['id']}"
    return body


# ---------------------------------------------------------------- linking

def test_link_imports_a_new_model(client, linked):
    assert linked["status"] == "imported"
    assert linked["model"]["xmiIdentifier"] == "synthetic-model"
    link = linked["link"]
    assert link["path"] == str(linked["path"].resolve())
    assert link["intervalMinutes"] is None and link["nextCheckAt"] is None
    assert link["lastStatus"] == "updated" and link["lastUpdatedAt"].endswith("Z")
    assert client.get(f"{linked['base']}/link").json() == link
    assert client.get(f"{linked['base']}/stats").json()["elements"]["total"] == 30


def test_all_links_in_one_request(client, linked, model):
    links = client.get("/api/v2/models/links").json()
    assert links == {"items": [client.get(f"{linked['base']}/link").json()]}
    assert client.delete(f"{linked['base']}/link").status_code == 204
    assert client.get("/api/v2/models/links").json() == {"items": []}


def test_linking_a_file_of_an_existing_model_replaces_it(client, folder, synthetic):
    path = folder / "m.archimate"
    path.write_bytes(renamed(SYNTHETIC, "ERP", "ERP 2"))
    resp = client.post("/api/v2/models/linked", json={"path": str(path), "intervalMinutes": 30})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "updated" and body["model"]["id"] == synthetic.id
    assert body["link"]["intervalMinutes"] == 30
    assert body["changes"]["elements"]["kept"] == 30


def test_a_model_is_linked_to_one_file(client, folder, linked):
    other = folder / "other.archimate"
    other.write_bytes(SYNTHETIC)
    resp = client.post("/api/v2/models/linked", json={"path": str(other)})
    assert resp.status_code == 409
    assert "already linked to" in resp.json()["message"]


@pytest.mark.parametrize("path, code, text", [
    ("relative.archimate", 422, "must be absolute"),
    ("{folder}/model.txt", 422, "Only .archimate and .xml files"),
    ("{folder}/missing.archimate", 422, "No such file"),
    ("{outside}/model.archimate", 403, "LINKED_FILES_DIRS"),
    ("{folder}/../model.archimate", 403, "LINKED_FILES_DIRS"),
])
def test_which_files_may_be_linked(client, folder, tmp_path_factory, path, code, text):
    outside = tmp_path_factory.mktemp("outside")
    for where in (folder, outside):
        (where / "model.txt").write_bytes(SYNTHETIC)
        (where / "model.archimate").write_bytes(SYNTHETIC)
    resp = client.post("/api/v2/models/linked", json={"path": path.format(folder=folder, outside=outside)})
    assert resp.status_code == code, resp.text
    assert text in resp.json()["message"]


def test_linking_is_off_without_folders(client, folder, monkeypatch):
    monkeypatch.setattr(settings, "linked_files_dirs", "")
    (folder / "m.archimate").write_bytes(SYNTHETIC)
    resp = client.post("/api/v2/models/linked", json={"path": str(folder / "m.archimate")})
    assert resp.status_code == 503
    assert resp.json()["code"] == "SERVICE_UNAVAILABLE"


def test_linking_needs_archi(client, folder, monkeypatch):
    from app.services import archi_cli

    monkeypatch.setattr(model_links, "require_archi", archi_cli.require_archi)
    monkeypatch.setattr(settings, "archi_path", str(folder / "no-archi.exe"))
    (folder / "m.archimate").write_bytes(SYNTHETIC)
    resp = client.post("/api/v2/models/linked", json={"path": str(folder / "m.archimate")})
    assert resp.status_code == 503
    assert "Archi is not available" in resp.json()["message"]


# ---------------------------------------------------------------- read-only

def test_a_linked_model_is_read_only(client, linked):
    base = linked["base"]
    element = client.get(f"{base}/elements", params={"limit": 1}).json()["items"][0]
    for resp in (
        client.put(f"{base}/elements/{element['id']}", json={"name": "Changed"}),
        client.post(f"{base}/elements", json={"xmiIdentifier": "e-new", "type": "Node", "name": "New"}),
        client.delete(f"{base}/elements/{element['id']}"),
        client.put(f"/api/v2/models/{linked['model']['id']}", json={"name": "Renamed"}),
    ):
        assert resp.status_code == 409, resp.text
        assert "is read-only" in resp.json()["message"]
    # reading, also with POST, still works
    assert client.post(f"{base}/resolve", json={"xmiIdentifiers": ["app-erp"]}).status_code == 200


def test_an_upload_does_not_replace_a_linked_model(client, linked):
    for params in ({"replace": "true"}, {"replace": "true", "dryRun": "true"}):
        resp = client.post("/api/v2/models/import", params=params,
                           files={"file": ("m.xml", SYNTHETIC, "application/xml")})
        assert resp.status_code == 409, resp.text
        assert "unlink it first" in resp.json()["message"]


def test_unlinking_makes_it_editable(client, linked):
    base = linked["base"]
    assert client.delete(f"{base}/link").status_code == 204
    assert client.get(f"{base}/link").status_code == 404
    element = client.get(f"{base}/elements", params={"limit": 1}).json()["items"][0]
    assert client.put(f"{base}/elements/{element['id']}", json={"name": "Changed"}).status_code == 200


def test_a_linked_model_can_be_deleted(client, linked):
    assert client.delete(linked["base"]).status_code == 204
    assert client.get(f"{linked['base']}/link").status_code == 404


# ---------------------------------------------------------------- updating

def test_an_unchanged_file_is_not_converted_again(client, folder, linked):
    revision = client.get(linked["base"]).json()["revision"]
    calls = len(folder.calls)
    body = client.post(f"{linked['base']}/link/update").json()
    assert body["status"] == "unchanged"
    assert len(folder.calls) == calls, "not converted"
    assert client.get(linked["base"]).json()["revision"] == revision
    assert body["link"]["lastStatus"] == "unchanged"
    forced = client.post(f"{linked['base']}/link/update", params={"force": "true"}).json()
    assert forced["status"] == "updated" and len(folder.calls) == calls + 1


def test_a_changed_file_updates_the_model_and_keeps_the_link(client, linked):
    base = linked["base"]
    revision = client.get(base).json()["revision"]
    linked["path"].write_bytes(renamed(SYNTHETIC, "ERP", "ERP, version 2"))
    resp = client.post(f"{base}/link/update")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "updated"
    assert body["model"]["id"] == linked["model"]["id"]
    assert body["model"]["revision"] == revision + 1
    assert ids(body["changes"]["elements"]) == {"added": [], "removed": [], "kept": 30}
    names = [e["name"] for e in client.get(f"{base}/elements", params={"limit": 1000}).json()["items"]]
    assert "ERP, version 2" in names
    assert client.get(f"{base}/link").json()["path"] == linked["link"]["path"]


def test_a_failed_update_is_recorded(client, linked):
    base = linked["base"]
    linked["path"].unlink()
    resp = client.post(f"{base}/link/update")
    assert resp.status_code == 422
    link = client.get(f"{base}/link").json()
    assert link["lastStatus"] == "failed" and "No such file" in link["lastMessage"]
    assert link["lastUpdatedAt"] == linked["link"]["lastUpdatedAt"]


def test_a_file_that_now_holds_another_model_is_refused(client, linked):
    linked["path"].write_bytes(SYNTHETIC.replace(b'identifier="synthetic-model"', b'identifier="another-model"', 1))
    resp = client.post(f"{linked['base']}/link/update")
    assert resp.status_code == 409
    assert "now holds the model 'another-model'" in resp.json()["message"]
    assert client.get(f"{linked['base']}/link").json()["lastStatus"] == "failed"


def test_put_changes_the_interval_without_converting(client, folder, linked):
    calls = len(folder.calls)
    resp = client.put(f"{linked['base']}/link", json={"path": linked["link"]["path"], "intervalMinutes": 15})
    assert resp.status_code == 200, resp.text
    assert resp.json()["intervalMinutes"] == 15 and len(folder.calls) == calls


def test_put_links_an_existing_model_to_its_file_only(client, folder, synthetic, model):
    path = folder / "synthetic.archimate"
    path.write_bytes(SYNTHETIC)
    wrong = client.put(f"/api/v2/models/{model['id']}/link", json={"path": str(path)})
    assert wrong.status_code == 409 and "holds the model 'synthetic-model'" in wrong.json()["message"]
    assert client.get(f"/api/v2/models/{model['id']}/link").status_code == 404
    right = client.put(f"{synthetic.base}/link", json={"path": str(path), "intervalMinutes": 60})
    assert right.status_code == 200, right.text
    assert right.json()["intervalMinutes"] == 60 and right.json()["lastStatus"] == "updated"


def test_roles(client, linked):
    def as_(key):
        return {"X-API-Key": key}

    base = linked["base"]
    assert client.get(f"{base}/link", headers=as_(READER_KEY)).status_code == 200
    assert client.post(f"{base}/link/update", headers=as_(READER_KEY)).status_code == 403
    assert client.post(f"{base}/link/update", headers=as_(EDITOR_KEY)).status_code == 200
    body = {"path": linked["link"]["path"]}
    assert client.put(f"{base}/link", json=body, headers=as_(EDITOR_KEY)).status_code == 403
    assert client.delete(f"{base}/link", headers=as_(EDITOR_KEY)).status_code == 403
    assert client.post("/api/v2/models/linked", json=body, headers=as_(EDITOR_KEY)).status_code == 403


def test_unknown_model(client, folder):
    assert client.get("/api/v2/models/999999/link").status_code == 404
    assert client.post("/api/v2/models/999999/link/update").status_code == 404


# ---------------------------------------------------------------- the scheduler

def test_the_scheduler_updates_links_when_they_are_due(client, folder, linked):
    base = linked["base"]
    client.put(f"{base}/link", json={"path": linked["link"]["path"], "intervalMinutes": 10})
    checked = datetime.datetime.fromisoformat(client.get(f"{base}/link").json()["lastCheckedAt"]).replace(tzinfo=None)
    model_id = linked["model"]["id"]
    assert model_links.run_due_links(checked + datetime.timedelta(minutes=9)) == []
    linked["path"].write_bytes(renamed(SYNTHETIC, "ERP", "ERP, scheduled"))
    assert model_links.run_due_links(checked + datetime.timedelta(minutes=10)) == [model_id]
    link = client.get(f"{base}/link").json()
    assert link["lastStatus"] == "updated"
    assert link["nextCheckAt"] == (checked + datetime.timedelta(minutes=20)).isoformat() + "Z"
    # nothing changed since: checked, not converted
    calls = len(folder.calls)
    assert model_links.run_due_links(checked + datetime.timedelta(minutes=21)) == [model_id]
    assert len(folder.calls) == calls
    assert client.get(f"{base}/link").json()["lastStatus"] == "unchanged"


def test_links_without_an_interval_are_left_to_the_user(client, linked):
    assert model_links.run_due_links(datetime.datetime(2100, 1, 1)) == []


# ---------------------------------------------------------------- with the real Archi

needs_archi = pytest.mark.skipif(archi_executable() is None, reason="Archi is not installed")


@needs_archi
def test_import_of_an_archimate_file(client):
    resp = client.post("/api/v2/models/import",
                       files={"file": ("Synthetic_Model.archimate", SYNTHETIC_ARCHIMATE.read_bytes(), "application/octet-stream")})
    assert resp.status_code == 201, resp.text
    base = f"/api/v2/models/{resp.json()['model']['id']}"
    stats = client.get(f"{base}/stats").json()
    assert (stats["elements"]["total"], stats["relationships"]["total"], stats["views"]["total"]) == (30, 31, 4)


@needs_archi
def test_export_as_archimate(client, synthetic):
    resp = client.get(f"{synthetic.base}/export", params={"format": "archimate"})
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-disposition"].endswith('.archimate"')
    assert is_archimate(resp.content)
    assert b'name="Synthetic Test Model"' in resp.content


@needs_archi
def test_linked_archimate_file(client, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "linked_files_dirs", str(tmp_path))
    path = tmp_path / "model.archimate"
    shutil.copy(SYNTHETIC_ARCHIMATE, path)
    resp = client.post("/api/v2/models/linked", json={"path": str(path)})
    assert resp.status_code == 201, resp.text
    base = f"/api/v2/models/{resp.json()['model']['id']}"
    assert client.get(f"{base}/stats").json()["elements"]["total"] == 30
    assert client.post(f"{base}/link/update").json()["status"] == "unchanged"


def test_a_broken_archimate_upload_is_refused(client, monkeypatch):
    from app.routers.v2 import models as v2_models
    from app.services.archi_cli import ArchiError

    def fail(_data):
        raise ArchiError("java.io.IOException: This model is incompatible.")

    monkeypatch.setattr(v2_models, "require_archi", lambda: None)
    monkeypatch.setattr(v2_models, "archimate_bytes_to_exchange", fail)
    data = b'<?xml version="1.0"?><archimate:model xmlns:archimate="http://www.archimatetool.com/archimate" name="x"/>'
    resp = client.post("/api/v2/models/import", files={"file": ("x.archimate", data, "application/octet-stream")})
    assert resp.status_code == 422
    assert resp.json()["message"] == "Archi could not convert the file: java.io.IOException: This model is incompatible."
