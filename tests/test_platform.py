"""
Phase 1 platform items: the routes under /api/v2 (spec 0.1; /api/v2 was
removed in 3.0.0), CORS (API-3), the launcher (API-7) and the health check
(spec 0.4, BL-6).
"""

import logging
import socket

from fastapi import FastAPI

import app.__main__ as launcher
import app.main as main_module
from app.main import app, configure_cors
from app.version import API_VERSIONS, APP_VERSION

from ._routes import operations, without_version
from .conftest import CORS_ORIGIN

# ---------------------------------------------------------------- versions


def test_every_operation_is_under_v2():
    found = {(method, without_version(path)) for method, path in operations()}
    assert all(path.startswith("/api/v2/") for _method, path in operations())
    # what v2 added to the operations of 1.0.0 (they are all still there)
    assert {
        ("GET", "/auth/me"),
        ("GET", "/models/{model_id}/stats"),
        ("GET", "/models/{model_id}/view-links"),
        ("GET", "/models/{model_id}/elements/{element_id}/views"),
        ("GET", "/models/{model_id}/relationships/{rel_id}/views"),
        ("GET", "/models/{model_id}/views/{view_id}/content"),
        ("GET", "/models/{model_id}/views/{view_id}/links"),
        # graph and query helpers
        ("POST", "/models/{model_id}/graph/neighbourhood"),
        ("POST", "/models/{model_id}/graph/subgraph"),
        ("POST", "/models/{model_id}/graph/impact"),
        ("POST", "/models/{model_id}/graph/expansion-counts"),
        ("GET", "/models/{model_id}/graph/paths"),
        ("POST", "/models/{model_id}/resolve"),
        ("GET", "/models/{model_id}/export/check"),
        ("POST", "/models/linked"),
        ("GET", "/models/links"),
        ("GET", "/models/{model_id}/link"),
        ("PUT", "/models/{model_id}/link"),
        ("DELETE", "/models/{model_id}/link"),
        ("POST", "/models/{model_id}/link/update"),
        ("GET", "/models/{model_id}/organizations/{org_id}/contents"),
        ("GET", "/models/{model_id}/elements/{element_id}/folder"),
        ("GET", "/models/{model_id}/relationships/{rel_id}/folder"),
        ("GET", "/models/{model_id}/views/{view_id}/folder"),
        ("GET", "/models/{model_id}/elements/{element_id}/folders"),
        ("GET", "/models/{model_id}/relationships/{rel_id}/folders"),
        ("GET", "/models/{model_id}/views/{view_id}/folders"),
        ("GET", "/models/{model_id}/views/{view_id}/elements"),
        ("GET", "/models/{model_id}/properties/index"),
        ("GET", "/metamodel"),
        ("GET", "/metamodel/relationships"),
        ("POST", "/models/{model_id}/changes"),
        ("GET", "/models/{model_id}/analysis/quality"),
        ("POST", "/models/{model_id}/graph/matrix"),
        ("POST", "/models/{model_id}/graph/hierarchy"),
        # users and keys, the record of changes (3.11.0)
        ("GET", "/admin/users"),
        ("POST", "/admin/users"),
        ("GET", "/admin/users/{user_id}"),
        ("PUT", "/admin/users/{user_id}"),
        ("DELETE", "/admin/users/{user_id}"),
        ("POST", "/admin/users/{user_id}/keys"),
        ("DELETE", "/admin/keys/{key_id}"),
        ("GET", "/models/{model_id}/history"),
        # a model's snapshot (3.14.0)
        ("GET", "/models/{model_id}/snapshot"),
        # change events (3.17.0)
        ("GET", "/events"),
    } < found
    assert len(found) == 127  # 3.15.0: PUT …/views/{id}/content; 3.17.0: GET /events; 3.20.0: GET /models/link-files; 3.24.0: recipe scripts; 3.25.0: stored scripts, a recipe as a script; 3.26.0: live templates; 3.28.0: delete-recipes


def test_v2_answers(client, model):
    assert client.get("/api/v2/models").json()["items"] == [model]
    assert client.get(f"/api/v2/models/{model['id']}").json() == model


def test_served_openapi_has_unique_operation_ids():
    seen = []
    for item in app.openapi()["paths"].values():
        seen += [op["operationId"] for op in item.values() if isinstance(op, dict) and "operationId" in op]
    assert len(seen) == len(set(seen))


def test_served_openapi_version_matches_the_app():
    assert app.openapi()["info"]["version"] == APP_VERSION


def test_env_example_names_every_setting():
    """
    The API refuses a .env with a setting it does not know, and deploy.ps1 comments out
    the settings .env.example does not name; so .env.example must name all of them.
    """
    import re

    from app.config import Settings
    from .conftest import _API_ROOT

    text = (_API_ROOT / ".env.example").read_text(encoding="utf-8")
    named = set(re.findall(r"^\s*#?\s*([A-Z][A-Z0-9_]*)\s*=", text, re.M))
    assert named == {name.upper() for name in Settings.model_fields}


# ---------------------------------------------------------------- CORS


def _preflight(client, origin, path="/api/v2/models", method="GET"):
    return client.options(
        path,
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": method,
            "Access-Control-Request-Headers": "X-API-Key",
        },
    )


def test_preflight_from_an_allowed_origin_needs_no_key(unauthenticated_client):
    resp = _preflight(unauthenticated_client, CORS_ORIGIN)
    assert resp.status_code == 200
    assert resp.headers["access-control-allow-origin"] == CORS_ORIGIN
    assert "x-api-key" in resp.headers["access-control-allow-headers"].lower()
    assert resp.headers["access-control-max-age"] == "600"
    assert "access-control-allow-credentials" not in resp.headers


def test_preflight_for_a_write_from_an_allowed_origin(unauthenticated_client):
    resp = _preflight(unauthenticated_client, CORS_ORIGIN, "/api/v2/models/1/elements", "POST")
    assert resp.status_code == 200
    assert "POST" in resp.headers["access-control-allow-methods"]


def test_preflight_from_another_origin_gets_no_cors_headers(unauthenticated_client):
    resp = _preflight(unauthenticated_client, "http://evil.example")
    assert "access-control-allow-origin" not in resp.headers


def test_actual_request_carries_the_origin_header_even_on_errors(client, unauthenticated_client):
    ok = client.get("/api/v2/models", headers={"Origin": CORS_ORIGIN})
    assert ok.headers["access-control-allow-origin"] == CORS_ORIGIN
    # Without it a browser would hide the 401 body from the calling page.
    denied = unauthenticated_client.get("/api/v2/models", headers={"Origin": CORS_ORIGIN})
    assert denied.status_code == 401
    assert denied.headers["access-control-allow-origin"] == CORS_ORIGIN


def test_cors_is_off_when_no_origin_is_configured():
    bare = FastAPI()
    assert configure_cors(bare, [], 600) is False
    assert bare.user_middleware == []


def test_cors_origin_setting_is_a_comma_separated_list():
    from app.config import Settings

    settings = Settings(cors_origins=" http://a:1 , http://b:2,, ")
    assert settings.cors_origin_list == ["http://a:1", "http://b:2"]
    assert Settings(cors_origins="").cors_origin_list == []


# ---------------------------------------------------------------- launcher


def test_loopback_sockets_listen_on_ipv4_and_ipv6_with_one_port():
    sockets = launcher.loopback_sockets(0)
    try:
        assert sockets[0].family == socket.AF_INET
        assert sockets[0].getsockname()[0] == "127.0.0.1"
        port = sockets[0].getsockname()[1]
        if len(sockets) == 2:  # absent only where IPv6 is switched off
            assert sockets[1].family == socket.AF_INET6
            assert sockets[1].getsockname()[:2] == ("::1", port)
    finally:
        for sock in sockets:
            sock.close()


def test_loopback_sockets_continue_without_ipv6(monkeypatch, caplog):
    real = launcher._bound_socket

    def no_ipv6(family, host, port):
        if family == socket.AF_INET6:
            raise OSError("IPv6 is disabled")
        return real(family, host, port)

    monkeypatch.setattr(launcher, "_bound_socket", no_ipv6)
    with caplog.at_level(logging.WARNING):
        sockets = launcher.loopback_sockets(0)
    try:
        assert [s.family for s in sockets] == [socket.AF_INET]
        assert "continuing with 127.0.0.1 only" in caplog.text
    finally:
        for sock in sockets:
            sock.close()


def test_ctrl_c_ends_the_launcher_quietly(monkeypatch):
    """After a clean shutdown uvicorn raises KeyboardInterrupt; python -m app must not print it as a traceback."""
    import uvicorn

    sockets = []

    def interrupted(self, sockets=None, _seen=sockets):
        _seen.extend(sockets or [])
        raise KeyboardInterrupt

    monkeypatch.setattr(main_module.settings, "host", "127.0.0.1")
    monkeypatch.setattr(main_module.settings, "port", 0)
    monkeypatch.setattr(uvicorn.Server, "run", interrupted)
    try:
        launcher.main()  # returns instead of raising
    finally:
        for sock in sockets:
            sock.close()


# ---------------------------------------------------------------- health


def test_health_reports_versions(unauthenticated_client):
    resp = unauthenticated_client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "version": APP_VERSION, "apiVersions": list(API_VERSIONS)}


def test_health_returns_503_when_the_database_is_unreachable(unauthenticated_client, monkeypatch):
    class BrokenEngine:
        def connect(self):
            raise RuntimeError("database is down")

    monkeypatch.setattr(main_module, "engine", BrokenEngine())
    resp = unauthenticated_client.get("/health")
    assert resp.status_code == 503
    assert resp.json() == {"status": "unavailable", "version": APP_VERSION, "apiVersions": list(API_VERSIONS)}
