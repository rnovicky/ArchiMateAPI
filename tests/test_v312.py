"""
Release 3.12.0, stage 2 of the multi-user epic ("safe concurrent writes"):

* MU-7 (T1 to T5): every item has a `version`, a hash of its JSON, given as
  its ETag. A PUT or DELETE with If-Match is refused (412) when the item
  changed since, with the item as it is now and its last change; the model
  itself is checked by its revision. Optional, unless REQUIRE_IF_MATCH.
* The changes endpoint takes `expectedVersion` per operation.
* T10: property definition names are unique per model, in the database.
"""

from __future__ import annotations

import subprocess
import sys

import pytest

from app.config import settings

from .conftest import CORS_ORIGIN, FIXTURES_DIR, _API_ROOT, writable
from .test_migrations import alembic, connect


def _changes(client, model_id, *operations, **extra):
    return client.post(f"/api/v2/models/{model_id}/changes", json={"operations": list(operations), **extra})


def _element(client, model_id, name="Order Handling"):
    resp = client.post(f"/api/v2/models/{model_id}/elements",
                       json={"xmiIdentifier": f"id-{name.replace(' ', '-')}", "type": "BusinessProcess", "name": name})
    assert resp.status_code == 201, resp.text
    return resp.json()


# ---------------------------------------------------------------- the version of an item

def test_every_item_answers_its_version_as_json_and_etag(client, model):
    e = _element(client, model["id"])
    got = client.get(f"/api/v2/models/{model['id']}/elements/{e['id']}")
    assert len(e["version"]) == 16 and got.json()["version"] == e["version"]
    assert got.headers["etag"] == f'"{e["version"]}"'
    listed = client.get(f"/api/v2/models/{model['id']}/elements").json()["items"]
    assert listed[0]["version"] == e["version"], "a list answers the same version as the item"
    # the model itself: its revision
    m = client.get(f"/api/v2/models/{model['id']}")
    assert m.headers["etag"] == f'"{m.json()["revision"]}"'


def test_a_stale_write_is_refused_with_the_item_now_and_who_changed_it(client, model):
    """The case of the decision paper: Jana saves documentation over the assistant's rename."""
    base = f"/api/v2/models/{model['id']}/elements"
    e = _element(client, model["id"])
    seen = e["version"]
    renamed = client.put(f"{base}/{e['id']}", json={"name": "Order handling process"},
                         headers={"If-Match": f'"{seen}"', "X-Client": "ArchiMate MCP 1.8.0"})
    assert renamed.status_code == 200 and renamed.json()["version"] != seen
    refused = client.put(f"{base}/{e['id']}", json={"name": "Order Handling", "documentation": "Jana's text"},
                         headers={"If-Match": f'"{seen}"'})
    assert refused.status_code == 412, refused.text
    body = refused.json()
    assert body["code"] == "PRECONDITION_FAILED" and "changed since it was read" in body["message"]
    assert body["current"]["name"] == "Order handling process" and body["current"]["version"] == renamed.json()["version"]
    last = body["lastChange"]
    assert last["op"] == "update" and last["kind"] == "element" and last["client"] == "ArchiMate MCP 1.8.0"
    assert last["before"] == {"name": "Order Handling"} and last["after"] == {"name": "Order handling process"}
    assert client.get(f"{base}/{e['id']}").json()["documentation"] is None, "nothing was changed"
    # with the version read now it goes through
    ok = client.put(f"{base}/{e['id']}", json={"documentation": "Jana's text"},
                    headers={"If-Match": refused.headers.get("etag") or f'"{body["current"]["version"]}"'})
    assert ok.status_code == 200 and ok.json()["documentation"] == "Jana's text"


def test_if_match_forms_and_the_same_values_again(client, model):
    base = f"/api/v2/models/{model['id']}/elements"
    e = _element(client, model["id"])
    for header in (e["version"], f'W/"{e["version"]}"', f'"other", "{e["version"]}"', "*"):
        resp = client.put(f"{base}/{e['id']}", json={"name": "Order Handling"}, headers={"If-Match": header})
        assert resp.status_code == 200, header
        assert resp.json()["version"] == e["version"], "setting the same values keeps the version"
    assert client.put(f"{base}/{e['id']}", json={"name": "x"}).status_code == 200, "without If-Match: as before"


def test_a_property_is_part_of_its_owner_s_version(client, model):
    base = f"/api/v2/models/{model['id']}/elements"
    e = _element(client, model["id"])
    assert _changes(client, model["id"], {"op": "setProperty", "owner": {"id": e["id"]}, "name": "Owner",
                                          "value": "Sales"}).status_code == 200
    refused = client.delete(f"{base}/{e['id']}", headers={"If-Match": e["version"]})
    assert refused.status_code == 412
    assert refused.json()["lastChange"]["kind"] == "property" and refused.json()["lastChange"]["name"] == "Owner"
    assert client.get(f"{base}/{e['id']}").status_code == 200
    now = refused.json()["current"]["version"]
    assert client.delete(f"{base}/{e['id']}", headers={"If-Match": now}).status_code == 204


def test_every_kind_of_item_is_checked(client, synthetic):
    """T4: elements, relationships, views, nodes, connections, folders, property values and definitions, metadata."""
    base = synthetic.base
    view = next(v for v in synthetic.views.values() if client.get(f"{base}/views/{v}/connections").json()["total"])
    node = client.get(f"{base}/views/{view}/nodes").json()[0]["id"]
    connection = client.get(f"{base}/views/{view}/connections").json()["items"][0]["id"]
    element = next(iter(synthetic.elements.values()))
    folder = client.post(f"{base}/organizations", json={"label": "Drafts"}).json()["id"]
    definition = client.post(f"{base}/property-definitions",
                             json={"xmiIdentifier": "pd-x", "name": "Reviewed", "dataType": "string"}).json()["id"]
    value = client.post(f"{base}/elements/{element}/properties",
                        json={"propertyDefinitionId": definition, "value": "no"}).json()["id"]
    metadata = client.post(f"{base}/metadata", json={"content": "<x/>"}).json()["id"]
    items = [
        (f"elements/{element}", {"name": "Renamed"}),
        (f"relationships/{next(iter(synthetic.relationships.values()))}", {"name": "Renamed"}),
        (f"views/{view}", {"name": "Renamed"}),
        (f"views/{view}/nodes/{node}", {"x": 1}),
        (f"views/{view}/connections/{connection}", {"label": "Renamed"}),
        (f"organizations/{folder}", {"label": "Renamed"}),
        (f"elements/{element}/properties/{value}", {"value": "yes"}),
        (f"property-definitions/{definition}", {"name": "Checked"}),
        (f"metadata/{metadata}", {"content": "<y/>"}),
    ]
    with writable(view):  # a source view is not changed at all (3.15.0)
        for path, change in items:
            url = f"{base}/{path}"
            before = client.get(url)
            version = before.json()["version"]
            assert before.headers["etag"] == f'"{version}"', path
            stale = client.put(url, json=change, headers={"If-Match": '"0000000000000000"'})
            assert stale.status_code == 412 and stale.json()["current"]["version"] == version, path
            changed = client.put(url, json=change, headers={"If-Match": version})
            assert changed.status_code == 200, (path, changed.text)
            assert client.delete(url, headers={"If-Match": version}).status_code == 412, path
        for path, _ in reversed(items):
            url = f"{base}/{path}"
            if client.get(url).status_code == 200:  # some went with an earlier one
                assert client.delete(url, headers={"If-Match": client.get(url).json()["version"]}).status_code == 204, path


def test_the_model_is_checked_by_its_revision(client, model):
    url = f"/api/v2/models/{model['id']}"
    revision = client.get(url).json()["revision"]
    _element(client, model["id"])
    stale = client.put(url, json={"name": "New name"}, headers={"If-Match": f'"{revision}"'})
    assert stale.status_code == 412 and stale.json()["current"]["revision"] == revision + 1
    assert stale.json()["lastChange"]["kind"] == "element"
    assert client.delete(url, headers={"If-Match": f'"{revision}"'}).status_code == 412
    assert client.delete(url, headers={"If-Match": f'"{revision + 1}"'}).status_code == 204


def test_require_if_match(client, model, monkeypatch):
    monkeypatch.setattr(settings, "require_if_match", False)
    assert client.get("/api/v2/auth/me").json()["requireIfMatch"] is False  # 3.21.0
    monkeypatch.setattr(settings, "require_if_match", True)
    assert client.get("/api/v2/auth/me").json()["requireIfMatch"] is True
    base = f"/api/v2/models/{model['id']}/elements"
    e = _element(client, model["id"])  # creating needs nothing
    refused = client.put(f"{base}/{e['id']}", json={"name": "x"})
    assert refused.status_code == 428 and refused.json()["code"] == "PRECONDITION_REQUIRED"
    assert client.put(f"{base}/{e['id']}", json={"name": "x"}, headers={"If-Match": e["version"]}).status_code == 200
    op = {"op": "updateElement", "element": {"id": e["id"]}, "name": "y"}
    assert _changes(client, model["id"], op).status_code == 428
    revision = client.get(f"/api/v2/models/{model['id']}").json()["revision"]
    assert _changes(client, model["id"], op, expectedRevision=revision).status_code == 200
    made = _changes(client, model["id"], {"op": "createElement", "ref": "a", "type": "BusinessActor", "name": "A"},
                    {"op": "setProperty", "owner": {"ref": "a"}, "name": "Owner", "value": "x"})
    assert made.status_code == 200, "items made in the request need no version"


# ---------------------------------------------------------------- the changes endpoint

def test_expected_version_in_the_changes_endpoint(client, model):
    e = _element(client, model["id"])
    seen = e["version"]
    client.put(f"/api/v2/models/{model['id']}/elements/{e['id']}", json={"name": "Renamed elsewhere"})
    refused = _changes(client, model["id"],
                       {"op": "createElement", "type": "BusinessActor", "name": "Clerk"},
                       {"op": "updateElement", "element": {"id": e["id"]}, "documentation": "x", "expectedVersion": seen})
    assert refused.status_code == 412
    body = refused.json()
    assert body["message"].startswith("Operation 2 (updateElement): the element") and body["current"]["name"] == "Renamed elsewhere"
    assert body["lastChange"]["after"] == {"name": "Renamed elsewhere"}
    assert client.get(f"/api/v2/models/{model['id']}/elements").json()["total"] == 1, "nothing was changed"
    now = body["current"]["version"]
    # every version is compared before the first operation: an earlier one on the same item does not count
    ok = _changes(client, model["id"],
                  {"op": "setProperty", "owner": {"id": e["id"]}, "name": "Owner", "value": "Sales", "expectedVersion": now},
                  {"op": "updateElement", "element": {"id": e["id"]}, "documentation": "x", "expectedVersion": now})
    assert ok.status_code == 200, ok.text
    on_new = _changes(client, model["id"], {"op": "createElement", "ref": "n", "type": "BusinessActor"},
                      {"op": "updateElement", "element": {"ref": "n"}, "name": "N", "expectedVersion": "x"})
    assert on_new.status_code == 422 and "existing item" in on_new.json()["message"]


def test_expected_version_of_a_folder(client, model):
    made = _changes(client, model["id"], {"op": "createFolder", "label": "Drafts"}).json()["results"][0]
    folder = client.get(f"/api/v2/models/{model['id']}/organizations/{made['id']}").json()
    assert _changes(client, model["id"], {"op": "updateFolder", "folder": {"id": folder["id"]}, "label": "Old",
                                          "expectedVersion": "0000"}).status_code == 412
    assert _changes(client, model["id"], {"op": "deleteFolder", "folder": {"id": folder["id"]},
                                          "expectedVersion": folder["version"]}).status_code == 200


# ---------------------------------------------------------------- T10: unique property definition names

def test_property_definition_names_are_unique(client, model):
    url = f"/api/v2/models/{model['id']}/property-definitions"
    assert client.post(url, json={"xmiIdentifier": "a", "name": "Owner", "dataType": "string"}).status_code == 201
    twin = client.post(url, json={"xmiIdentifier": "b", "name": "Owner", "dataType": "string"})
    assert twin.status_code == 409 and "name" in twin.json()["message"]
    other = client.post(url, json={"xmiIdentifier": "c", "name": "Cost", "dataType": "number"}).json()
    assert client.put(f"{url}/{other['id']}", json={"name": "Owner"}).status_code == 409


def test_a_file_with_two_property_definitions_of_one_name_is_refused(client):
    xml = (FIXTURES_DIR / "Basic_Model_Properties.xml").read_text(encoding="utf-8")
    start = xml.index("<propertyDefinition ")
    end = xml.index("</propertyDefinition>", start) + len("</propertyDefinition>")
    first = xml[start:end]
    twin = first.replace('identifier="', 'identifier="twin-', 1)
    resp = client.post("/api/v2/models/import",
                       files={"file": ("twins.xml", xml.replace(first, first + twin).encode("utf-8"), "application/xml")})
    assert resp.status_code == 422 and "two property definitions named" in resp.json()["message"]


def test_0009_refuses_twins_and_then_makes_names_unique(tmp_path):
    db = tmp_path / "migration.db"
    alembic(db, "upgrade", "0008")
    with connect(db) as connection:
        connection.executescript(
            """
            INSERT INTO models(id, xmi_identifier, name, etag_salt) VALUES (1, 'm', 'One', 'aa');
            INSERT INTO property_definitions(id, model_id, xmi_identifier, name, data_type) VALUES (1, 1, 'a', 'Owner', 'string');
            INSERT INTO property_definitions(id, model_id, xmi_identifier, name, data_type) VALUES (2, 1, 'b', 'Owner', 'string');
            INSERT INTO elements(id, model_id, xmi_identifier, type, name) VALUES (1, 1, 'e', 'BusinessActor', 'A');
            INSERT INTO properties(property_definition_id, element_id, value) VALUES (1, 1, 'Sales');
            """
        )
        connection.commit()
    import os
    failed = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=_API_ROOT, capture_output=True,
                            text=True, env=dict(os.environ, DB_URL=f"sqlite:///{db.as_posix()}"))
    assert failed.returncode != 0 and "model 1: 'Owner' (2 definitions)" in failed.stderr
    with connect(db) as connection:
        connection.execute("DELETE FROM property_definitions WHERE id = 2")
        connection.commit()
    alembic(db, "upgrade", "head")
    with connect(db) as connection:
        assert connection.execute("SELECT value FROM properties").fetchall() == [("Sales",)], "the rebuild kept the values"
        import sqlite3
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO property_definitions(model_id, xmi_identifier, name, data_type) "
                               "VALUES (1, 'c', 'Owner', 'string')")
    alembic(db, "downgrade", "0008")


def test_a_browser_on_another_origin_may_send_if_match(unauthenticated_client):
    resp = unauthenticated_client.options("/api/v2/models/1/elements/1", headers={
        "Origin": CORS_ORIGIN, "Access-Control-Request-Method": "PUT", "Access-Control-Request-Headers": "if-match"})
    assert resp.status_code == 200 and "if-match" in resp.headers["access-control-allow-headers"].lower()


# ---------------------------------------------------------------- SQLite: one transaction per request (3.12.0)

sqlite_only = pytest.mark.skipif(not settings.db_url.startswith("sqlite"), reason="SQLite's transactions")


@sqlite_only
def test_a_reading_request_sees_one_state_of_the_database(model):
    import threading

    from app import context
    from app.database import SessionLocal
    from app.models.element import Element

    def count(db):
        return db.query(Element).filter(Element.model_id == model["id"]).count()

    context.begin("r1", None, method="GET")
    reader = SessionLocal()
    try:
        assert count(reader) == 0

        def write():
            context.begin("w1", None, method="POST")
            with SessionLocal() as db:
                db.add(Element(model_id=model["id"], xmi_identifier="e-new", type="BusinessActor", name="New"))
                db.commit()

        t = threading.Thread(target=write)
        t.start()
        t.join(10)
        assert count(reader) == 0, "the reader keeps the state it began with"
    finally:
        reader.close()
        context.begin(None, None, method="POST")
    with SessionLocal() as db:
        assert count(db) == 1


@sqlite_only
def test_writing_requests_follow_one_another(model):
    """What a writer checked (If-Match) holds until it commits: the next writer waits for it."""
    import threading
    import time

    from app import context
    from app.database import SessionLocal
    from app.models.archimate_model import ArchimateModel

    order = []
    context.begin("w1", None, method="PUT")
    first = SessionLocal()
    first.get(ArchimateModel, model["id"])  # the write lock is taken here, with the first read

    def second():
        context.begin("w2", None, method="PUT")
        with SessionLocal() as db:
            db.get(ArchimateModel, model["id"])
            order.append("second read")

    t = threading.Thread(target=second)
    t.start()
    time.sleep(0.5)
    order.append("first commits")
    first.commit()
    first.close()
    t.join(15)
    context.begin(None, None, method="POST")
    assert order == ["first commits", "second read"]
