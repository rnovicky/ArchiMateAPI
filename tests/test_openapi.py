"""
GET /openapi.json (and therefore /docs, /redoc) must serve the hand-maintained
xmi_oas.json as it is, not FastAPI's auto-generated schema — see app/main.py.
"""

import json

from app.main import app

from ._routes import normalize
from .conftest import _API_ROOT

OAS_PATH = _API_ROOT / "xmi_oas.json"


def _served_spec() -> dict:
    with open(OAS_PATH, encoding="utf-8") as f:
        return json.load(f)


def test_openapi_json_is_built_from_the_hand_maintained_spec(unauthenticated_client):
    resp = unauthenticated_client.get("/openapi.json")
    assert resp.status_code == 200
    assert resp.json() == _served_spec()


def test_openapi_json_declares_api_key_auth(unauthenticated_client):
    body = unauthenticated_client.get("/openapi.json").json()
    schemes = body["components"]["securitySchemes"]
    assert schemes["ApiKeyAuth"]["type"] == "apiKey"
    assert schemes["ApiKeyAuth"]["name"] == "X-API-Key"


def test_docs_and_redoc_load(unauthenticated_client):
    assert unauthenticated_client.get("/docs").status_code == 200
    assert unauthenticated_client.get("/redoc").status_code == 200


def test_openapi_paths_match_live_routes():
    """
    xmi_oas.json is hand-maintained (see app/main.py), so nothing else
    enforces that it stays in sync with the route table as endpoints are
    added or changed. This test is that enforcement: every operation the
    application serves under /api/ (every version) and /health must appear in
    the served spec, and vice versa. Path-parameter names may differ (e.g.
    {model_id} vs {modelId}), but the shape and the method must match.
    """
    live_ops = set()
    for route in app.routes:
        path = getattr(route, "path", None)
        methods = getattr(route, "methods", None) or set()
        if not path or not (path.startswith("/api/") or path == "/health"):
            continue
        for method in methods:
            if method != "HEAD":
                live_ops.add((normalize(path), method))

    oas_ops = set()
    for path, operations in _served_spec()["paths"].items():
        for method in operations:
            if method.upper() in ("GET", "POST", "PUT", "DELETE", "PATCH"):
                oas_ops.add((normalize(path), method.upper()))

    missing_from_spec = live_ops - oas_ops
    missing_from_app = oas_ops - live_ops
    assert not missing_from_spec, f"Routes missing from xmi_oas.json: {sorted(missing_from_spec)}"
    assert not missing_from_app, f"xmi_oas.json paths with no matching route: {sorted(missing_from_app)}"


def test_every_ref_in_the_spec_resolves():
    spec = _served_spec()

    def refs(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "$ref":
                    yield value
                else:
                    yield from refs(value)
        elif isinstance(node, list):
            for value in node:
                yield from refs(value)

    for ref in set(refs(spec)):
        target = spec
        for part in ref.removeprefix("#/").split("/"):
            assert part in target, f"Unresolved $ref: {ref}"
            target = target[part]
