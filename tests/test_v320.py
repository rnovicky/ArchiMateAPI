"""
Release 3.20.0, for the ArchiMate Browser 2.28.0: the picker of files to link (GET /models/link-files), a
diagram of the whole model (subgraph `allElements`) and property searches with AND and OR (`properties`).
"""

from __future__ import annotations

import json

import pytest

from app.config import settings
from app.database import SessionLocal
from app.models.model_link import ModelLink


# ---------------------------------------------------------------- the picker of files to link

@pytest.fixture()
def files(tmp_path, monkeypatch):
    """An allowed folder with a sub-folder, linkable and other files, and a folder that is not allowed."""
    root = tmp_path / "models"
    (root / "Shop").mkdir(parents=True)
    (root / ".git").mkdir()
    (root / "Shop" / "Shop.archimate").write_text("x")
    (root / "b.xml").write_text("<x/>")
    (root / "A.ARCHIMATE").write_text("x")
    (root / "notes.txt").write_text("x")
    (root / ".hidden.xml").write_text("x")
    (tmp_path / "elsewhere").mkdir()
    monkeypatch.setattr(settings, "linked_files_dirs", str(root))
    return root.resolve()


def test_without_a_folder_the_allowed_folders(client, files):
    resp = client.get("/api/v2/models/link-files")
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"folder": None, "parent": None, "folders": [{"name": str(files), "path": str(files)}],
                           "files": [], "truncated": False}


def test_a_folder_lists_its_folders_and_linkable_files(client, files):
    body = client.get("/api/v2/models/link-files", params={"folder": str(files)}).json()
    assert body["folder"] == str(files)
    assert body["parent"] is None, "the folder above an allowed one is not offered"
    assert body["folders"] == [{"name": "Shop", "path": str(files / "Shop")}]
    assert [f["name"] for f in body["files"]] == ["A.ARCHIMATE", "b.xml"], "by name, without regard to case; no .txt, no hidden"
    assert body["files"][1]["size"] == 4 and body["files"][1]["linkedTo"] is None
    shop = client.get("/api/v2/models/link-files", params={"folder": str(files / "Shop")}).json()
    assert shop["parent"] == str(files)
    assert [f["path"] for f in shop["files"]] == [str(files / "Shop" / "Shop.archimate")]


def test_a_linked_file_names_its_model(client, files, model):
    with SessionLocal() as db:
        db.add(ModelLink(model_id=model["id"], path=str(files / "b.xml")))
        db.commit()
    body = client.get("/api/v2/models/link-files", params={"folder": str(files)}).json()
    assert {f["name"]: f["linkedTo"] for f in body["files"]} == {"A.ARCHIMATE": None, "b.xml": model["id"]}


def test_folders_outside_the_allowed_ones_are_refused(client, files):
    assert client.get("/api/v2/models/link-files", params={"folder": str(files.parent / "elsewhere")}).status_code == 403
    assert client.get("/api/v2/models/link-files", params={"folder": str(files / "Shop" / "..") + "/../elsewhere"}).status_code == 403
    assert client.get("/api/v2/models/link-files", params={"folder": str(files / "nothing")}).status_code == 404
    assert client.get("/api/v2/models/link-files", params={"folder": "relative/path"}).status_code == 422


def test_without_allowed_folders_linking_is_off(client, monkeypatch):
    monkeypatch.setattr(settings, "linked_files_dirs", "")
    assert client.get("/api/v2/models/link-files").status_code == 503


# ---------------------------------------------------------------- a diagram of the whole model

def test_subgraph_of_all_elements(client, synthetic_model):
    base = f"/api/v2/models/{synthetic_model['id']}"
    total = client.get(f"{base}/stats").json()["elements"]["total"]
    res = client.post(f"{base}/graph/subgraph", json={"allElements": True}).json()
    assert len(res["elements"]) == total
    assert res["relationships"], "with the relationships among them"
    narrowed = client.post(f"{base}/graph/subgraph", json={"allElements": True, "layers": ["Application"]}).json()
    assert 0 < len(narrowed["elements"]) < total
    assert client.post(f"{base}/graph/subgraph", json={"allElements": True, "elementIds": [1]}).status_code == 422


# ---------------------------------------------------------------- property search with AND and OR

def _found(client, model_id: int, groups, kinds="elements") -> set[str]:
    resp = client.get(f"/api/v2/models/{model_id}/search", params={"properties": json.dumps(groups), "kinds": kinds})
    assert resp.status_code == 200, resp.text
    return {i["name"] for k in kinds.split(",") for i in resp.json()[k]["items"]}


def test_and_within_a_group_or_between_groups(client, synthetic_model):
    mid = synthetic_model["id"]
    finance = [{"name": "Owner", "op": "eq", "value": "Finance"}]
    assert _found(client, mid, [finance]) == {"ERP", "ERP Billing", "Kafka", "Účtování objednávky"}
    assert _found(client, mid, [finance + [{"name": "Cost"}]]) == {"ERP", "Kafka"}, "AND: and has a Cost"
    assert _found(client, mid, [[{"name": "Go-live"}], [{"name": "Cost", "op": "eq", "value": "300"}]]) == {"ERP", "Web Shop"}, "OR"
    assert _found(client, mid, [finance + [{"name": "Cost", "op": "missing"}]]) == {"ERP Billing", "Účtování objednávky"}
    assert _found(client, mid, [[{"name": "Owner", "op": "contains", "value": "integr"}]], "elements,relationships") == {"order events"}


@pytest.mark.parametrize("value", [
    "not json", "[]", "[[]]", json.dumps([[{"name": "Owner"}]] * 11), json.dumps([[{"op": "eq"}]]),
    json.dumps([[{"name": "Owner", "op": "between"}]]), json.dumps([[{"name": "Owner", "op": "eq"}]]),
    json.dumps([[{"name": "Owner", "extra": 1}]]), json.dumps([{"name": "Owner"}]),
])
def test_bad_conditions_are_refused(client, synthetic_model, value):
    resp = client.get(f"/api/v2/models/{synthetic_model['id']}/search", params={"properties": value})
    assert resp.status_code == 422, resp.text


def test_properties_and_property_do_not_go_together(client, synthetic_model):
    resp = client.get(f"/api/v2/models/{synthetic_model['id']}/search",
                      params={"properties": json.dumps([[{"name": "Owner"}]]), "property": "Cost"})
    assert resp.status_code == 422
