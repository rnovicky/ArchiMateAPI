"""
Release 2.3.0: replacing a model with a new version of its exchange file in
one step (BL-33): POST /api/v2/models/import?replace=true.

The new versions are made from tests/fixtures/Synthetic_Model.xml by removing
an element together with everything that refers to it, adding an element
and renaming the model, so that the expected changes follow from the file.
"""

from __future__ import annotations

import pytest
from fastapi import HTTPException
from lxml import etree

from .conftest import FIXTURES_DIR, READER_KEY, SYNTHETIC_WARNINGS

SYNTHETIC = (FIXTURES_DIR / "Synthetic_Model.xml").read_bytes()
NS = "http://www.opengroup.org/xsd/archimate/3.0/"
XSI = "http://www.w3.org/2001/XMLSchema-instance"
_REFS = ("identifierRef", "source", "target", "elementRef", "relationshipRef", "conceptRef")
_REMOVABLE = {"element", "relationship", "node", "connection", "item"}


def ids(change: dict) -> dict:
    """What `changes` said before BL-36 added the items by name (3.10.0)."""
    return {k: change[k] for k in ("added", "removed", "kept")}


def new_version(remove: str | None = None, add: str | None = None, name: str | None = None) -> tuple[bytes, dict]:
    """
    The synthetic model without the concept *remove* and everything that
    refers to it (relationships, view nodes and connections, folder items,
    transitively), with a new ApplicationComponent *add*, and renamed to
    *name*. Returns the file and the removed identifiers by tag.
    """
    root = etree.fromstring(SYNTHETIC)
    removed: dict[str, set[str]] = {tag: set() for tag in _REMOVABLE}
    gone = {remove} if remove else set()
    while gone:
        hit = next(
            (el for el in root.iter() if isinstance(el.tag, str) and etree.QName(el).localname in _REMOVABLE
             and (el.get("identifier") in gone or any(el.get(a) in gone for a in _REFS))),
            None,
        )
        if hit is None:
            break
        for sub in hit.iter():
            if isinstance(sub.tag, str) and sub.get("identifier"):
                gone.add(sub.get("identifier"))
                if etree.QName(sub).localname in removed:
                    removed[etree.QName(sub).localname].add(sub.get("identifier"))
        hit.getparent().remove(hit)
    if add:
        elements = root.find(f"{{{NS}}}elements")
        el = etree.SubElement(elements, f"{{{NS}}}element", {"identifier": add, f"{{{XSI}}}type": "ApplicationComponent"})
        etree.SubElement(el, f"{{{NS}}}name").text = f"New {add}"
    if name:
        root.find(f"{{{NS}}}name").text = name
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8"), removed


def replace(client, xml: bytes, **params):
    return client.post(
        "/api/v2/models/import",
        params={"replace": "true", **params},
        files={"file": ("model.xml", xml, "application/xml")},
    )


def counts(s) -> dict:
    return s.client.get(f"{s.base}/stats").json()


# ---------------------------------------------------------------- replacing

def test_replace_with_the_same_file(synthetic):
    before = counts(synthetic)
    resp = replace(synthetic.client, SYNTHETIC)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["model"]["id"] == synthetic.id, "the model keeps its id"
    assert body["model"]["revision"] == synthetic.model["revision"] + 1
    assert body["warnings"] == SYNTHETIC_WARNINGS
    assert {kind: ids(c) for kind, c in body["changes"].items() if kind in ("elements", "relationships", "views")} == {
        "elements": {"added": [], "removed": [], "kept": 30},
        "relationships": {"added": [], "removed": [], "kept": 31},
        "views": {"added": [], "removed": [], "kept": 4},
    }
    assert body["changes"]["createdViews"] == {"kept": 0, "adopted": [], "affected": []}  # 3.15.0
    after = counts(synthetic)
    assert {k: after[k] for k in after if k != "revision"} == {k: before[k] for k in before if k != "revision"}
    # Everything inside is imported anew. Its ids are assigned anew (SQLite
    # may hand out the same numbers again, MariaDB does not); XMI identifiers stay.
    now = {e["xmiIdentifier"]: e["id"] for e in synthetic.all("elements")}
    assert set(now) == set(synthetic.elements)


def test_replace_with_a_new_version(synthetic):
    xml, removed = new_version(remove="app-kafka", add="app-new", name="Synthetic Test Model, v2")
    assert removed["element"] == {"app-kafka"}
    assert {"r-flow-shop-kafka", "r-flow-kafka-erp", "r-spec-connect-kafka"} <= removed["relationship"]

    resp = replace(synthetic.client, xml)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["warnings"] == [], "the new version is consistent: nothing left dangling, and its Influence onto the Association went with Kafka"
    assert body["model"]["name"] == "Synthetic Test Model, v2"
    assert ids(body["changes"]["elements"]) == {"added": ["app-new"], "removed": ["app-kafka"], "kept": 29}
    assert ids(body["changes"]["relationships"]) == {
        "added": [], "removed": sorted(removed["relationship"]), "kept": 31 - len(removed["relationship"]),
    }
    assert ids(body["changes"]["views"]) == {"added": [], "removed": [], "kept": 4}

    model = synthetic.client.get(synthetic.base).json()
    assert model["name"] == "Synthetic Test Model, v2"
    elements = {e["xmiIdentifier"] for e in synthetic.all("elements")}
    assert "app-new" in elements and "app-kafka" not in elements
    hits = synthetic.client.get(f"{synthetic.base}/search", params={"q": "New app-new"}).json()
    assert hits["elements"]["total"] == 1


def test_replace_imports_a_new_model_when_there_is_none(client):
    resp = replace(client, SYNTHETIC)
    assert resp.status_code == 201, resp.text
    assert resp.json()["changes"] is None
    assert resp.json()["model"]["revision"] == 0


def test_import_without_replace_still_refuses_a_second_copy(synthetic):
    resp = synthetic.client.post(
        "/api/v2/models/import", files={"file": ("model.xml", SYNTHETIC, "application/xml")},
    )
    assert resp.status_code == 409


def test_replace_leaves_other_models_alone(synthetic, model):
    assert replace(synthetic.client, SYNTHETIC).status_code == 200
    assert synthetic.client.get(f"/api/v2/models/{model['id']}").json()["xmiIdentifier"] == "test-model-1"
    assert synthetic.client.get("/api/v2/models").json()["total"] == 2


def test_the_new_revision_ends_every_kept_answer(synthetic):
    first = synthetic.client.get(f"{synthetic.base}/stats")
    tag = first.headers["ETag"]
    assert synthetic.client.get(f"{synthetic.base}/stats", headers={"If-None-Match": tag}).status_code == 304
    assert replace(synthetic.client, SYNTHETIC).status_code == 200
    again = synthetic.client.get(f"{synthetic.base}/stats", headers={"If-None-Match": tag})
    assert again.status_code == 200
    assert again.headers["ETag"] != tag


# ---------------------------------------------------------------- all or nothing

def _unchanged(s, before_ids: dict, revision: int) -> None:
    """The model is at *revision*, and its elements are the ones it had, with the same ids."""
    assert s.client.get(s.base).json()["revision"] == revision
    assert {e["xmiIdentifier"]: e["id"] for e in s.all("elements")} == before_ids


def test_a_file_that_fails_leaves_the_old_version(synthetic):
    resp = replace(synthetic.client, b"<model>not an exchange file")
    assert resp.status_code == 422
    _unchanged(synthetic, synthetic.elements, 0)


def test_a_failure_after_the_delete_leaves_the_old_version(synthetic, monkeypatch):
    """The old content is deleted before the new one is inserted; a failure then must undo the delete."""
    import app.services.xmi_import as xmi_import

    def broken(*args, **kwargs):
        raise HTTPException(status_code=400, detail="broken on purpose")

    monkeypatch.setattr(xmi_import, "_insert_nodes", broken)
    resp = replace(synthetic.client, SYNTHETIC)
    assert resp.status_code == 400
    _unchanged(synthetic, synthetic.elements, 0)
    assert len(synthetic.all("relationships")) == 31


def test_expected_revision(synthetic):
    erp = synthetic.elements["app-erp"]
    resp = synthetic.client.put(f"{synthetic.base}/elements/{erp}", json={"name": "ERP, renamed"})
    assert resp.status_code == 200, resp.text
    assert synthetic.client.get(synthetic.base).json()["revision"] == 1

    stale = replace(synthetic.client, SYNTHETIC, expectedRevision=0)
    assert stale.status_code == 412
    assert "revision 1, not 0" in stale.json()["message"]
    _unchanged(synthetic, synthetic.elements, 1)

    resp = replace(synthetic.client, SYNTHETIC, expectedRevision=1, overwriteChanges="true")  # BL-57 (3.16.0)
    assert resp.status_code == 200, resp.text
    assert resp.json()["model"]["revision"] == 2
    names = {e["name"] for e in synthetic.all("elements")}
    assert "ERP, renamed" not in names, "changes made through the API are replaced too"


def test_expected_revision_without_a_model(client):
    resp = replace(client, SYNTHETIC, expectedRevision=0)
    assert resp.status_code == 412
    assert client.get("/api/v2/models").json()["total"] == 0


def test_a_reader_may_not_replace(synthetic):
    resp = synthetic.client.post(
        "/api/v2/models/import", params={"replace": "true"},
        files={"file": ("model.xml", SYNTHETIC, "application/xml")},
        headers={"X-API-Key": READER_KEY},
    )
    assert resp.status_code == 403
    _unchanged(synthetic, synthetic.elements, 0)


# ---------------------------------------------------------------- the real model

@pytest.mark.real_model
def test_replace_the_real_model_with_itself(real_model, real_model_xml):
    before = counts(real_model)
    resp = replace(real_model.client, real_model_xml.read_bytes())
    assert resp.status_code == 200, resp.text[:500]
    changes = resp.json()["changes"]
    assert all(c["added"] == [] and c["removed"] == [] for kind, c in changes.items() if kind in ("elements", "relationships", "views"))
    assert changes["elements"]["kept"] == before["elements"]["total"]
    after = counts(real_model)
    assert after["elements"] == before["elements"] and after["relationships"] == before["relationships"]
