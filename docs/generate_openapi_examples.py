"""
Writes the request and response examples of the endpoints into xmi_oas.json.

    python docs/generate_openapi_examples.py

The examples are not written by hand. This program imports the synthetic
model (tests/fixtures/Synthetic_Model.xml) into a throwaway database, calls
each endpoint, and stores what it sent and what came back as the `example`
of that operation. An example therefore always shows a response the API
really gives. Run it after changing a response or the synthetic model.

It also writes xmi_oas.json in one uniform layout (short objects on one
line, the rest indented by two spaces). Hand edits to the file are welcome;
running this program afterwards tidies them.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OAS = ROOT / "xmi_oas.json"
MODEL = ROOT / "tests" / "fixtures" / "Synthetic_Model.xml"

_METHODS = ("get", "post", "put", "delete")
_WIDTH = 110


# ---------------------------------------------------------------- layout

def dump(obj, indent: int = 0) -> str:
    """JSON with short objects and arrays on one line and the rest expanded."""
    pad = " " * indent
    if isinstance(obj, dict):
        if not obj:
            return "{}"
        inline = "{ " + ", ".join(f"{json.dumps(k)}: {dump(v)}" for k, v in obj.items()) + " }"
        nested = any(isinstance(v, (dict, list)) and v for v in obj.values())
        deep = any(
            isinstance(v, dict) and any(isinstance(x, (dict, list)) and x for x in v.values()) for v in obj.values()
        )
        if "\n" not in inline and len(inline) + indent <= _WIDTH and not deep and (not nested or len(obj) <= 2):
            return inline
        body = ",\n".join(f"{pad}  {json.dumps(k)}: {dump(v, indent + 2)}" for k, v in obj.items())
        return "{\n" + body + "\n" + pad + "}"
    if isinstance(obj, list):
        inline = "[" + ", ".join(dump(v) for v in obj) + "]"
        if "\n" not in inline and len(inline) + indent <= _WIDTH:
            return inline
        body = ",\n".join(f"{pad}  {dump(v, indent + 2)}" for v in obj)
        return "[\n" + body + "\n" + pad + "]"
    return json.dumps(obj, ensure_ascii=False)


def write(spec: dict) -> None:
    """The whole document, with a blank line between paths and between components."""
    def spaced(mapping: dict, indent: int) -> str:
        pad = " " * indent
        return "{\n\n" + ",\n\n".join(
            f"{pad}  {json.dumps(k)}: {dump(v, indent + 2)}" for k, v in mapping.items()
        ) + "\n\n" + pad + "}"

    parts = []
    for key, value in spec.items():
        if key == "paths":
            text = spaced(value, 2)
        elif key == "components":
            inner = ",\n\n".join(
                f"    {json.dumps(k)}: {spaced(v, 4) if k in ('schemas', 'parameters', 'responses') else dump(v, 4)}"
                for k, v in value.items()
            )
            text = "{\n\n" + inner + "\n\n  }"
        else:
            text = dump(value, 2)
        parts.append(f"  {json.dumps(key)}: {text}")
    text = "{\n" + ",\n".join(parts) + "\n}\n"
    assert json.loads(text) == spec
    OAS.write_text(text, encoding="utf-8", newline="\n")


# ---------------------------------------------------------------- examples

def collect() -> dict[str, dict]:
    """{operationId: {"request": body or None, "response": body}} from calls on the synthetic model."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        os.environ["DB_URL"] = f"sqlite:///{(Path(tmp) / 'examples.db').as_posix()}"
        os.environ["API_KEY"] = "examples"
        os.environ["API_KEYS_FILE"] = ""
        os.environ["REQUIRE_IF_MATCH"] = "false"  # the examples of a write that says no version; not the .env's
        sys.path.insert(0, str(ROOT))

        from fastapi.testclient import TestClient

        from app.database import engine
        from app.main import app
        from app.models.base import Base

        Base.metadata.create_all(bind=engine)
        try:
            with TestClient(app) as client:
                client.headers.update({"X-API-Key": "examples"})
                return _call_everything(client)
        finally:
            engine.dispose()


def _call_everything(client) -> dict[str, dict]:
    examples: dict[str, dict] = {}

    def record(operation_id: str, response, request=None, status: int = 200) -> dict:
        assert response.status_code == status, (operation_id, response.status_code, response.text[:300])
        examples[operation_id] = {"request": request, "response": response.json(), "status": status}
        return response.json()

    record.examples = examples

    record("getHealth", client.get("/health"))
    record("getAuthMe", client.get("/api/v2/auth/me"))
    record("getMetamodel", client.get("/api/v2/metamodel"))
    record("getRelationshipRules", client.get("/api/v2/metamodel/relationships",
                                              params={"source": "ApplicationComponent", "target": "DataObject"}))
    imported = record(
        "importModel",
        client.post("/api/v2/models/import", files={"file": (MODEL.name, MODEL.read_bytes(), "application/xml")}),
        status=201,
    )
    base = f"/api/v2/models/{imported['model']['id']}"

    def ids(path: str) -> dict[str, int]:
        return {i["xmiIdentifier"]: i["id"] for i in client.get(f"{base}/{path}", params={"limit": 1000}).json()["items"]}

    e, r, v = ids("elements"), ids("relationships"), ids("views")
    folders = {o["label"]: o["id"] for o in client.get(f"{base}/organizations").json()}

    def get(operation_id: str, path: str, **params):
        return record(operation_id, client.get(f"{base}/{path}", params=params))

    def post(operation_id: str, path: str, body: dict):
        return record(operation_id, client.post(f"{base}/{path}", json=body), request=body)

    get("getModelStats", "stats")
    get("searchModel", "search", q="kafka")
    get("listConnections", f"views/{v['v-overview']}/connections", limit=2, offset=2)
    get("getViewContent", f"views/{v['v-tech']}/content", include="concepts")
    get("getViewLinks", f"views/{v['v-overview']}/links")
    get("listViewLinks", "view-links")
    get("listElementViews", f"elements/{e['app-erp']}/views")
    get("listRelationshipViews", f"relationships/{r['r-flow-kafka-erp']}/views")
    get("listViewElements", f"views/{v['v-tech']}/elements", positions="true", limit=2)
    get("getFolderContents", f"organizations/{folders['Application']}/contents", limit=2)
    get("getElementFolder", f"elements/{e['app-erp']}/folder")
    get("getElementFolders", f"elements/{e['app-erp']}/folders")
    get("getRelationshipFolder", f"relationships/{r['r-flow-kafka-erp']}/folder")
    get("getRelationshipFolders", f"relationships/{r['r-flow-kafka-erp']}/folders")
    get("getViewFolder", f"views/{v['v-order']}/folder")
    get("getViewFolders", f"views/{v['v-order']}/folders")
    get("getPropertyIndex", "properties/index", maxValues=3)
    get("getPaths", "graph/paths", **{"from": e["app-shop"], "to": e["app-erp"], "k": 2})

    post("getNeighbourhood", "graph/neighbourhood", {"seeds": [e["app-kafka"]], "depth": 1, "direction": "both"})
    post("getSubgraph", "graph/subgraph", {
        "elementIds": [e["grp-core"], e["app-erp"], e["app-erp-billing"], e["app-kafka"]],
        "nesting": {"types": ["Composition", "Aggregation"]},
    })
    post("getImpact", "graph/impact", {"start": [e["app-kafka"]], "direction": "impact", "maxDepth": 2})
    post("getExpansionCounts", "graph/expansion-counts", {
        "elementIds": [e["proc-order"]], "visibleIds": [e["proc-order"], e["role-clerk"]],
    })
    get("getQuality", "analysis/quality", checks="elementsWithoutRelationships,emptyViews,duplicateNames", limit=5)
    post("getMatrix", "graph/matrix", {
        "rows": {"elementType": "ApplicationComponent"}, "columns": {"elementType": "ApplicationComponent"},
        "via": {"path": [{"types": ["Realization"], "direction": "out"}, {"types": ["Serving"], "direction": "out"}]},
    })
    post("getHierarchy", "graph/hierarchy", {"roots": {"elementType": "Grouping"}, "properties": ["Owner"]})
    post("resolveIdentifiers", "resolve", {
        "xmiIdentifiers": ["app-erp", "r-flow-kafka-erp", "v-order", "id-gone"],
        "folderPaths": [["Application", "ERP domain"], ["Application", "Gone"]],
    })

    # BL-13: changes in one transaction, with a ref from one operation to the next
    post("applyChanges", "changes", {"operations": [
        {"op": "createElement", "ref": "crm", "type": "ApplicationComponent", "name": "CRM", "properties": {"Owner": "Sales"}},
        {"op": "createRelationship", "type": "Serving", "source": {"elementRef": "crm"}, "target": {"elementId": e["proc-order"]},
         "name": "supports"},
        {"op": "updateElement", "element": {"id": e["app-legacy"]}, "name": "Legacy System (retiring)"},
    ]})

    # Lines without ends, for the export's check: one without ends, one without a target. In a source view, as
    # files of other tools have them; no client changes a source view (3.15.0), so it is a created one meanwhile.
    from sqlalchemy import update

    from app.database import engine
    from app.models.view import View

    def origin(value: str) -> None:
        with engine.begin() as connection:
            connection.execute(update(View).where(View.id == v["v-overview"]).values(origin=value))

    lines = f"{base}/views/{v['v-overview']}/connections"
    nodes = {n["xmiIdentifier"]: n["id"] for n in client.get(f"{base}/views/{v['v-overview']}/nodes").json()}
    origin("created")
    for body in ({"xmiIdentifier": "l-free", "type": "Line", "bendpoints": [{"x": 20, "y": 420}, {"x": 700, "y": 420}]},
                 {"xmiIdentifier": "l-half", "type": "Line", "sourceNodeId": nodes["n-ov-goal"]}):
        assert client.post(lines, json=body).status_code == 201
    origin("source")
    get("checkExport", "export/check")

    # BL-56 (3.15.0): a created view, with its content, and the content saved again
    body = {"name": "Ordering", "basedOn": "v-order", "content": {"nodes": [
        {"ref": "shop", "elementId": e["app-shop"], "x": 40, "y": 40, "w": 120, "h": 55},
        {"ref": "erp", "elementId": e["app-erp"], "x": 260, "y": 40, "w": 120, "h": 55},
    ]}}
    created = record("createView", client.post(f"{base}/views", json=body), request=body, status=201)
    body = {"nodes": [{"ref": "shop", "elementId": e["app-shop"], "x": 40, "y": 140, "w": 120, "h": 55}]}
    record("putViewContent", client.put(f"{base}/views/{created['id']}/content", json=body), request=body)

    # Linked models (BL-42), with a stand-in for Archi: the ".archimate" file holds
    # exchange XML, returned as it is. The server's folder is shown as D:\\Models.
    linked_model_examples(client, record)

    # Last, because it gives everything in the model new ids: the same file
    # again, replacing the model. Its 201 example is the first import's.
    first = examples["importModel"]
    record(
        "importModel",
        client.post("/api/v2/models/import", params={"replace": "true", "overwriteChanges": "true"},
                    files={"file": (MODEL.name, MODEL.read_bytes(), "application/xml")}),
    )
    replaced = examples.pop("importModel")
    examples["importModel"] = first
    examples["replaceModel"] = {**replaced, "operation": "importModel"}
    return examples


_TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")


def _fixed_times(text: str) -> str:
    """The times of an example moved together so that the first is 08:00 UTC: the file does not change with each run."""
    found = _TIME.findall(text)
    if not found:
        return text
    shift = datetime.datetime(2026, 10, 15, 8) - datetime.datetime.fromisoformat(found[0][:-1])
    return _TIME.sub(lambda m: (datetime.datetime.fromisoformat(m.group()[:-1]) + shift).isoformat() + "Z", text)


def linked_model_examples(client, record) -> None:
    from app.config import settings
    from app.services import model_links

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        settings.linked_files_dirs = folder
        model_links.archimate_file_to_exchange = lambda path: path.read_bytes()
        model_links.require_archi = lambda: None
        path = Path(folder) / "Shop.archimate"
        xml = MODEL.read_bytes().replace(b'identifier="synthetic-model"', b'identifier="shop-model"', 1)
        path.write_bytes(xml.replace(b">Synthetic Test Model<", b">Shop<"))
        body = {"path": str(path), "intervalMinutes": 60}
        created = record("createLinkedModel", client.post("/api/v2/models/linked", json=body), request=body, status=201)
        base = f"/api/v2/models/{created['model']['id']}"
        # the same file again: the model is replaced from it (200)
        first = record.examples.pop("createLinkedModel")
        record("createLinkedModel", client.post("/api/v2/models/linked", json=body), request=body)
        record.examples["relinkModel"] = {**record.examples.pop("createLinkedModel"), "operation": "createLinkedModel"}
        record.examples["createLinkedModel"] = first
        record("getModelLink", client.get(f"{base}/link"))
        record("listModelLinks", client.get("/api/v2/models/links"))
        body = {"path": str(path), "intervalMinutes": 30}
        record("putModelLink", client.put(f"{base}/link", json=body), request=body)
        path.write_bytes(path.read_bytes().replace(b">Web Shop<", b">Web Shop 2<"))
        record("updateLinkedModel", client.post(f"{base}/link/update"))
        # the server's folder, as a reader of the description would have it
        for operation in ("createLinkedModel", "relinkModel", "getModelLink", "listModelLinks", "putModelLink", "updateLinkedModel"):
            example = record.examples[operation]
            for key in ("request", "response"):
                text = json.dumps(example[key]).replace(json.dumps(str(Path(folder).resolve()))[1:-1], "D:\\\\Models")
                text = text.replace(json.dumps(folder)[1:-1], "D:\\\\Models")
                example[key] = json.loads(_fixed_times(text))


def apply(spec: dict, examples: dict[str, dict]) -> list[str]:
    """Store the examples in the spec; returns the operation ids that got one."""
    done = []
    for item in spec["paths"].values():
        for method in _METHODS:
            operation = item.get(method)
            if not operation or operation.get("operationId") not in examples:
                continue
            for example in [examples[operation["operationId"]]] + [
                x for x in examples.values() if x.get("operation") == operation["operationId"]
            ]:
                success = str(example["status"])
                operation["responses"][success]["content"]["application/json"]["example"] = example["response"]
                if example["request"] is not None:
                    operation["requestBody"]["content"]["application/json"]["example"] = example["request"]
            done.append(operation["operationId"])
    return done


def _answers_json(operation: dict) -> bool:
    success = operation["responses"].get("200") or operation["responses"].get("201") or {}
    return "application/json" in success.get("content", {})


def operations_needing_an_example(spec: dict) -> set[str]:
    """
    Every operation that has a response example in the file: each must still get one.
    (The plain CRUD operations have none; the helpers, search, import and the like do.)
    """
    wanted = set()
    for item in spec["paths"].values():
        for m in _METHODS:
            operation = item.get(m)
            if operation and _answers_json(operation) and any(
                "example" in r.get("content", {}).get("application/json", {}) for r in operation["responses"].values()
            ):
                wanted.add(operation["operationId"])
    return wanted


def main() -> None:
    spec = json.loads(OAS.read_text(encoding="utf-8"))
    examples = collect()
    done = set(apply(spec, examples))
    missing = operations_needing_an_example(spec) - done
    unknown = {key for key, example in examples.items() if example.get("operation", key) not in done}
    if missing or unknown:
        raise SystemExit(f"No example for: {sorted(missing)}. No operation for: {sorted(unknown)}.")
    write(spec)
    print(f"Wrote {len(done)} examples to {OAS}")


if __name__ == "__main__":
    main()
