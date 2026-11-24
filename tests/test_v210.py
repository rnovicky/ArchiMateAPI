"""
Release 2.10.0: models may share an XMI identifier (BL-45).

A model copied by copying its file keeps the identifier. A plain import of
such a file is refused (409, the models as `candidates`) unless `asNew=true`;
a replacing import needs `modelId` once several models have the identifier;
a linked model is found by its file and its id, never by the identifier alone.
"""

from __future__ import annotations

import pytest
from lxml import etree

from .conftest import FIXTURES_DIR
from .test_v23 import new_version, replace
from .test_v28 import SYNTHETIC, folder, renamed  # noqa: F401  (the fixture)

IMPORT = "/api/v2/models/import"


def upload(client, xml: bytes, **params):
    return client.post(IMPORT, params=params, files={"file": ("model.xml", xml, "application/xml")})


@pytest.fixture()
def copies(client, synthetic):
    """The synthetic model twice: the original and a copy named "Copy", imported with asNew."""
    xml, _ = new_version(name="Copy")
    resp = upload(client, xml, asNew="true")
    assert resp.status_code == 201, resp.text
    return synthetic.id, resp.json()["model"]["id"]


def element_names(client, model_id: int) -> set[str]:
    return {e["name"] for e in client.get(f"/api/v2/models/{model_id}/elements", params={"limit": 500}).json()["items"]}


# ---------------------------------------------------------------- plain import

def test_a_second_copy_is_refused_with_the_candidates(client, synthetic):
    resp = upload(client, SYNTHETIC)
    assert resp.status_code == 409
    body = resp.json()
    assert body["code"] == "CONFLICT" and "asNew=true" in body["message"]
    assert body["candidates"] == [{"id": synthetic.id, "name": "Synthetic Test Model", "revision": 0, "sameName": True}]


def test_as_new_imports_a_separate_model(client, copies):
    original, copy = copies
    assert copy != original
    models = client.get("/api/v2/models").json()["items"]
    assert [(m["id"], m["xmiIdentifier"], m["name"]) for m in models] == [
        (original, "synthetic-model", "Synthetic Test Model"), (copy, "synthetic-model", "Copy"),
    ]
    assert client.get(f"/api/v2/models/{copy}/stats").json()["elements"]["total"] == 30
    # the copy's export keeps the identifier of its file
    root = etree.fromstring(client.get(f"/api/v2/models/{copy}/export").content)
    assert root.get("identifier") == "synthetic-model"


def test_as_new_without_a_model_imports_as_usual(client):
    resp = upload(client, SYNTHETIC, asNew="true")
    assert resp.status_code == 201 and resp.json()["model"]["revision"] == 0


def test_a_dry_run_of_a_copy(client, synthetic):
    resp = upload(client, SYNTHETIC, asNew="true", dryRun="true")
    assert resp.status_code == 200
    assert resp.json()["model"]["id"] is None and resp.json()["dryRun"] is True
    assert client.get("/api/v2/models").json()["total"] == 1


def test_a_third_copy_lists_both(client, copies):
    resp = upload(client, SYNTHETIC)
    assert resp.status_code == 409
    assert [(c["id"], c["sameName"]) for c in resp.json()["candidates"]] == [(copies[0], True), (copies[1], False)]
    xml, _ = new_version(name="Copy")
    assert [c["sameName"] for c in upload(client, xml).json()["candidates"]] == [False, True]


def test_v1_still_refuses_a_second_copy(client, synthetic):
    resp = client.post("/api/v2/models/import", files={"file": ("model.xml", SYNTHETIC, "application/xml")})
    assert resp.status_code == 409
    assert resp.json()["candidates"][0]["id"] == synthetic.id


@pytest.mark.parametrize("params, text", [
    ({"asNew": "true", "replace": "true"}, "cannot be combined"),
    ({"asNew": "true", "expectedRevision": "0"}, "cannot be combined"),
    ({"modelId": "1"}, "needs replace=true"),
])
def test_contradicting_parameters(client, params, text):
    resp = upload(client, SYNTHETIC, **params)
    assert resp.status_code == 422
    assert text in resp.json()["message"]


# ---------------------------------------------------------------- replacing

def test_replace_with_one_model_needs_no_model_id(client, synthetic):
    resp = replace(client, renamed(SYNTHETIC, "ERP", "ERP 2"))
    assert resp.status_code == 200 and resp.json()["model"]["id"] == synthetic.id


def test_replace_among_copies_needs_the_model_id(client, copies):
    resp = replace(client, SYNTHETIC)
    assert resp.status_code == 409
    assert "modelId" in resp.json()["message"]
    assert [c["id"] for c in resp.json()["candidates"]] == list(copies)


def test_replace_one_of_the_copies(client, copies):
    original, copy = copies
    resp = replace(client, renamed(SYNTHETIC, "ERP", "ERP 2"), modelId=str(copy))
    assert resp.status_code == 200, resp.text
    assert resp.json()["model"] == {**resp.json()["model"], "id": copy, "revision": 1}
    assert "ERP 2" in element_names(client, copy)
    assert "ERP 2" not in element_names(client, original)
    assert client.get(f"/api/v2/models/{original}").json()["revision"] == 0


def test_replace_with_expected_revision_and_model_id(client, copies):
    _, copy = copies
    assert replace(client, SYNTHETIC, modelId=str(copy), expectedRevision="5").status_code == 412
    assert replace(client, SYNTHETIC, modelId=str(copy), expectedRevision="0").status_code == 200


def test_a_dry_run_among_copies(client, copies):
    _, copy = copies
    resp = replace(client, SYNTHETIC, modelId=str(copy), dryRun="true")
    assert resp.status_code == 200 and resp.json()["model"]["id"] == copy


def test_the_model_id_must_hold_the_file(client, copies, model):
    resp = replace(client, SYNTHETIC, modelId=str(model["id"]))
    assert resp.status_code == 409
    assert "not 'test-model-1'" in resp.json()["message"]
    assert replace(client, SYNTHETIC, modelId="999").status_code == 404


# ---------------------------------------------------------------- creating and changing a model

def test_create_refuses_an_identifier_in_use(client, synthetic):
    resp = client.post("/api/v2/models", json={"xmiIdentifier": "synthetic-model", "name": "X"})
    assert resp.status_code == 409
    assert resp.json()["candidates"][0]["id"] == synthetic.id


def test_update_refuses_an_identifier_in_use(client, synthetic, model):
    resp = client.put(f"/api/v2/models/{model['id']}", json={"xmiIdentifier": "synthetic-model"})
    assert resp.status_code == 409


def test_a_copy_can_be_changed(client, copies):
    _, copy = copies
    resp = client.put(f"/api/v2/models/{copy}", json={"xmiIdentifier": "synthetic-model", "name": "Copy 2"})
    assert resp.status_code == 200 and resp.json()["name"] == "Copy 2"
    resp = client.put(f"/api/v2/models/{copy}", json={"xmiIdentifier": "synthetic-copy"})
    assert resp.status_code == 200 and resp.json()["xmiIdentifier"] == "synthetic-copy"


# ---------------------------------------------------------------- linked models

def link(client, path, **params):
    return client.post("/api/v2/models/linked", json={"path": str(path)}, params=params)


def test_linking_among_copies_needs_the_model(client, folder, copies):
    path = folder / "m.archimate"
    path.write_bytes(SYNTHETIC)
    resp = link(client, path)
    assert resp.status_code == 409
    assert [c["id"] for c in resp.json()["candidates"]] == list(copies)
    # PUT …/link says which one
    _, copy = copies
    resp = client.put(f"/api/v2/models/{copy}/link", json={"path": str(path)})
    assert resp.status_code == 200, resp.text
    assert resp.json()["modelId"] == copy


def test_link_a_copy_as_new(client, folder, synthetic):
    path = folder / "copy.archimate"
    path.write_bytes(SYNTHETIC)
    resp = link(client, path, asNew="true")
    assert resp.status_code == 201, resp.text
    copy = resp.json()["model"]["id"]
    assert copy != synthetic.id
    # linking the same file again updates the model linked to it, not the original
    path.write_bytes(renamed(SYNTHETIC, "ERP", "ERP 2"))
    resp = link(client, path)
    assert resp.status_code == 200 and resp.json()["model"]["id"] == copy
    assert "ERP 2" in element_names(client, copy) and "ERP 2" not in element_names(client, synthetic.id)


def test_an_update_replaces_the_linked_copy(client, folder, copies):
    original, copy = copies
    path = folder / "m.archimate"
    path.write_bytes(SYNTHETIC)
    assert client.put(f"/api/v2/models/{copy}/link", json={"path": str(path)}).status_code == 200
    path.write_bytes(renamed(SYNTHETIC, "ERP", "ERP 3"))
    resp = client.post(f"/api/v2/models/{copy}/link/update")
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "updated" and resp.json()["model"]["id"] == copy
    assert "ERP 3" in element_names(client, copy) and "ERP 3" not in element_names(client, original)


def test_a_file_is_linked_to_one_model(client, folder, copies):
    original, copy = copies
    path = folder / "m.archimate"
    path.write_bytes(SYNTHETIC)
    assert client.put(f"/api/v2/models/{copy}/link", json={"path": str(path)}).status_code == 200
    resp = client.put(f"/api/v2/models/{original}/link", json={"path": str(path)})
    assert resp.status_code == 409
    assert f"already linked to model {copy}" in resp.json()["message"]
    resp = link(client, path, asNew="true")
    assert resp.status_code == 409


def test_a_copy_of_a_linked_model_in_another_file(client, folder):
    first, second = folder / "a.archimate", folder / "b.archimate"
    first.write_bytes(SYNTHETIC)
    second.write_bytes(SYNTHETIC)
    assert link(client, first).status_code == 201
    resp = link(client, second)
    assert resp.status_code == 409 and "asNew=true" in resp.json()["message"]
    resp = link(client, second, asNew="true")
    assert resp.status_code == 201
    assert len(client.get("/api/v2/models/links").json()["items"]) == 2


def test_the_fixture_file_is_unchanged():
    # the copies are made in memory; the fixture keeps its identifier
    assert etree.fromstring((FIXTURES_DIR / "Synthetic_Model.xml").read_bytes()).get("identifier") == "synthetic-model"
