"""
Release 3.6.0: the report helpers.

* HLP-10, GET …/analysis/quality: per check, the items of a model that are
  probably unfinished or wrong.
* HLP-11, POST …/graph/matrix: which row elements connect to which column
  elements, directly or along a path pattern; JSON and CSV.
* HLP-12, POST …/graph/hierarchy: the elements below root elements, for
  landscape maps.

The synthetic model (tests/fixtures/build_synthetic_model.py) holds most
cases; the others are made here.
"""

from __future__ import annotations

from .test_properties import _view


def _quality(client, model_id, **params):
    resp = client.get(f"/api/v2/models/{model_id}/analysis/quality", params=params)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _ids(group):
    return {item["id"] for item in group["items"]}


def test_every_check_on_the_synthetic_model(synthetic):
    report = _quality(synthetic.client, synthetic.id, limit=1000)
    checks = report["checks"]
    assert list(checks) == ["elementsInNoView", "elementsWithoutRelationships", "unfiledElements",
                            "unfiledRelationships", "unfiledViews", "duplicateNames", "emptyViews", "emptyLabels",
                            "relationshipsNotAllowed"]
    assert report["modelId"] == synthetic.id and "revision" in report
    orphan = synthetic.elements["app-orphan"]
    assert orphan in _ids(checks["elementsInNoView"])
    assert {synthetic.elements["app-discount"], synthetic.elements["app-legacy"]} <= _ids(checks["elementsInNoView"])
    assert _ids(checks["elementsWithoutRelationships"]) == {orphan, synthetic.elements["app-discount"]}
    assert orphan in _ids(checks["unfiledElements"])
    assert synthetic.elements["app-erp"] not in _ids(checks["unfiledElements"])
    flows = {synthetic.relationships["r-flow-shop-kafka"], synthetic.relationships["r-flow-kafka-erp"]}
    assert not flows & _ids(checks["unfiledRelationships"])  # filed in Relations/Flows
    assert checks["unfiledRelationships"]["total"] > 20       # most are filed nowhere
    assert synthetic.views["v-empty"] in _ids(checks["emptyViews"])
    assert synthetic.views["v-overview"] not in _ids(checks["emptyViews"])
    assert checks["duplicateNames"]["total"] == 0
    # each list holds what its total says
    assert all(len(group["items"]) == group["total"] for group in checks.values())


def test_elements_in_no_view_are_ordered_by_name(synthetic):
    items = _quality(synthetic.client, synthetic.id, checks="elementsInNoView", limit=1000)["checks"]["elementsInNoView"]["items"]
    keys = [(i["name"] is None, (i["name"] or "").casefold(), i["id"]) for i in items]
    assert keys == sorted(keys)


def test_duplicate_names_within_a_type(client, model):
    mid = model["id"]
    made = {}
    for xmi, type_, name in (("a1", "ApplicationComponent", "CRM"), ("a2", "ApplicationComponent", " crm "),
                             ("a3", "ApplicationComponent", "Billing"), ("b1", "BusinessActor", "CRM"),
                             ("j1", "AndJunction", None), ("j2", "AndJunction", None)):
        made[xmi] = client.post(f"/api/v2/models/{mid}/elements",
                                json={"xmiIdentifier": xmi, "type": type_, "name": name}).json()["id"]
    groups = _quality(client, mid, checks="duplicateNames")["checks"]["duplicateNames"]
    assert groups["total"] == 1
    group = groups["items"][0]
    assert (group["type"], group["name"]) == ("ApplicationComponent", "CRM")
    assert {e["id"] for e in group["elements"]} == {made["a1"], made["a2"]}  # not the actor, not the junctions


def test_empty_labels(client, model):
    mid = model["id"]
    view = _view(client, mid)
    target = client.post(f"/api/v2/models/{mid}/views", json={"xmiIdentifier": "v-target", "name": "Target"}).json()
    nodes = f"/api/v2/models/{mid}/views/{view['id']}/nodes"
    base = {"type": "Label", "x": 0, "y": 0, "w": 10, "h": 10}
    blank = client.post(nodes, json={**base, "xmiIdentifier": "l-blank"}).json()
    client.post(nodes, json={**base, "xmiIdentifier": "l-text", "label": "A note"})
    link = client.post(nodes, json={**base, "xmiIdentifier": "l-link", "viewRefId": target["id"]}).json()
    labels = _quality(client, mid, checks="emptyLabels")["checks"]["emptyLabels"]
    assert [x["nodeId"] for x in labels["items"]] == [blank["id"]]
    assert labels["items"][0]["view"] == {"id": view["id"], "name": "Main View"}
    # the link's view is deleted: the link becomes an empty label
    assert client.delete(f"/api/v2/models/{mid}/views/{target['id']}").status_code == 204
    labels = _quality(client, mid, checks="emptyLabels")["checks"]["emptyLabels"]
    assert {x["nodeId"] for x in labels["items"]} == {blank["id"], link["id"]}


def test_checks_paging_and_errors(synthetic):
    client, mid = synthetic.client, synthetic.id
    some = _quality(client, mid, checks="unfiledRelationships,emptyViews", limit=2, offset=1)["checks"]
    assert list(some) == ["unfiledRelationships", "emptyViews"]
    assert len(some["unfiledRelationships"]["items"]) == 2 and some["unfiledRelationships"]["offset"] == 1
    resp = client.get(f"/api/v2/models/{mid}/analysis/quality", params={"checks": "nonsense"})
    assert resp.status_code == 422
    assert client.get("/api/v2/models/999999/analysis/quality").status_code == 404


def test_etag(synthetic):
    client, url = synthetic.client, f"/api/v2/models/{synthetic.id}/analysis/quality"
    first = client.get(url)
    assert client.get(url, headers={"If-None-Match": first.headers["ETag"]}).status_code == 304
    client.post(f"/api/v2/models/{synthetic.id}/elements", json={"xmiIdentifier": "new-1", "type": "Node", "name": "N"})
    assert client.get(url, headers={"If-None-Match": first.headers["ETag"]}).status_code == 200


# ---------------------------------------------------------------- HLP-11: matrix


def _matrix(s, body, **headers):
    resp = s.client.post(f"{s.base}/graph/matrix", json=body, headers=headers)
    assert resp.status_code == 200, resp.text
    return resp


def _cells(answer):
    """{(row name, column name): count}"""
    names = {e["id"]: e["name"] for e in answer["rows"] + answer["columns"]}
    return {(names[c["row"]], names[c["column"]]): c["count"] for c in answer["cells"]}


def test_matrix_direct(synthetic):
    m = _matrix(synthetic, {"rows": {"elementType": "ApplicationComponent"}, "columns": {"elementType": "BusinessProcess"},
                            "via": {"types": ["Serving"], "direction": "out"}}).json()
    assert _cells(m) == {("Web Shop", "Create Order"): 1}
    assert [r["name"] for r in m["rows"]] == ["Web Shop"] and m["totals"] == {"rows": 1, "columns": 1, "cells": 1, "paths": 1}
    path = m["cells"][0]["paths"][0]
    assert path == {"relationshipIds": [synthetic.relationships["r-serv-shop-order"]], "intermediateIds": []}
    assert m["truncated"] is False


def test_matrix_path_pattern(synthetic):
    body = {"rows": {"elementIds": [synthetic.elements["app-erp"]]}, "columns": {"elementType": "ApplicationComponent"},
            "via": {"path": [{"types": ["Realization"], "direction": "out"}, {"types": ["Serving"], "direction": "out"}]}}
    m = _matrix(synthetic, body).json()
    assert _cells(m) == {("ERP", "Web Shop"): 1}
    assert m["cells"][0]["paths"][0] == {
        "relationshipIds": [synthetic.relationships["r-real-erp-api"], synthetic.relationships["r-serv-api-shop"]],
        "intermediateIds": [synthetic.elements["svc-order-api"]],
    }
    body["via"]["intermediateTypes"] = [["ApplicationService"]]
    assert _cells(_matrix(synthetic, body).json()) == {("ERP", "Web Shop"): 1}
    body["via"]["intermediateTypes"] = [["DataObject"]]
    assert _matrix(synthetic, body).json()["cells"] == []


def test_matrix_junctions_give_a_cell_per_column(synthetic):
    m = _matrix(synthetic, {"rows": {"elementIds": [synthetic.elements["proc-order"]]},
                            "columns": {"elementType": "BusinessProcess"},
                            "via": {"types": ["Triggering"], "direction": "out"}}).json()
    assert _cells(m) == {("Create Order", "Účtování objednávky"): 1, ("Create Order", "Ship Order"): 1}
    ship = next(c for c in m["cells"] if c["column"] == synthetic.elements["proc-ship"])
    assert len(ship["paths"][0]["relationshipIds"]) == 3  # through the And and the Or junction
    assert ship["paths"][0]["intermediateIds"] == []        # junctions are not intermediates


def test_matrix_relationship_on_a_relationship(synthetic):
    m = _matrix(synthetic, {"rows": {"elementType": "Requirement"}, "columns": {"elementType": "ApplicationComponent"},
                            "via": {"types": ["Association"], "direction": "out"}}).json()
    assert _cells(m) == {("Traceable orders", "Web Shop"): 1, ("Traceable orders", "Kafka"): 1}


def test_matrix_paths_never_repeat_an_element(synthetic):
    erp = synthetic.elements["app-erp"]
    m = _matrix(synthetic, {"rows": {"elementIds": [erp]}, "columns": {"elementIds": [erp]},
                            "via": {"path": [{"direction": "any"}, {"direction": "any"}]}}).json()
    assert m["cells"] == []


def test_matrix_options(synthetic):
    body = {"rows": {"elementType": "ApplicationComponent"}, "columns": {"elementType": "BusinessProcess"},
            "via": {"types": ["Serving"], "direction": "out"}}
    full = _matrix(synthetic, {**body, "includeEmpty": True, "details": False}).json()
    assert full["totals"]["rows"] == 9 and full["totals"]["columns"] == 3
    assert "paths" not in full["cells"][0]
    assert _matrix(synthetic, {**body, "includeEmpty": True, "sort": "count"}).json()["rows"][0]["name"] == "Web Shop"
    resp = synthetic.client.post(f"{synthetic.base}/graph/matrix", json={"rows": {}, "columns": {"layer": "Business"}})
    assert resp.status_code == 422
    too_long = {**body, "via": {"path": [{"direction": "any"}] * 4}}
    assert synthetic.client.post(f"{synthetic.base}/graph/matrix", json=too_long).status_code == 422
    wrong = {**body, "via": {"path": [{"direction": "any"}] * 2, "intermediateTypes": []}}
    assert synthetic.client.post(f"{synthetic.base}/graph/matrix", json=wrong).status_code == 422
    missing = {**body, "rows": {"elementIds": [999999]}}
    assert synthetic.client.post(f"{synthetic.base}/graph/matrix", json=missing).status_code == 404


def test_matrix_csv(synthetic):
    body = {"rows": {"elementType": "BusinessProcess"}, "columns": {"elementType": "BusinessProcess"},
            "via": {"types": ["Triggering"], "direction": "out"}}
    grid = _matrix(synthetic, {**body, "csvDelimiter": ";"}, accept="text/csv")
    assert grid.headers["content-type"].startswith("text/csv")
    text = grid.content.decode("utf-8")
    assert text.startswith("﻿")
    lines = text.lstrip("﻿").split("\r\n")
    # by name without regard to case, by code point: "Ú" after "S"
    assert lines[0] == '"";"Ship Order";"Účtování objednávky"'
    assert lines[1] == '"Create Order";"1";"1"'
    listed = _matrix(synthetic, {**body, "csvLayout": "list", "csvLabels": "name+type"}, accept="text/csv")
    rows = listed.content.decode("utf-8").lstrip("﻿").split("\r\n")
    assert rows[0] == '"row","row type","column","column type","count","relationship types","intermediates"'
    assert rows[1].startswith('"Create Order (BusinessProcess)","BusinessProcess","Ship Order (BusinessProcess)"')
    assert len(rows) == 3
    json_counts = sum(c["count"] for c in _matrix(synthetic, body).json()["cells"])
    assert json_counts == 2


# ---------------------------------------------------------------- HLP-12: hierarchy


def _hierarchy(s, body):
    resp = s.client.post(f"{s.base}/graph/hierarchy", json=body)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _tree(nodes):
    """{name: subtree} of a hierarchy, names only."""
    return {n["name"]: _tree(n["children"]) for n in nodes}


def test_hierarchy_default_nesting(synthetic):
    h = _hierarchy(synthetic, {"roots": {"elementType": "Grouping"}})
    assert _tree(h["roots"]) == {"Core Systems": {"ERP": {"ERP Billing": {}, "ERP Stock": {}}, "Kafka": {}}}
    core = h["roots"][0]
    assert core["descendants"] == 4
    erp = core["children"][0]
    assert erp["via"] == {"relationshipId": synthetic.relationships["r-agg-grp-erp"], "type": "Aggregation"}
    assert h["otherParents"] == [] and h["truncated"] is False


def test_hierarchy_realization_in(synthetic):
    h = _hierarchy(synthetic, {"roots": {"elementType": "Capability"},
                               "nesting": [{"type": "Realization", "direction": "in"}]})
    assert _tree(h["roots"]) == {"Order Handling": {"Create Order": {}}}


def test_hierarchy_top_level_only(synthetic):
    roots = {"elementType": "ApplicationComponent"}
    top = _tree(_hierarchy(synthetic, {"roots": roots})["roots"])
    assert top["ERP"] == {"ERP Billing": {}, "ERP Stock": {}}
    assert "ERP Billing" not in top and "ERP Stock" not in top
    every = _tree(_hierarchy(synthetic, {"roots": roots, "topLevelOnly": False})["roots"])
    assert "ERP Billing" in every


def test_hierarchy_max_depth_and_more(synthetic):
    h = _hierarchy(synthetic, {"roots": {"elementType": "Grouping"}, "maxDepth": 1})
    erp = next(c for c in h["roots"][0]["children"] if c["name"] == "ERP")
    assert erp["children"] == [] and erp["more"] is True and h["truncated"] is True


def test_hierarchy_properties_and_lang(synthetic):
    body = {"roots": {"elementType": "BusinessProcess"}, "nesting": [{"type": "Composition"}], "properties": ["owner"]}
    h = _hierarchy(synthetic, body)
    props = {n["name"]: n["properties"] for n in h["roots"]}
    assert props["Create Order"] == {"owner": "Sales"} and props["Ship Order"] == {}
    assert props["Účtování objednávky"] == {"owner": "Finance"}       # no lang asked: the first value
    assert h["propertyValues"] == {"owner": ["Finance", "Sales"]}
    cs = {n["name"]: n["properties"] for n in _hierarchy(synthetic, {**body, "lang": "cs"})["roots"]}
    assert cs["Účtování objednávky"] == {"owner": "Finance CZ"}


def test_hierarchy_cycles_and_shared_children(client, model):
    mid = model["id"]
    ids = {}
    for name in ("A", "B", "C", "D"):
        ids[name] = client.post(f"/api/v2/models/{mid}/elements",
                                json={"xmiIdentifier": f"e-{name}", "type": "Capability", "name": name}).json()["id"]

    def rel(xmi, source, target):
        return client.post(f"/api/v2/models/{mid}/relationships", json={
            "xmiIdentifier": xmi, "type": "Composition", "sourceElementId": ids[source], "targetElementId": ids[target],
        }).json()["id"]
    rel("r1", "A", "B")
    rel("r2", "B", "A")      # a cycle
    rel("r3", "A", "C")
    shared = rel("r4", "D", "C")  # C has two parents
    h = client.post(f"/api/v2/models/{mid}/graph/hierarchy",
                    json={"roots": {"elementIds": [ids["A"], ids["D"]]}, "topLevelOnly": False}).json()
    assert _tree(h["roots"]) == {"A": {"B": {}, "C": {}}, "D": {}}
    others = {(o["id"], o["parentId"]) for o in h["otherParents"]}
    assert (ids["C"], ids["D"]) in others and (ids["A"], ids["B"]) in others
    assert any(o["relationshipId"] == shared for o in h["otherParents"])
