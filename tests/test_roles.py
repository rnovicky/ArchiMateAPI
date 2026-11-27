"""
API-8: API keys with roles.

`test_role_table` covers every operation of the application with every role.
The expected role is stated here independently of app/auth.py: reading needs
`reader`, the four operations on a model as a whole need `admin`, everything
else needs `editor`. Since 3.11.0 users and keys (/admin) need `admin`, and
the record of changes (/history) needs `editor`.
"""

import json
import logging

import pytest
from fastapi.testclient import TestClient

from app.auth import Principal, Role, load_keys, required_role
from app.config import settings
from app.keys import main as keys_main
from app.main import app

from ._routes import fill, operations, without_version
from .conftest import API_KEY, EDITOR_KEY, READER_KEY

KEYS = {Role.reader: READER_KEY, Role.editor: EDITOR_KEY, Role.admin: API_KEY}

ADMIN_OPERATIONS = {
    ("POST", "/models"),
    ("POST", "/models/import"),
    ("PUT", "/models/{model_id}"),
    ("DELETE", "/models/{model_id}"),
}

# Linked models (BL-42), v2 only: which files the server reads is the admin's to decide.
ADMIN_LINK_OPERATIONS = {
    ("POST", "/models/linked"),
    ("PUT", "/models/{model_id}/link"),
    ("DELETE", "/models/{model_id}/link"),
    ("GET", "/models/link-files"),  # 3.20.0: the picker shows the server's files
}

# Read-only operations that use POST, because their input can be a long list of ids.
READING_POSTS = {
    "/models/{model_id}/graph/neighbourhood",
    "/models/{model_id}/graph/subgraph",
    "/models/{model_id}/graph/impact",
    "/models/{model_id}/graph/expansion-counts",
    "/models/{model_id}/resolve",
    "/models/{model_id}/graph/matrix",
    "/models/{model_id}/graph/hierarchy",
    "/models/{model_id}/recipe-scripts/check",  # 3.24.0: a dry run
    "/models/{model_id}/views/{view_id}/recipe-script/check",  # 3.25.0: a dry run
}

# The record of changes (3.11.0): for those who change things.
EDITOR_READS = {("GET", "/models/{model_id}/history")}

OPERATIONS = list(operations())
# Called below with every role. Not the change events (3.17.0): a stream that stays open (test_v317 tests it).
CALLED = [(m, p) for m, p in OPERATIONS if without_version(p) != "/events"]


def expected_role(method: str, path: str) -> Role:
    if (method, without_version(path)) in ADMIN_OPERATIONS | ADMIN_LINK_OPERATIONS:
        return Role.admin
    if without_version(path).startswith("/admin/"):
        return Role.admin
    if (method, without_version(path)) in EDITOR_READS:
        return Role.editor
    if method == "POST" and without_version(path) in READING_POSTS:
        return Role.reader
    return Role.reader if method == "GET" else Role.editor


def call(client: TestClient, method: str, path: str, key: str | None):
    """Call an operation on ids that do not exist; a sufficient role then gets 404 or 422, never data loss."""
    headers = {"X-API-Key": key} if key else {}
    body = {} if method in ("POST", "PUT") else None
    return client.request(method, fill(path, default=999999), headers=headers, json=body)


@pytest.fixture()
def anonymous(_clean_tables):
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def test_every_admin_operation_exists():
    found = {(m, p) for m, p in OPERATIONS if (m, without_version(p)) in ADMIN_OPERATIONS}
    assert len(found) == len(ADMIN_OPERATIONS)


@pytest.mark.parametrize("method,path", CALLED)
@pytest.mark.parametrize("role", list(Role), ids=lambda r: r.name)
def test_role_table(anonymous, method, path, role):
    needed = expected_role(method, path)
    resp = call(anonymous, method, path, KEYS[role])
    if role < needed:
        assert resp.status_code == 403, resp.text
        body = resp.json()
        assert body["code"] == "FORBIDDEN"
        assert f"'{needed.name}' is required" in body["message"]
    else:
        assert resp.status_code not in (401, 403), resp.text


@pytest.mark.parametrize("method,path", OPERATIONS)
@pytest.mark.parametrize("key", [None, "not-a-key", ""], ids=["no-key", "wrong-key", "empty-key"])
def test_every_operation_needs_a_valid_key(anonymous, method, path, key):
    resp = call(anonymous, method, path, key)
    assert resp.status_code == 401, resp.text
    assert resp.json()["code"] == "UNAUTHORIZED"


def test_required_role_agrees_with_the_table():
    for method, path in OPERATIONS:
        assert required_role(method, path) == expected_role(method, path), (method, path)


def test_reader_can_read_but_not_write(anonymous, model):
    reader = {"X-API-Key": READER_KEY}
    base = f"/api/v2/models/{model['id']}"
    assert anonymous.get(base, headers=reader).status_code == 200
    assert anonymous.get(f"{base}/export", headers=reader).status_code == 200
    resp = anonymous.post(
        f"{base}/elements",
        headers=reader,
        json={"xmiIdentifier": "x", "type": "BusinessActor", "name": "X"},
    )
    assert resp.status_code == 403
    assert resp.json()["message"] == "API key 'test-reader' has role 'reader'; 'editor' is required."
    assert anonymous.get(f"{base}/elements", headers=reader).json()["total"] == 0


def test_editor_can_change_content_but_not_the_model(anonymous, model):
    editor = {"X-API-Key": EDITOR_KEY}
    base = f"/api/v2/models/{model['id']}"
    created = anonymous.post(
        f"{base}/elements",
        headers=editor,
        json={"xmiIdentifier": "x", "type": "BusinessActor", "name": "X"},
    )
    assert created.status_code == 201, created.text
    assert anonymous.put(base, headers=editor, json={"name": "Renamed"}).status_code == 403
    assert anonymous.delete(base, headers=editor).status_code == 403
    assert anonymous.post("/api/v2/models/import", headers=editor).status_code == 403
    assert anonymous.get(base, headers=editor).json()["name"] == model["name"]


@pytest.mark.parametrize(
    "role,name,permissions",
    [
        (Role.reader, "test-reader", ["read"]),
        (Role.editor, "test-editor", ["read", "write"]),
        (Role.admin, "default", ["read", "write", "import", "deleteModel"]),
    ],
    ids=lambda v: v.name if isinstance(v, Role) else None,
)
def test_auth_me(anonymous, role, name, permissions):
    resp = anonymous.get("/api/v2/auth/me", headers={"X-API-Key": KEYS[role]})
    assert resp.status_code == 200
    assert resp.json() == {"name": name, "role": role.name, "permissions": permissions,
                           "source": "default" if name == "default" else "file", "keyLabel": None,
                           "displayName": None, "expiresAt": None, "expiresSoon": False,
                           "requireIfMatch": settings.require_if_match}


def test_auth_me_needs_a_key(anonymous):
    assert anonymous.get("/api/v2/auth/me").status_code == 401
    assert anonymous.get("/api/v2/auth/me", headers={"X-API-Key": API_KEY}).status_code == 200


def test_keys_do_not_appear_in_the_logs(anonymous, model, caplog):
    caplog.set_level(logging.DEBUG)
    for key in (*KEYS.values(), "some-wrong-key"):
        headers = {"X-API-Key": key}
        anonymous.get("/api/v2/models", headers=headers)
        anonymous.delete(f"/api/v2/models/{model['id']}/elements/999999", headers=headers)
        anonymous.get("/api/v2/auth/me", headers=headers)
    for key in (*KEYS.values(), "some-wrong-key"):
        assert key not in caplog.text


# ---------------------------------------------------------------- key configuration

def test_api_key_alone_is_the_admin_key():
    assert [p for _, p in load_keys("secret", "")] == [Principal("default", Role.admin, source="default")]


def test_no_keys_configured_means_nobody_gets_in():
    assert load_keys("", "") == []


def test_keys_file_is_loaded(tmp_path):
    path = tmp_path / "keys.json"
    path.write_text(json.dumps([{"name": "browser", "role": "reader", "sha256": "AB" * 32}]))
    keys = load_keys("secret", str(path))
    assert keys[1] == ("ab" * 32, Principal("browser", Role.reader))


@pytest.mark.parametrize(
    "content,message",
    [
        ("not json", "cannot be read"),
        ('{"name": "x"}', "must contain a JSON array"),
        ('["x"]', "must be an object"),
        ('[{"role": "reader", "sha256": "' + "a" * 64 + '"}]', "'name' must be"),
        ('[{"name": "default", "role": "reader", "sha256": "' + "a" * 64 + '"}]', "used twice"),
        ('[{"name": "x", "role": "owner", "sha256": "' + "a" * 64 + '"}]', "'role' must be one of"),
        ('[{"name": "x", "role": "reader", "sha256": "abc"}]', "64 hexadecimal digits"),
        ('[{"name": "x", "role": "reader", "sha256": "plain-text-key"}]', "64 hexadecimal digits"),
    ],
)
def test_invalid_keys_file_stops_startup(tmp_path, content, message):
    path = tmp_path / "keys.json"
    path.write_text(content)
    with pytest.raises(RuntimeError, match=message):
        load_keys("secret", str(path))


def test_missing_keys_file_stops_startup(tmp_path):
    with pytest.raises(RuntimeError, match="cannot be read"):
        load_keys("secret", str(tmp_path / "absent.json"))


def test_keys_helper_prints_the_digest(capsys):
    assert keys_main(["hash", READER_KEY]) == 0
    digest = capsys.readouterr().out.strip()
    assert load_keys(READER_KEY, "")[0][0] == digest


def test_keys_helper_rejects_wrong_usage(capsys):
    assert keys_main([]) == 2
    assert keys_main(["encrypt", "x"]) == 2
    assert "python -m app.keys hash" in capsys.readouterr().err
