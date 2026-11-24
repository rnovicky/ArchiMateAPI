"""
Release 2.4.0: a dry run of an import (BL-34): POST /api/v2/models/import
with dryRun=true runs the import, says what it would do, and rolls it back.
"""

from __future__ import annotations

import pytest

from .conftest import READER_KEY
from .test_v23 import SYNTHETIC, new_version

# A small model whose folder refers to a view node: the import leaves that
# item out with a warning (the same file as in the browser's smoke test).
WITH_WARNING = b"""<?xml version="1.0" encoding="UTF-8"?>
<model xmlns="http://www.opengroup.org/xsd/archimate/3.0/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" identifier="id-dry" version="1.0">
  <name xml:lang="en">Dry</name>
  <elements><element identifier="e-a" xsi:type="BusinessActor"><name xml:lang="en">Actor</name></element></elements>
  <organizations><item><label xml:lang="en">Odd</label><item identifierRef="n-a"/></item></organizations>
  <views><diagrams><view identifier="v-a" xsi:type="Diagram"><name xml:lang="en">A view</name>
    <node identifier="n-a" xsi:type="Element" elementRef="e-a" x="10" y="10" w="120" h="55"/></view></diagrams></views>
</model>"""


def ids(change: dict) -> dict:
    """What `changes` said before BL-36 added the items by name (3.10.0)."""
    return {k: change[k] for k in ("added", "removed", "kept")}


def post(client, xml: bytes, **params):
    return client.post(
        "/api/v2/models/import", params=params, files={"file": ("model.xml", xml, "application/xml")},
    )


def _state(s) -> tuple:
    """What a dry run must not change: the model, and its elements with their ids."""
    model = s.client.get(s.base).json()
    return model, {e["xmiIdentifier"]: e["id"] for e in s.all("elements")}, len(s.all("relationships"))


def test_a_dry_run_of_a_replace_says_what_would_change_and_changes_nothing(synthetic):
    before = _state(synthetic)
    xml, removed = new_version(remove="app-kafka", add="app-new", name="Synthetic Test Model, v2")
    resp = post(synthetic.client, xml, replace="true", dryRun="true")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["dryRun"] is True
    assert body["model"]["id"] == synthetic.id
    assert body["model"]["revision"] == 1, "the revision the model would get"
    assert body["model"]["name"] == "Synthetic Test Model, v2"
    assert ids(body["changes"]["elements"]) == {"added": ["app-new"], "removed": ["app-kafka"], "kept": 29}
    assert body["changes"]["relationships"]["removed"] == sorted(removed["relationship"])
    assert _state(synthetic) == before, "nothing stored"

    # The real replace, guarded by the revision the dry run was made on, does what the dry run said.
    real = post(synthetic.client, xml, replace="true", expectedRevision=body["model"]["revision"] - 1)
    assert real.status_code == 200, real.text
    assert real.json()["dryRun"] is False
    assert real.json()["changes"] == body["changes"]
    assert real.json()["model"] == body["model"]


def test_a_dry_run_of_a_new_model(client):
    resp = post(client, WITH_WARNING, dryRun="true")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["dryRun"] is True
    assert body["model"]["id"] is None, "a new model has no id yet"
    assert body["model"]["xmiIdentifier"] == "id-dry" and body["model"]["revision"] == 0
    assert body["changes"] is None
    assert len(body["warnings"]) == 1 and "n-a" in body["warnings"][0]
    assert client.get("/api/v2/models").json()["total"] == 0, "nothing stored"
    # with replace, and no such model: the same answer
    again = post(client, WITH_WARNING, replace="true", dryRun="true").json()
    assert again == body
    # the import itself gives the same warnings
    real = post(client, WITH_WARNING)
    assert real.status_code == 201 and real.json()["warnings"] == body["warnings"]


def test_a_dry_run_gets_the_errors_of_the_import(synthetic):
    before = _state(synthetic)
    assert post(synthetic.client, SYNTHETIC, dryRun="true").status_code == 409, "a second copy, without replace"
    assert post(synthetic.client, b"<model/>", replace="true", dryRun="true").status_code == 422
    stale = post(synthetic.client, SYNTHETIC, replace="true", dryRun="true", expectedRevision=5)
    assert stale.status_code == 412
    assert _state(synthetic) == before


def test_a_reader_may_not_try(synthetic):
    resp = synthetic.client.post(
        "/api/v2/models/import", params={"replace": "true", "dryRun": "true"},
        files={"file": ("model.xml", SYNTHETIC, "application/xml")}, headers={"X-API-Key": READER_KEY},
    )
    assert resp.status_code == 403


def test_a_dry_run_leaves_kept_answers_valid(synthetic):
    first = synthetic.client.get(f"{synthetic.base}/stats")
    assert post(synthetic.client, SYNTHETIC, replace="true", dryRun="true").status_code == 200
    again = synthetic.client.get(f"{synthetic.base}/stats", headers={"If-None-Match": first.headers["ETag"]})
    assert again.status_code == 304


@pytest.mark.real_model
def test_a_dry_run_on_the_real_model(real_model, real_model_xml):
    before = real_model.client.get(f"{real_model.base}/stats").json()
    resp = post(real_model.client, real_model_xml.read_bytes(), replace="true", dryRun="true")
    assert resp.status_code == 200, resp.text[:500]
    assert all(c["added"] == [] and c["removed"] == [] for kind, c in resp.json()["changes"].items() if kind in ("elements", "relationships", "views"))
    assert real_model.client.get(f"{real_model.base}/stats").json() == before
