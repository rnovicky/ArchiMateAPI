"""
Releases 2.0.0 to 3.6.0: version numbers, /api/v2 as the only version (3.0.0
removed /api/v2), the examples in the OpenAPI description (BL-15), and the
query parameters of every operation compared with that description.
"""

import importlib.util

from fastapi.routing import APIRoute

from app.main import app
from app.version import API_VERSIONS, APP_VERSION

from ._routes import api_routes, normalize
from .conftest import _API_ROOT, CORS_ORIGIN

_spec = importlib.util.spec_from_file_location(
    "generate_openapi_examples", _API_ROOT / "docs" / "generate_openapi_examples.py"
)
examples = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(examples)


# ---------------------------------------------------------------- version

def test_version_is_the_release(client):
    assert APP_VERSION == "3.29.0"
    assert app.openapi()["info"]["version"] == APP_VERSION
    assert client.get("/health").json() == {"status": "ok", "version": "3.29.0", "apiVersions": ["v2"]}
    assert API_VERSIONS == ("v2",)


# ---------------------------------------------------------------- /api/v2 is gone (3.0.0)

def test_v1_is_gone(client, model):
    for url in ("/api/v1/models", f"/api/v1/models/{model['id']}", f"/api/v1/models/{model['id']}/elements"):
        assert client.get(url).status_code == 404, url
    assert all(route.path.startswith("/api/v2/") for route in api_routes())


def test_no_deprecation_headers(client, model):
    for url in (f"/api/v2/models/{model['id']}/elements", "/health", "/openapi.json"):
        resp = client.get(url)
        assert resp.status_code == 200
        assert not {"deprecation", "link", "sunset"} & set(resp.headers), url


def test_a_browser_on_another_origin_can_read_the_headers_it_needs(client, model):
    resp = client.get(f"/api/v2/models/{model['id']}", headers={"Origin": CORS_ORIGIN})
    exposed = {h.strip() for h in resp.headers["access-control-expose-headers"].lower().split(",")}
    assert exposed == {"content-disposition", "etag", "x-open-lines", "x-request-id"}  # x-request-id: 3.11.0


# ---------------------------------------------------------------- OpenAPI: paths, examples

def _operations(spec):
    for path, item in spec["paths"].items():
        for method in ("get", "post", "put", "delete"):
            if method in item:
                yield path, method, item[method]


def test_openapi_describes_v2_only():
    counted = 0
    for path, method, operation in _operations(app.openapi()):
        assert path.startswith("/api/v2/") or path == "/health", (method, path)
        assert "deprecated" not in operation, (method, path)
        counted += path.startswith("/api/v2/")
    assert counted == 127  # 3.15.0: PUT …/views/{id}/content; 3.17.0: GET /events; 3.20.0: GET /models/link-files; 3.24.0: recipe scripts; 3.25.0: stored scripts, a recipe as a script; 3.26.0: live templates; 3.28.0: delete-recipes


def test_every_operation_with_an_example_keeps_it():
    import json

    wanted = examples.operations_needing_an_example(json.loads((_API_ROOT / "xmi_oas.json").read_text(encoding="utf-8")))
    spec = app.openapi()
    assert len(wanted) == 41  # 3.15.0: createView, putViewContent; 3.20.0: listLinkFiles
    for path, method, operation in _operations(spec):
        if operation.get("operationId") not in wanted:
            continue
        success = next(code for code in ("200", "201") if code in operation["responses"])
        content = operation["responses"][success]["content"]["application/json"]
        assert "example" in content, operation["operationId"]
        if method == "post" and "application/json" in operation.get("requestBody", {}).get("content", {}):
            assert "example" in operation["requestBody"]["content"]["application/json"], operation["operationId"]


def test_examples_have_the_shape_of_live_responses(client, synthetic):
    """Spot checks: an example and the live response to the same question have the same fields."""
    by_id = {op["operationId"]: op for _p, _m, op in _operations(app.openapi()) if "operationId" in op}

    def example(operation_id):
        return by_id[operation_id]["responses"]["200"]["content"]["application/json"]["example"]

    stats = client.get(f"{synthetic.base}/stats").json()
    assert {**example("getModelStats"), "modelId": synthetic.id} == stats

    live = client.post(f"{synthetic.base}/graph/neighbourhood", json={"seeds": [synthetic.elements["app-kafka"]]}).json()
    shown = example("getNeighbourhood")
    assert set(shown) == set(live)
    assert [e["xmiIdentifier"] for e in shown["elements"]] == [e["xmiIdentifier"] for e in live["elements"]]
    assert set(example("searchModel")["elements"]["items"][0]) == set(
        client.get(f"{synthetic.base}/search", params={"q": "kafka"}).json()["elements"]["items"][0]
    )


def test_openapi_file_is_in_the_generators_layout():
    """Hand edits are fine; docs/generate_openapi_examples.py then writes the file in its uniform layout."""
    import json

    text = (_API_ROOT / "xmi_oas.json").read_text(encoding="utf-8")
    assert text.startswith('{\n  "openapi": "3.1.0",\n') and text.endswith("}\n")
    assert json.loads(text)["info"]["version"] == APP_VERSION


# ---------------------------------------------------------------- query parameters

def _documented_query_parameters(spec, path_item, operation) -> set[str]:
    names = set()
    for parameter in [*path_item.get("parameters", []), *operation.get("parameters", [])]:
        if "$ref" in parameter:
            parameter = spec["components"]["parameters"][parameter["$ref"].rsplit("/", 1)[1]]
        if parameter["in"] == "query":
            names.add(parameter["name"])
    return names


def _query_parameters(route: APIRoute) -> set[str]:
    """Every query parameter a route takes, its dependencies' included."""
    names = set()

    def walk(dependant):
        names.update(p.alias for p in dependant.query_params)
        for sub in dependant.dependencies:
            walk(sub)

    walk(route.dependant)
    return names


def test_query_parameters_match_the_description():
    """
    A parameter that is described but not implemented is silently ignored by
    the server, and one that is implemented but not described cannot be
    found by a client. Both have happened (finding F9 in PLAN.md).
    """
    spec = app.openapi()
    described = {}
    for path, item in spec["paths"].items():
        for method in ("get", "post", "put", "delete"):
            if method in item:
                described[(method.upper(), normalize(path))] = _documented_query_parameters(spec, item, item[method])

    differences = []
    answered = set()
    for route in api_routes():
        for method in route.methods - {"HEAD"}:
            if (method, route.path) in answered:
                continue
            answered.add((method, route.path))
            documented = described[(method, normalize(route.path))]
            implemented = _query_parameters(route)
            if documented != implemented:
                differences.append(
                    f"{method} {route.path}: only described {sorted(documented - implemented)}, "
                    f"only implemented {sorted(implemented - documented)}"
                )
    assert differences == []


def test_neighbours_direction(client, synthetic):
    """The description offered `direction` on the neighbours of an element before the code did."""
    url = f"{synthetic.base}/elements/{synthetic.elements['app-kafka']}/neighbours"
    both = client.get(url).json()
    assert (len(both["outgoing"]), len(both["incoming"])) == (1, 3)
    assert client.get(url, params={"direction": "both"}).json() == both

    out = client.get(url, params={"direction": "outgoing"}).json()
    assert out["outgoing"] == both["outgoing"] and out["incoming"] == []
    incoming = client.get(url, params={"direction": "incoming"}).json()
    assert incoming["incoming"] == both["incoming"] and incoming["outgoing"] == []

    flows_in = client.get(url, params={"direction": "incoming", "relationshipType": "Flow"}).json()
    assert [n["element"]["name"] for n in flows_in["incoming"]] == ["Web Shop"]
    assert client.get(url, params={"direction": "sideways"}).status_code == 422
