"""
Release 3.11.0, stage 1 of the multi-user epic ("who and when"):

* MU-1: users with a role and keys with a label, an expiry date and a
  revocation time, in the database; /admin and python -m app.keys.
* MU-16: the record of changes, one entry per item, in the transaction of the
  change; GET /models/{id}/history.
* MU-24: a request id on every answer, in error bodies, and a log line per
  request that names the user.
"""

from __future__ import annotations

import datetime
import logging

from sqlalchemy import insert

from app.config import settings
from app.database import SessionLocal
from app.keys import main as keys_main
from app.models.change_entry import ChangeEntry
from app.services import change_log

from .conftest import READER_KEY
from .test_v23 import SYNTHETIC, replace


def _user(client, name="jnovak", role="editor", label="Browser", **key):
    user = client.post("/api/v2/admin/users", json={"name": name, "role": role, "displayName": "Jana Novák"})
    assert user.status_code == 201, user.text
    made = client.post(f"/api/v2/admin/users/{user.json()['id']}/keys", json={"label": label, **key})
    assert made.status_code == 201, made.text
    return user.json(), made.json()


def _history(client, model_id, **params):
    resp = client.get(f"/api/v2/models/{model_id}/history", params=params)
    assert resp.status_code == 200, resp.text
    return resp.json()["items"]


def test_a_user_s_key_works_until_it_is_revoked(client, unauthenticated_client):
    user, key = _user(client)
    assert key["key"].startswith("amk_") and key["state"] == "active"
    listed = client.get("/api/v2/admin/users").json()["items"]
    assert [u["name"] for u in listed] == ["jnovak"] and "key" not in listed[0]["keys"][0], "the key is shown once"
    me = unauthenticated_client.get("/api/v2/auth/me", headers={"X-API-Key": key["key"]}).json()
    assert me == {"name": "jnovak", "role": "editor", "permissions": ["read", "write"], "source": "database",
                  "keyLabel": "Browser", "displayName": "Jana Novák", "expiresAt": None, "expiresSoon": False,
                  "requireIfMatch": settings.require_if_match}
    assert client.get(f"/api/v2/admin/users/{user['id']}").json()["keys"][0]["lastUsedAt"] is not None
    revoked = client.delete(f"/api/v2/admin/keys/{key['id']}")
    assert revoked.json()["state"] == "revoked"
    refused = unauthenticated_client.get("/api/v2/auth/me", headers={"X-API-Key": key["key"]})
    assert refused.status_code == 401 and refused.json()["message"] == "This API key has been revoked."


def test_expiry_disabled_users_and_roles(client, unauthenticated_client):
    soon = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=3)).isoformat()
    user, key = _user(client, role="reader", expiresAt=soon)
    headers = {"X-API-Key": key["key"]}
    me = unauthenticated_client.get("/api/v2/auth/me", headers=headers).json()
    assert me["expiresSoon"] is True and me["expiresAt"].endswith("Z")
    assert unauthenticated_client.post("/api/v2/models", json={"xmiIdentifier": "x", "name": "x"}, headers=headers).status_code == 403
    client.put(f"/api/v2/admin/users/{user['id']}", json={"disabled": True})
    refused = unauthenticated_client.get("/api/v2/auth/me", headers=headers)
    assert refused.status_code == 401 and "disabled" in refused.json()["message"]
    client.put(f"/api/v2/admin/users/{user['id']}", json={"disabled": False, "role": "admin"})
    assert unauthenticated_client.get("/api/v2/auth/me", headers=headers).json()["role"] == "admin"
    with SessionLocal() as db:  # the key's expiry passes
        from app.models.user import ApiKey
        db.get(ApiKey, key["id"]).expires_at = datetime.datetime(2020, 1, 1)
        db.commit()
    expired = unauthenticated_client.get("/api/v2/auth/me", headers=headers)
    assert expired.status_code == 401 and "expired on 2020-01-01" in expired.json()["message"]


def test_users_are_checked(client):
    assert client.post("/api/v2/admin/users", json={"name": "test-reader", "role": "reader"}).status_code == 409
    assert client.post("/api/v2/admin/users", json={"name": "a b", "role": "reader"}).status_code == 422
    assert client.post("/api/v2/admin/users", json={"name": "ok", "role": "boss"}).status_code == 422
    _user(client, name="ok")
    assert client.post("/api/v2/admin/users", json={"name": "ok", "role": "reader"}).status_code == 409
    past = client.post("/api/v2/admin/users/1/keys", json={"label": "x", "expiresAt": "2020-01-01T00:00:00Z"})
    assert past.status_code in (404, 422)


def test_the_record_names_who_changed_what(client, unauthenticated_client, model):
    _, key = _user(client)
    headers = {"X-API-Key": key["key"], "X-Client": "ArchiMate MCP 1.7.0", "X-Request-Id": "req-42"}
    base = f"/api/v2/models/{model['id']}"
    made = unauthenticated_client.post(f"{base}/elements", headers=headers,
                                       json={"xmiIdentifier": "id-e1", "type": "BusinessActor", "name": "Clerk"})
    assert made.status_code == 201 and made.headers["X-Request-Id"] == "req-42"
    element = made.json()["id"]
    unauthenticated_client.put(f"{base}/elements/{element}", headers=headers, json={"name": "Senior clerk"})
    entries = _history(client, model["id"], kind="element", itemId=element)
    assert [e["op"] for e in entries] == ["update", "create"], "newest first"
    update, create = entries
    assert (update["user"], update["keyLabel"], update["client"], update["requestId"]) == (
        "jnovak", "Browser", "ArchiMate MCP 1.7.0", "req-42")
    assert update["before"] == {"name": "Clerk"} and update["after"] == {"name": "Senior clerk"}, "only what changed"
    assert create["after"]["xmiIdentifier"] == "id-e1" and create["after"]["type"] == "BusinessActor"
    assert create["revision"] == update["revision"] - 1 and update["name"] == "Senior clerk"
    unauthenticated_client.delete(f"{base}/elements/{element}", headers=headers)
    deleted = _history(client, model["id"], op="delete", kind="element")
    assert deleted[0]["before"]["name"] == "Senior clerk" and deleted[0]["user"] == "jnovak"
    reader = unauthenticated_client.get(f"{base}/history", headers={"X-API-Key": READER_KEY})
    assert reader.status_code == 403, "the record is for editors"


def test_changes_in_one_transaction_are_recorded_together_or_not_at_all(client, model):
    base = f"/api/v2/models/{model['id']}"
    ok = client.post(f"{base}/changes", json={"operations": [
        {"op": "createFolder", "ref": "f", "label": "Business"},
        {"op": "createElement", "ref": "a", "type": "BusinessActor", "name": "A", "folderRef": "f"},
        {"op": "setProperty", "owner": {"ref": "a"}, "name": "owner", "value": "Sales"},
    ]})
    assert ok.status_code == 200, ok.text
    assert [(e["op"], e["kind"]) for e in _history(client, model["id"], kind="model")] == [("create", "model")],         "creating the model is recorded too"
    entries = [e for e in _history(client, model["id"]) if e["kind"] != "model"]
    kinds = sorted(e["kind"] for e in entries)
    assert kinds == ["element", "filing", "folder", "property", "propertyDefinition"]
    assert {e["revision"] for e in entries} == {ok.json()["revision"]}, "one revision for the whole request"
    assert {e["user"] for e in entries} == {"default"}
    prop = next(e for e in entries if e["kind"] == "property")
    assert prop["name"] == "owner" and prop["after"]["value"] == "Sales"
    failed = client.post(f"{base}/changes", json={"operations": [
        {"op": "createElement", "type": "BusinessActor", "name": "B"},
        {"op": "updateElement", "element": {"id": 999999}, "name": "x"},
    ]})
    assert failed.status_code == 404
    assert len(_history(client, model["id"])) == len(entries) + 1, "a rolled back change leaves no entry"


def test_imports_replaces_and_deletes_are_one_entry_each(client):
    made = replace(client, SYNTHETIC)
    model = made.json()["model"]
    entries = _history(client, model["id"])
    assert [e["op"] for e in entries] == ["import"]
    assert entries[0]["after"]["elements"] == 30 and entries[0]["kind"] == "model"
    again = replace(client, SYNTHETIC)
    assert again.status_code == 200
    latest = _history(client, model["id"])[0]
    assert latest["op"] == "replace" and latest["revision"] == model["revision"] + 1
    assert latest["after"]["changes"]["elements"] == {"added": 0, "removed": 0, "changed": 0}
    dry = replace(client, SYNTHETIC, dryRun="true")
    assert dry.status_code == 200 and len(_history(client, model["id"])) == 2, "a dry run records nothing"
    assert client.delete(f"/api/v2/models/{model['id']}").status_code == 204
    after = _history(client, model["id"])
    assert [e["op"] for e in after] == ["deleteModel", "replace", "import"], "one entry, not one per concept"
    assert after[0]["modelName"] == model["name"]


def test_request_ids_and_the_log_line(client, caplog):
    caplog.set_level(logging.INFO, logger="app.requests")
    resp = client.get("/api/v2/models/999999", headers={"X-Client": "a test"})
    assert resp.status_code == 404
    assert resp.json()["requestId"] == resp.headers["X-Request-Id"]
    line = next(r.getMessage() for r in caplog.records if r.name == "app.requests" and "999999" in r.getMessage())
    assert "user=default" in line and "client=a test" in line and f"rid={resp.headers['X-Request-Id']}" in line
    odd = client.get("/api/v2/models", headers={"X-Request-Id": "bad id with spaces"})
    assert odd.headers["X-Request-Id"] != "bad id with spaces", "an unsafe id is replaced"


def test_the_command_line(client, unauthenticated_client, capsys, tmp_path):
    assert keys_main(["add-user", "petr", "reader", "Petr", "K."]) == 0
    assert keys_main(["add-key", "petr", "laptop", "2099-12-31"]) == 0
    out = capsys.readouterr().out
    key = next(line.strip() for line in out.splitlines() if line.strip().startswith("amk_"))
    assert unauthenticated_client.get("/api/v2/auth/me", headers={"X-API-Key": key}).json()["displayName"] == "Petr K."
    assert keys_main(["rotate", "petr", "laptop"]) == 0
    assert "revoke " in capsys.readouterr().out, "it says which key to revoke"
    assert keys_main(["users"]) == 0
    listing = capsys.readouterr().out
    assert "petr  (reader)" in listing and listing.count("laptop") == 2
    old_id = client.get("/api/v2/admin/users").json()["items"][0]["keys"][0]["id"]
    assert keys_main(["revoke", str(old_id)]) == 0
    assert unauthenticated_client.get("/api/v2/auth/me", headers={"X-API-Key": key}).status_code == 401
    assert keys_main(["set-role", "petr", "editor"]) == 0 and keys_main(["disable", "petr"]) == 0
    assert keys_main(["add-user", "petr", "reader"]) == 1
    assert "There is a user 'petr' already." in capsys.readouterr().err
    path = tmp_path / "keys.json"
    path.write_text('[{"name": "script", "role": "editor", "sha256": "' + "ab" * 32 + '"}]', encoding="utf-8")
    assert keys_main(["import", str(path)]) == 0
    assert "script: user (editor) with its key" in capsys.readouterr().out
    assert keys_main(["import", str(path)]) == 0
    assert "a user already" in capsys.readouterr().out


def test_old_entries_go_after_change_log_days(client, model, monkeypatch):
    with SessionLocal() as db:
        db.execute(insert(ChangeEntry).values(time=datetime.datetime(2020, 1, 1), model_id=model["id"], op="update",
                                              kind="element"))
        db.commit()
    assert len(_history(client, model["id"])) == 2  # the old one, and the model's creation
    monkeypatch.setattr(settings, "change_log_days", 30)
    monkeypatch.setattr(change_log, "_last_cleanup", None)
    client.post(f"/api/v2/models/{model['id']}/elements", json={"xmiIdentifier": "id-x", "type": "Goal", "name": "G"})
    entries = _history(client, model["id"])
    assert [(e["op"], e["kind"]) for e in entries] == [("create", "element"), ("create", "model")],         "the old entry is gone, the new ones stay"


def test_a_model_under_the_id_of_a_deleted_one_has_a_record_of_its_own(client):
    first = client.post("/api/v2/models", json={"xmiIdentifier": "id-a", "name": "First"}).json()
    client.post(f"/api/v2/models/{first['id']}/elements", json={"xmiIdentifier": "e1", "type": "Goal", "name": "Old"})
    assert client.delete(f"/api/v2/models/{first['id']}").status_code == 204
    second = client.post("/api/v2/models", json={"xmiIdentifier": "id-b", "name": "Second"}).json()
    if second["id"] != first["id"]:
        return  # MariaDB does not give the id again
    assert [(e["op"], e["name"]) for e in _history(client, second["id"])] == [("create", "Second")]
    assert client.delete(f"/api/v2/models/{second['id']}").status_code == 204
    assert [(e["op"], e["name"]) for e in _history(client, second["id"])] == [("deleteModel", "Second"), ("create", "Second")],         "a deleted model: its own record, not the one before it"
