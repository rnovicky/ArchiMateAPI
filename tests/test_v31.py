"""
Release 3.1.0: a model can be linked to an exchange file (.xml) too (BL-47).

The file is imported as it is, without Archi; only an .xml file that holds
Archi's own format goes through Archi, as an .archimate file does.
"""

from __future__ import annotations

import pytest

from app.config import settings
from app.services import archi_cli, model_links

from .test_v28 import SYNTHETIC, renamed

ARCHI_FORMAT = (
    b'<?xml version="1.0" encoding="UTF-8"?>\n'
    b'<archimate:model xmlns:archimate="http://www.archimatetool.com/archimate" name="Shop" id="id-1" version="5.0.0"/>'
)


@pytest.fixture()
def no_archi(tmp_path, monkeypatch):
    """A folder whose files may be linked, on a server without Archi; `calls` lists what Archi was asked to convert."""
    monkeypatch.setattr(settings, "linked_files_dirs", str(tmp_path))
    monkeypatch.setattr(settings, "archi_path", str(tmp_path / "no-archi.exe"))
    monkeypatch.setattr(model_links, "require_archi", archi_cli.require_archi)
    calls = []

    def convert(path):
        calls.append(path)
        return SYNTHETIC

    monkeypatch.setattr(model_links, "archimate_file_to_exchange", convert)
    return tmp_path, calls


def link(client, path, **params):
    return client.post("/api/v2/models/linked", json={"path": str(path)}, params=params)


def test_an_xml_file_is_linked_without_archi(client, no_archi):
    folder, calls = no_archi
    path = folder / "Shop.xml"
    path.write_bytes(SYNTHETIC)
    resp = link(client, path)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["status"] == "imported" and body["model"]["xmiIdentifier"] == "synthetic-model"
    assert body["link"]["path"] == str(path.resolve())
    assert calls == [], "Archi is not asked"
    base = f"/api/v2/models/{body['model']['id']}"
    assert client.get(f"{base}/stats").json()["elements"]["total"] == 30

    # updated from the file, also without Archi
    update = client.post(f"{base}/link/update")
    assert update.json()["status"] == "unchanged"
    path.write_bytes(renamed(SYNTHETIC, "ERP", "ERP 2"))
    update = client.post(f"{base}/link/update")
    assert update.status_code == 200, update.text
    assert update.json()["status"] == "updated" and update.json()["changes"]["elements"]["kept"] == 30
    names = {e["name"] for e in client.get(f"{base}/elements", params={"limit": 100}).json()["items"]}
    assert "ERP 2" in names
    # read-only, as any linked model
    assert client.put(base, json={"name": "Renamed"}).status_code == 409
    assert calls == []


def test_an_xml_file_in_archis_format_goes_through_archi(client, no_archi, monkeypatch):
    folder, calls = no_archi
    path = folder / "archi-saved-as.xml"
    path.write_bytes(ARCHI_FORMAT)
    resp = link(client, path)
    assert resp.status_code == 503 and "Archi is not available" in resp.json()["message"]
    monkeypatch.setattr(model_links, "require_archi", lambda: None)
    resp = link(client, path)
    assert resp.status_code == 201, resp.text
    assert calls == [path.resolve()]


@pytest.mark.parametrize("content, text", [
    (b"not xml at all", "The file is not XML"),
    (b'<?xml version="1.0"?><other xmlns="urn:something"/>', "Root element namespace"),
])
def test_an_xml_file_must_be_an_exchange_file(client, no_archi, content, text):
    folder, _ = no_archi
    path = folder / "wrong.xml"
    path.write_bytes(content)
    resp = link(client, path)
    assert resp.status_code == 422
    assert text in resp.json()["message"]
    assert client.get("/api/v2/models/links").json() == {"items": []}


def test_other_files_are_still_refused(client, no_archi):
    folder, _ = no_archi
    path = folder / "model.txt"
    path.write_bytes(SYNTHETIC)
    resp = link(client, path)
    assert resp.status_code == 422
    assert "Only .archimate and .xml files can be linked" in resp.json()["message"]


def test_an_existing_model_is_linked_to_its_xml_file(client, no_archi, synthetic):
    folder, _ = no_archi
    path = folder / "Synthetic_Model.xml"
    path.write_bytes(SYNTHETIC)
    resp = client.put(f"/api/v2/models/{synthetic.id}/link", json={"path": str(path), "intervalMinutes": 30})
    assert resp.status_code == 200, resp.text
    assert resp.json()["intervalMinutes"] == 30
