"""
Release 2.5.0: turning XMI identifiers into ids (BL-35):
POST /api/v2/models/{modelId}/resolve.
"""

from __future__ import annotations

import pytest

from .conftest import READER_KEY
from .test_v23 import SYNTHETIC


def resolve(s, identifiers, **kwargs):
    return s.client.post(f"{s.base}/resolve", json={"xmiIdentifiers": identifiers}, **kwargs)


def test_every_kind(synthetic):
    # the synthetic model's folders have no XMI identifier (as in Archi's exports); one made through the API has
    made = synthetic.client.post(f"{synthetic.base}/organizations", json={"label": "Made", "xmiIdentifier": "fld-made"})
    assert made.status_code == 201, made.text
    folder = made.json()
    resp = resolve(synthetic, ["app-erp", "r-flow-kafka-erp", "v-order", folder["xmiIdentifier"], "id-gone"])
    assert resp.status_code == 200, resp.text
    assert resp.json() == {
        "items": {
            "app-erp": {"kind": "element", "id": synthetic.elements["app-erp"]},
            "r-flow-kafka-erp": {"kind": "relationship", "id": synthetic.relationships["r-flow-kafka-erp"]},
            "v-order": {"kind": "view", "id": synthetic.views["v-order"]},
            folder["xmiIdentifier"]: {"kind": "folder", "id": folder["id"]},
        },
        "notFound": ["id-gone"],
    }


def test_every_element_relationship_and_view(synthetic):
    wanted = {**synthetic.elements, **synthetic.relationships, **synthetic.views}
    body = resolve(synthetic, list(wanted)).json()
    assert body["notFound"] == []
    assert {x: v["id"] for x, v in body["items"].items()} == wanted


def test_duplicates_and_order(synthetic):
    body = resolve(synthetic, ["nope-2", "app-erp", "nope-1", "app-erp"]).json()
    assert list(body["items"]) == ["app-erp"]
    assert body["notFound"] == ["nope-2", "nope-1"], "in the order given, each once"


def test_only_this_model(synthetic, model):
    other = synthetic.client.post(f"/api/v2/models/{model['id']}/resolve", json={"xmiIdentifiers": ["app-erp"]}).json()
    assert other == {"items": {}, "notFound": ["app-erp"]}


def test_after_a_replace_the_identifiers_give_the_new_ids(synthetic):
    assert synthetic.client.post(
        "/api/v2/models/import", params={"replace": "true"}, files={"file": ("m.xml", SYNTHETIC, "application/xml")},
    ).status_code == 200
    now = {e["xmiIdentifier"]: e["id"] for e in synthetic.all("elements")}
    body = resolve(synthetic, ["app-erp", "app-kafka"]).json()
    assert {x: v["id"] for x, v in body["items"].items()} == {"app-erp": now["app-erp"], "app-kafka": now["app-kafka"]}


def test_limits_and_errors(synthetic):
    assert resolve(synthetic, []).status_code == 422
    assert resolve(synthetic, [f"x{i}" for i in range(1001)]).status_code == 422
    assert resolve(synthetic, [f"x{i}" for i in range(1000)]).status_code == 200
    assert synthetic.client.post("/api/v2/models/999999/resolve", json={"xmiIdentifiers": ["a"]}).status_code == 404


def test_a_reader_may_resolve_and_answers_are_kept(synthetic):
    first = resolve(synthetic, ["app-erp"], headers={"X-API-Key": READER_KEY})
    assert first.status_code == 200
    again = resolve(synthetic, ["app-erp"], headers={"X-API-Key": READER_KEY, "If-None-Match": first.headers["ETag"]})
    assert again.status_code == 304


@pytest.mark.real_model
def test_the_real_model(real_model):
    wanted = {**real_model.elements, **real_model.relationships, **real_model.views}
    identifiers = list(wanted)[:1000]
    body = resolve(real_model, identifiers).json()
    assert body["notFound"] == []
    assert all(body["items"][x]["id"] == wanted[x] for x in identifiers)
