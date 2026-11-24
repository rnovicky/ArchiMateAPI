"""
Release 3.9.0:

* BL-13, POST /api/v2/models/{id}/changes: changes to a model's content in one
  request and one transaction; later operations name items made by earlier
  ones by their `ref`; the first failure rolls everything back.
* SQLite in WAL mode with a busy timeout, for several writers at once.
"""

from __future__ import annotations

import pytest
from sqlalchemy import text

from app.config import settings
from app.database import engine

from .conftest import READER_KEY


def _changes(client, model_id, *operations, **extra):
    return client.post(f"/api/v2/models/{model_id}/changes", json={"operations": list(operations), **extra})


def _folder(client, model_id, label, parent=None):
    return client.post(f"/api/v2/models/{model_id}/organizations",
                       json={"label": label, **({"parentId": parent} if parent else {})}).json()["id"]


def _revision(client, model_id):
    return client.get(f"/api/v2/models/{model_id}").json()["revision"]


def test_create_with_refs_folders_and_properties(client, model):
    mid = model["id"]
    business, relations = _folder(client, mid, "Business"), _folder(client, mid, "Relations")
    before = _revision(client, mid)
    resp = _changes(client, mid,
                    {"op": "createElement", "ref": "clerk", "type": "BusinessActor", "name": "Clerk", "folderId": business,
                     "properties": {"owner": "Sales"}},
                    {"op": "createElement", "ref": "cashier", "type": "BusinessRole", "name": "Cashier", "folderId": business},
                    {"op": "createRelationship", "ref": "plays", "type": "Assignment", "source": {"elementRef": "clerk"},
                     "target": {"elementRef": "cashier"}, "name": "plays", "folderId": relations},
                    {"op": "createRelationship", "type": "Association", "source": {"elementRef": "clerk"},
                     "target": {"relationshipRef": "plays"}})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["revision"] == before + 1, "one new revision for the whole request"
    assert [r["op"] for r in body["results"]] == ["createElement", "createElement", "createRelationship", "createRelationship"]
    clerk, cashier, plays, assoc = (r["id"] for r in body["results"])
    assert body["results"][0]["xmiIdentifier"].startswith("id-")
    rel = client.get(f"/api/v2/models/{mid}/relationships/{plays}").json()
    assert (rel["sourceElementId"], rel["targetElementId"], rel["name"]) == (clerk, cashier, "plays")
    on = client.get(f"/api/v2/models/{mid}/relationships/{assoc}").json()
    assert on["targetRelationshipId"] == plays
    element = client.get(f"/api/v2/models/{mid}/elements/{clerk}").json()
    assert [(p["propertyDefinitionName"], p["value"]) for p in element["properties"]] == [("owner", "Sales")]
    assert [f["label"] for f in client.get(f"/api/v2/models/{mid}/elements/{clerk}/folder").json()] == ["Business"]
    assert [f["label"] for f in client.get(f"/api/v2/models/{mid}/relationships/{plays}/folder").json()] == ["Relations"]
    assert body["warnings"] == []


def test_the_first_failure_rolls_everything_back(client, model):
    mid = model["id"]
    before = _revision(client, mid)
    resp = _changes(client, mid,
                    {"op": "createElement", "ref": "a", "type": "BusinessActor", "name": "A"},
                    {"op": "updateElement", "element": {"ref": "a"}, "name": "A2"},
                    {"op": "createRelationship", "type": "Serving", "source": {"elementRef": "a"}, "target": {"elementRef": "nobody"}})
    assert resp.status_code == 422
    assert resp.json()["message"].startswith("Operation 3 (createRelationship): No earlier operation made an item with ref 'nobody'")
    assert client.get(f"/api/v2/models/{mid}/elements").json()["total"] == 0, "nothing was stored"
    assert _revision(client, mid) == before


def test_relationship_rules_apply(client, model, monkeypatch):
    mid = model["id"]
    goal = {"op": "createElement", "ref": "g", "type": "Goal", "name": "Faster"}
    actor = {"op": "createElement", "ref": "a", "type": "BusinessActor", "name": "Clerk"}
    wrong = {"op": "createRelationship", "type": "Composition", "source": {"elementRef": "g"}, "target": {"elementRef": "a"}}
    resp = _changes(client, mid, goal, actor, wrong)  # strict-writes, the default
    assert resp.status_code == 422
    body = resp.json()
    assert body["code"] == "RELATIONSHIP_NOT_ALLOWED" and body["message"].startswith("Operation 3 (createRelationship):")
    assert "Composition from Goal to BusinessActor is not allowed by ArchiMate" in body["details"][0]
    monkeypatch.setattr(settings, "relationship_rules", "lenient")
    resp = _changes(client, mid, goal, actor, wrong)
    assert resp.status_code == 200
    assert "Composition from Goal to BusinessActor" in resp.json()["warnings"][0]


def test_updates_and_a_type_change_that_breaks_a_relationship(client, model):
    mid = model["id"]
    made = _changes(client, mid,
                    {"op": "createElement", "ref": "a", "type": "BusinessActor", "name": "Clerk"},
                    {"op": "createElement", "ref": "r", "type": "BusinessRole", "name": "Cashier"},
                    {"op": "createRelationship", "ref": "x", "type": "Assignment", "source": {"elementRef": "a"},
                     "target": {"elementRef": "r"}}).json()["results"]
    a, r, x = (m["id"] for m in made)
    resp = _changes(client, mid,
                    {"op": "updateRelationship", "relationship": {"id": x}, "name": "plays", "documentation": "Daily."},
                    {"op": "updateElement", "element": {"id": a}, "name": "Shop clerk"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["results"][0]["before"] == {"name": None, "documentation": None}
    assert client.get(f"/api/v2/models/{mid}/relationships/{x}").json()["name"] == "plays"
    resp = _changes(client, mid, {"op": "updateElement", "element": {"id": r}, "type": "Goal"})
    assert resp.status_code == 422 and resp.json()["code"] == "RELATIONSHIP_NOT_ALLOWED"
    assert client.get(f"/api/v2/models/{mid}/elements/{r}").json()["type"] == "BusinessRole"


def test_delete_element_needs_cascade_and_properties_and_filing(client, model):
    mid = model["id"]
    app_folder, sub = _folder(client, mid, "Application"), None
    sub = _folder(client, mid, "Old", app_folder)
    made = _changes(client, mid,
                    {"op": "createElement", "ref": "c", "type": "ApplicationComponent", "name": "CRM", "folderId": app_folder},
                    {"op": "createElement", "ref": "s", "type": "ApplicationService", "name": "Customers"},
                    {"op": "createRelationship", "type": "Realization", "source": {"elementRef": "c"}, "target": {"elementRef": "s"}},
                    {"op": "setProperty", "owner": {"ref": "c"}, "name": "lifecycle", "value": "current"},
                    {"op": "setProperty", "owner": {"ref": "c"}, "name": "lifecycle", "value": "retiring"},
                    {"op": "fileItem", "item": {"ref": "c"}, "folderId": sub}).json()["results"]
    c, s, rel = made[0]["id"], made[1]["id"], made[2]["id"]
    assert made[4]["previous"] == "current"
    assert [f["label"] for f in client.get(f"/api/v2/models/{mid}/elements/{c}/folders").json()[0]] == ["Application", "Old"]
    assert len(client.get(f"/api/v2/models/{mid}/elements/{c}/folders").json()) == 1, "moved, not filed twice"
    resp = _changes(client, mid, {"op": "removeProperty", "owner": {"id": c}, "name": "lifecycle"},
                    {"op": "deleteElement", "element": {"id": c}})
    assert resp.status_code == 409
    assert "Operation 2 (deleteElement): Element" in resp.json()["message"] and "cascade=true" in resp.json()["message"]
    assert client.get(f"/api/v2/models/{mid}/elements/{c}").json()["properties"], "the property is still there"
    resp = _changes(client, mid, {"op": "deleteElement", "element": {"id": c}, "cascade": True})
    assert resp.json()["results"][0]["relationships"] == [rel]
    assert client.get(f"/api/v2/models/{mid}/relationships/{rel}").status_code == 404
    assert _changes(client, mid, {"op": "deleteElement", "element": {"id": s}}).status_code == 200


def test_preconditions_and_validation(client, model):
    mid = model["id"]
    rev = _revision(client, mid)
    op = {"op": "createElement", "type": "BusinessActor", "name": "A", "xmiIdentifier": "same"}
    resp = _changes(client, mid, op, expectedRevision=rev + 5)
    assert resp.status_code == 412 and "it changed since it was read" in resp.json()["message"]
    assert _changes(client, mid, op, expectedRevision=rev).status_code == 200
    resp = _changes(client, mid, {**op, "name": "B"})
    assert resp.status_code == 409 and resp.json()["message"].startswith("Operation 1 (createElement):")
    assert _changes(client, mid, {"op": "explode"}).status_code == 422
    assert _changes(client, mid, {"op": "updateElement", "element": {"id": 1, "ref": "x"}}).status_code == 422
    twice = {"op": "createElement", "ref": "r", "type": "BusinessActor", "name": "X"}
    resp = _changes(client, mid, twice, twice)
    assert resp.status_code == 422 and "given twice" in resp.json()["message"]
    assert client.post(f"/api/v2/models/{mid}/changes", json={"operations": []}).status_code == 422
    assert client.post(f"/api/v2/models/{mid}/changes", headers={"X-API-Key": READER_KEY},
                       json={"operations": [op]}).status_code == 403
    assert client.post("/api/v2/models/999999/changes", json={"operations": [op]}).status_code == 404


def test_sqlite_runs_in_wal_mode_with_a_busy_timeout():
    if not settings.db_url.startswith("sqlite"):
        pytest.skip("SQLite only")
    with engine.connect() as connection:
        assert connection.execute(text("PRAGMA journal_mode")).scalar() == "wal"
        assert connection.execute(text("PRAGMA busy_timeout")).scalar() == 10000
