"""
HLP-6, HLP-7 and HLP-9: degree on elements, the folder and view helpers, the
property index and the property filters on lists.

Folders of the synthetic model (tests/fixtures/build_synthetic_model.py):

    Strategy and Motivation   3 elements
    Business                  7 elements, and "Junctions" with 2
    Application               7 elements, and "ERP domain" with 3
    Technology                4 elements
    Other                     3 elements
    Relations                 "Flows" with 3 relationships
    Views                     the view Technology; "Overviews" with Overview;
                              "Details" with "Process", which holds Order Process
    Archive                   empty

app-orphan and the view "Empty View" are filed nowhere.
"""

import pytest

from .conftest import writable
from .test_parity_fixture import PARITY


def _tree(model, **params):
    return model.client.get(f"{model.base}/organizations", params=params).json()


def _folders(nodes, path=()):
    """(path of labels, node) for every folder of a tree."""
    for node in nodes:
        if any(node[k] is not None for k in ("refElementId", "refRelationshipId", "refViewId")):
            continue
        here = (*path, node["label"])
        yield here, node
        yield from _folders(node["children"], here)


def _folder(model, *path):
    return next(node for p, node in _folders(_tree(model)) if p == path)


# ---------------------------------------------------------------- HLP-7: counts in the tree

def test_counts_in_the_tree(synthetic):
    counts = {"/".join(path): node["counts"] for path, node in _folders(_tree(synthetic, counts=True))}
    assert counts == {
        "Strategy and Motivation": {"elements": 3, "relationships": 0, "views": 0, "folders": 0},
        "Business": {"elements": 9, "relationships": 0, "views": 0, "folders": 1},
        "Business/Junctions": {"elements": 2, "relationships": 0, "views": 0, "folders": 0},
        "Application": {"elements": 10, "relationships": 0, "views": 0, "folders": 1},
        "Application/ERP domain": {"elements": 3, "relationships": 0, "views": 0, "folders": 0},
        "Technology": {"elements": 4, "relationships": 0, "views": 0, "folders": 0},
        "Other": {"elements": 3, "relationships": 0, "views": 0, "folders": 0},
        "Relations": {"elements": 0, "relationships": 3, "views": 0, "folders": 1},
        "Relations/Flows": {"elements": 0, "relationships": 3, "views": 0, "folders": 0},
        "Views": {"elements": 0, "relationships": 0, "views": 3, "folders": 3},
        "Views/Overviews": {"elements": 0, "relationships": 0, "views": 1, "folders": 0},
        "Views/Details": {"elements": 0, "relationships": 0, "views": 1, "folders": 1},
        "Views/Details/Process": {"elements": 0, "relationships": 0, "views": 1, "folders": 0},
        "Archive": {"elements": 0, "relationships": 0, "views": 0, "folders": 0},
    }


def test_counts_agree_with_the_browser(synthetic):
    """
    The browser copy takes a folder item that references a view for a
    folder (finding F12), so its folder count is ours plus our view count.
    """
    ours = {path: node["counts"] for path, node in _folders(_tree(synthetic, counts=True))}
    theirs = {tuple(f["path"]): f["counts"] for f in PARITY["folders"] if f["path"][-1] is not None}
    assert set(ours) == set(theirs)
    for path, counts in ours.items():
        assert counts["elements"] == theirs[path]["elements"], path
        assert counts["relationships"] == theirs[path]["relationships"], path
        assert counts["folders"] + counts["views"] == theirs[path]["folders"], path


def test_counts_are_added_only_on_request_and_only_to_folders(synthetic):
    plain = _tree(synthetic)
    assert all("counts" not in node for _, node in _folders(plain))
    with_counts = _tree(synthetic, counts=True)
    business = next(node for node in with_counts if node["label"] == "Business")
    leaf = next(child for child in business["children"] if child["refElementId"] is not None)
    assert "counts" not in leaf
    # Without the counts, the two trees are the same.
    def strip(nodes):
        return [{**{k: v for k, v in n.items() if k != "counts"}, "children": strip(n["children"])} for n in nodes]
    assert strip(with_counts) == plain


# ---------------------------------------------------------------- HLP-7: contents

def _contents(model, folder, **params):
    resp = model.client.get(f"{model.base}/organizations/{folder['id']}/contents", params=params)
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_contents_of_a_folder_with_subfolders(synthetic):
    application = _folder(synthetic, "Application")
    body = _contents(synthetic, application)
    assert set(body) == {"elements", "relationships", "views"}
    assert body["elements"]["total"] == 10
    # Summaries, ordered by name without regard to case.
    assert [e["name"] for e in body["elements"]["items"]] == [
        "Discount 50% Engine", "ERP", "ERP Billing", "ERP Stock", "Kafka", "Kafka Connect",
        "legacy_batch", "Order API", "Order Record", "Web Shop",
    ]
    assert body["elements"]["items"][0] == {
        "id": synthetic.elements["app-discount"], "xmiIdentifier": "app-discount",
        "type": "ApplicationComponent", "name": "Discount 50% Engine",
    }
    assert body["relationships"] == {"items": [], "total": 0, "limit": 100, "offset": 0}

    direct = _contents(synthetic, application, recursive="false")
    assert direct["elements"]["total"] == 7
    assert "ERP" not in [e["name"] for e in direct["elements"]["items"]]


def test_contents_agree_with_the_browser(synthetic):
    for folder in PARITY["folders"]:
        if folder["path"][-1] is None:
            continue   # a view item the browser copy takes for a folder (finding F12)
        node = _folder(synthetic, *folder["path"])
        deep = _contents(synthetic, node, kinds="elements")["elements"]["items"]
        flat = _contents(synthetic, node, kinds="elements", recursive="false")["elements"]["items"]
        assert sorted(e["xmiIdentifier"] for e in deep) == folder["elementsRecursive"], folder["path"]
        assert sorted(e["xmiIdentifier"] for e in flat) == folder["elements"], folder["path"]


def test_contents_with_relationships_and_views(synthetic):
    flows = _contents(synthetic, _folder(synthetic, "Relations"))["relationships"]
    assert flows["total"] == 3
    # Ordered by name; the two flows share one, so their ids decide.
    assert [r["xmiIdentifier"] for r in flows["items"]] == ["r-flow-shop-kafka", "r-flow-kafka-erp", "r-assoc-req-flow"]
    assert flows["items"][2]["targetRelationshipId"] == synthetic.relationships["r-flow-shop-kafka"]

    views = _contents(synthetic, _folder(synthetic, "Views"), kinds="views")
    assert set(views) == {"views"}
    assert [v["name"] for v in views["views"]["items"]] == ["Order Process", "Overview", "Technology"]
    assert views["views"]["items"][0] == {
        "id": synthetic.views["v-order"], "xmiIdentifier": "v-order", "name": "Order Process",
        "type": "Diagram", "viewpoint": "Business Process Cooperation",
    }
    direct = _contents(synthetic, _folder(synthetic, "Views"), kinds="views", recursive="false")
    assert [v["name"] for v in direct["views"]["items"]] == ["Technology"]
    assert _contents(synthetic, _folder(synthetic, "Archive"))["elements"]["total"] == 0


def test_contents_are_paged_per_kind(synthetic):
    application = _folder(synthetic, "Application")
    page = _contents(synthetic, application, limit=3, offset=3)
    assert page["elements"]["total"] == 10
    assert [e["name"] for e in page["elements"]["items"]] == ["ERP Stock", "Kafka", "Kafka Connect"]
    assert (page["elements"]["limit"], page["elements"]["offset"]) == (3, 3)


def test_an_item_filed_twice_is_listed_once(synthetic):
    application = _folder(synthetic, "Application")
    resp = synthetic.client.post(f"{synthetic.base}/organizations", json={
        "parentId": application["id"], "refElementId": synthetic.elements["app-erp"]})
    assert resp.status_code == 201, resp.text
    assert _contents(synthetic, application)["elements"]["total"] == 10


def test_contents_errors(synthetic, model):
    base = synthetic.base
    assert synthetic.client.get(f"{base}/organizations/999999/contents").status_code == 404
    application = _folder(synthetic, "Application")
    other = synthetic.client.get(f"/api/v2/models/{model['id']}/organizations/{application['id']}/contents")
    assert other.status_code == 404
    leaf = next(c for c in application["children"] if c["refElementId"] is not None)
    not_a_folder = synthetic.client.get(f"{base}/organizations/{leaf['id']}/contents")
    assert not_a_folder.status_code == 400 and "not a folder" in not_a_folder.json()["message"]
    bad_kind = synthetic.client.get(f"{base}/organizations/{application['id']}/contents", params={"kinds": "nodes"})
    assert bad_kind.status_code == 422


# ---------------------------------------------------------------- HLP-7: folder path

def test_folder_path_of_an_element(synthetic):
    erp_domain = _folder(synthetic, "Application", "ERP domain")
    application = _folder(synthetic, "Application")
    path = synthetic.client.get(f"{synthetic.base}/elements/{synthetic.elements['app-erp']}/folder").json()
    assert path == [{"id": application["id"], "label": "Application"}, {"id": erp_domain["id"], "label": "ERP domain"}]


def test_folder_paths_agree_with_the_browser(synthetic):
    for xmi, expected in PARITY["folderOfElement"].items():
        path = synthetic.client.get(f"{synthetic.base}/elements/{synthetic.elements[xmi]}/folder").json()
        assert [f["label"] for f in path] == (expected or []), xmi


def test_folder_path_of_a_relationship_and_of_a_view(synthetic):
    base = synthetic.base
    flow = synthetic.client.get(f"{base}/relationships/{synthetic.relationships['r-flow-kafka-erp']}/folder").json()
    assert [f["label"] for f in flow] == ["Relations", "Flows"]
    order = synthetic.client.get(f"{base}/views/{synthetic.views['v-order']}/folder").json()
    assert [f["label"] for f in order] == ["Views", "Details", "Process"]
    tech = synthetic.client.get(f"{base}/views/{synthetic.views['v-tech']}/folder").json()
    assert [f["label"] for f in tech] == ["Views"]


def test_items_filed_nowhere_have_an_empty_path(synthetic):
    base = synthetic.base
    assert synthetic.client.get(f"{base}/elements/{synthetic.elements['app-orphan']}/folder").json() == []
    assert synthetic.client.get(f"{base}/views/{synthetic.views['v-empty']}/folder").json() == []
    assert synthetic.client.get(f"{base}/relationships/{synthetic.relationships['r-assoc-wp-erp']}/folder").json() == []
    for kind in ("elements", "relationships", "views"):
        assert synthetic.client.get(f"{base}/{kind}/999999/folder").status_code == 404


# ---------------------------------------------------------------- every folder path of an item

def _paths(model, kind, item_id):
    resp = model.client.get(f"{model.base}/{kind}/{item_id}/folders")
    assert resp.status_code == 200, resp.text
    return [[folder["label"] for folder in path] for path in resp.json()]


def test_every_folder_path_of_items_filed_once(synthetic):
    assert _paths(synthetic, "elements", synthetic.elements["app-erp"]) == [["Application", "ERP domain"]]
    assert _paths(synthetic, "relationships", synthetic.relationships["r-flow-kafka-erp"]) == [["Relations", "Flows"]]
    assert _paths(synthetic, "views", synthetic.views["v-order"]) == [["Views", "Details", "Process"]]
    # Filed nowhere: no path at all.
    assert _paths(synthetic, "elements", synthetic.elements["app-orphan"]) == []
    assert _paths(synthetic, "views", synthetic.views["v-empty"]) == []


def test_element_filed_in_two_folders(synthetic):
    """ERP is in Application/ERP domain; file it in Archive as well."""
    erp = synthetic.elements["app-erp"]
    archive = _folder(synthetic, "Archive")
    created = synthetic.client.post(f"{synthetic.base}/organizations", json={"parentId": archive["id"], "refElementId": erp})
    assert created.status_code == 201, created.text

    paths = synthetic.client.get(f"{synthetic.base}/elements/{erp}/folders").json()
    assert [[f["label"] for f in path] for path in paths] == [["Application", "ERP domain"], ["Archive"]]
    assert paths[1] == [{"id": archive["id"], "label": "Archive"}]
    # The single path is the first of them.
    assert synthetic.client.get(f"{synthetic.base}/elements/{erp}/folder").json() == paths[0]


def test_item_filed_twice_in_one_folder_has_one_path(synthetic):
    erp = synthetic.elements["app-erp"]
    domain = _folder(synthetic, "Application", "ERP domain")
    synthetic.client.post(f"{synthetic.base}/organizations", json={"parentId": domain["id"], "refElementId": erp})
    assert _paths(synthetic, "elements", erp) == [["Application", "ERP domain"]]


def test_item_filed_at_the_top_level_has_an_empty_path(synthetic):
    """Filed, but in no folder: one path, with no folders in it. Filed nowhere would be no path."""
    orphan = synthetic.elements["app-orphan"]
    synthetic.client.post(f"{synthetic.base}/organizations", json={"refElementId": orphan})
    assert _paths(synthetic, "elements", orphan) == [[]]
    assert synthetic.client.get(f"{synthetic.base}/elements/{orphan}/folder").json() == []


def test_element_filed_in_two_organizations_blocks(client):
    """
    A file with two <organizations> blocks that both file the same element:
    the import merges the blocks, and the element has two paths.
    """
    xml = b"""<?xml version="1.0" encoding="UTF-8"?>
<model xmlns="http://www.opengroup.org/xsd/archimate/3.0/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
       identifier="two-trees">
  <name xml:lang="en">Two trees</name>
  <elements>
    <element identifier="e1" xsi:type="ApplicationComponent"><name xml:lang="en">Billing</name></element>
  </elements>
  <organizations>
    <item><label xml:lang="en">By layer</label><item identifierRef="e1"/></item>
  </organizations>
  <organizations>
    <item><label xml:lang="en">By owner</label>
      <item><label xml:lang="en">Finance</label><item identifierRef="e1"/></item>
    </item>
  </organizations>
</model>"""
    imported = client.post("/api/v2/models/import", files={"file": ("two.xml", xml, "application/xml")})
    assert imported.status_code == 201, imported.text
    assert imported.json()["warnings"] == []
    base = f"/api/v2/models/{imported.json()['model']['id']}"
    element = client.get(f"{base}/elements").json()["items"][0]["id"]
    paths = client.get(f"{base}/elements/{element}/folders").json()
    assert [[f["label"] for f in path] for path in paths] == [["By layer"], ["By owner", "Finance"]]


def test_folder_paths_errors_and_etag(synthetic, model):
    base = synthetic.base
    for kind in ("elements", "relationships", "views"):
        assert synthetic.client.get(f"{base}/{kind}/999999/folders").status_code == 404
    other = synthetic.client.get(f"/api/v2/models/{model['id']}/elements/{synthetic.elements['app-erp']}/folders")
    assert other.status_code == 404

    url = f"{base}/elements/{synthetic.elements['app-erp']}/folders"
    etag = synthetic.client.get(url).headers["etag"]
    assert synthetic.client.get(url, headers={"If-None-Match": etag}).status_code == 304
    assert etag != synthetic.client.get(url[:-1]).headers["etag"]


# ---------------------------------------------------------------- HLP-7: elements of a view

def test_elements_of_a_view(synthetic):
    """Overview draws 8 elements; its label n-ov-note names ERP, which is drawn as well."""
    body = synthetic.client.get(f"{synthetic.base}/views/{synthetic.views['v-overview']}/elements").json()
    assert (body["total"], body["limit"], body["offset"]) == (8, 100, 0)
    assert [e["name"] for e in body["items"]] == [
        "ERP", "ERP Billing", "ERP Stock", "Fast Delivery", "Kafka", "Kafka Connect", "Traceable orders", "Web Shop",
    ]
    assert set(body["items"][0]) == {"id", "xmiIdentifier", "type", "name"}


def test_elements_of_a_view_with_positions(synthetic):
    """app-shop is drawn twice in Order Process; the first node gives the position."""
    order = synthetic.views["v-order"]
    body = synthetic.client.get(f"{synthetic.base}/views/{order}/elements", params={"positions": "true"}).json()
    assert body["total"] == 8
    shop = next(e for e in body["items"] if e["xmiIdentifier"] == "app-shop")
    assert shop["position"] == {"nodeId": synthetic.node_ids("v-order")["n-or-shop"], "x": 20, "y": 240, "w": 120, "h": 55}
    junction = next(e for e in body["items"] if e["xmiIdentifier"] == "junc-and")
    assert (junction["position"]["w"], junction["position"]["h"]) == (15, 15)
    # Elements without a name come last.
    assert [e["name"] for e in body["items"]][-2:] == [None, None]


def test_element_named_only_by_a_label_is_an_element_of_the_view(synthetic):
    tech = synthetic.views["v-tech"]
    with writable(tech):
        synthetic.client.post(f"{synthetic.base}/views/{tech}/nodes", json={
            "xmiIdentifier": "n-extra", "type": "Label", "x": 1, "y": 2, "w": 3, "h": 4,
            "label": "see Kafka", "conceptRefElementId": synthetic.elements["app-kafka"]})
    body = synthetic.client.get(f"{synthetic.base}/views/{tech}/elements", params={"positions": "true"}).json()
    assert body["total"] == 6
    kafka = next(e for e in body["items"] if e["xmiIdentifier"] == "app-kafka")
    assert (kafka["position"]["x"], kafka["position"]["y"]) == (1, 2)


def test_elements_of_a_view_paging_and_errors(synthetic):
    base = synthetic.base
    page = synthetic.client.get(f"{base}/views/{synthetic.views['v-overview']}/elements", params={"limit": 2, "offset": 6}).json()
    assert page["total"] == 8 and [e["name"] for e in page["items"]] == ["Traceable orders", "Web Shop"]
    empty = synthetic.client.get(f"{base}/views/{synthetic.views['v-empty']}/elements").json()
    assert empty == {"items": [], "total": 0, "limit": 100, "offset": 0}
    assert synthetic.client.get(f"{base}/views/999999/elements").status_code == 404


# ---------------------------------------------------------------- HLP-6: degree

def test_degree_on_an_element(synthetic):
    base = synthetic.base
    erp = synthetic.client.get(f"{base}/elements/{synthetic.elements['app-erp']}", params={"include": "degree"}).json()
    assert erp["degree"] == {"outgoing": 4, "incoming": 6}
    assert "degree" not in synthetic.client.get(f"{base}/elements/{synthetic.elements['app-erp']}").json()
    orphan = synthetic.client.get(f"{base}/elements/{synthetic.elements['app-orphan']}", params={"include": "degree"}).json()
    assert orphan["degree"] == {"outgoing": 0, "incoming": 0}


def test_degree_counts_a_relationship_that_ends_on_a_relationship_for_its_element_end(synthetic):
    """req-trace is the source of r-assoc-req-flow (which targets a relationship) and of r-infl-req-goal."""
    req = synthetic.client.get(
        f"{synthetic.base}/elements/{synthetic.elements['req-trace']}", params={"include": "degree"}
    ).json()
    assert req["degree"] == {"outgoing": 2, "incoming": 0}


def test_degree_on_the_list_and_in_the_search(synthetic):
    page = synthetic.client.get(f"{synthetic.base}/elements", params={"include": "degree", "limit": 1000}).json()
    assert page["total"] == 30 and all("degree" in e for e in page["items"])
    assert "properties" in page["items"][0]
    # Every relationship has its source and its target on an element, except
    # the two that target a relationship: 31 outgoing ends, 29 incoming.
    assert sum(e["degree"]["outgoing"] for e in page["items"]) == 31
    assert sum(e["degree"]["incoming"] for e in page["items"]) == 29
    assert all("degree" not in e for e in synthetic.client.get(f"{synthetic.base}/elements").json()["items"])

    found = synthetic.client.get(f"{synthetic.base}/search", params={"q": "kafka", "include": "degree"}).json()
    # Kafka: flows to the ERP; the shop flows in, Kafka Connect specialises it, Core Systems aggregates it.
    assert found["elements"]["items"][0]["degree"] == {"outgoing": 1, "incoming": 3}

    bad = synthetic.client.get(f"{synthetic.base}/elements", params={"include": "weight"})
    assert bad.status_code == 422


# ---------------------------------------------------------------- HLP-9: property index

def _index(model, **params):
    resp = model.client.get(f"{model.base}/properties/index", params=params)
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_property_index_of_elements(synthetic):
    index = _index(synthetic)
    assert [(p["name"], p["dataType"], p["count"], p["distinctValues"], p["langs"]) for p in index] == [
        ("Cost", "number", 4, 4, []),
        ("Go-live", "date", 1, 1, []),
        ("Owner", "string", 7, 4, ["cs", "en"]),
    ]
    owner = index[2]
    # Most frequent first, then by value; "Finance" and "finance" are two values.
    assert owner["values"] == [
        {"value": "Finance", "count": 3}, {"value": "Sales", "count": 2},
        {"value": "Finance CZ", "count": 1}, {"value": "finance", "count": 1},
    ]
    assert isinstance(owner["definitionId"], int)


def test_property_index_agrees_with_the_browser(synthetic):
    index = {p["name"]: p for p in _index(synthetic, maxValues=1000)}
    assert set(index) == set(PARITY["propertyIndex"])
    for name, theirs in PARITY["propertyIndex"].items():
        ours = index[name]
        assert ours["count"] == theirs["count"], name
        assert sorted(v["value"] for v in ours["values"]) == theirs["values"], name
        assert ours["langs"] == theirs["langs"], name


def test_property_index_of_other_owners(synthetic):
    assert [(p["name"], p["count"]) for p in _index(synthetic, owner="relationship")] == [("Owner", 1)]
    views = _index(synthetic, owner="view")
    assert [(p["name"], p["count"], p["distinctValues"]) for p in views] == [("Owner", 2, 2)]
    assert [p["values"] for p in _index(synthetic, owner="model")] == [[{"value": "Architecture team", "count": 1}]]


def test_property_index_value_limit_and_errors(synthetic, model):
    limited = _index(synthetic, maxValues=1)
    assert [len(p["values"]) for p in limited] == [1, 1, 1]
    assert limited[2]["values"] == [{"value": "Finance", "count": 3}] and limited[2]["distinctValues"] == 4
    assert all(p["values"] == [] for p in _index(synthetic, maxValues=0))
    assert synthetic.client.get(f"/api/v2/models/{model['id']}/properties/index").json() == []

    url = f"{synthetic.base}/properties/index"
    assert synthetic.client.get(url, params={"owner": "node"}).status_code == 422
    assert synthetic.client.get(url, params={"maxValues": 1001}).status_code == 422
    assert synthetic.client.get("/api/v2/models/999999/properties/index").status_code == 404


def test_property_values_are_still_reachable_by_id(synthetic):
    """`…/properties/index` must not hide `…/properties/{id}`."""
    value = synthetic.client.get(f"{synthetic.base}/properties").json()["items"][0]
    assert synthetic.client.get(f"{synthetic.base}/properties/{value['id']}").json()["value"] == "Architecture team"


# ---------------------------------------------------------------- HLP-9: property filters on lists

def _elements(model, **params):
    resp = model.client.get(f"{model.base}/elements", params=params)
    assert resp.status_code == 200, resp.text
    # The two junctions have no name.
    return sorted(e["name"] or "" for e in resp.json()["items"])


def test_filter_by_having_a_property(synthetic):
    assert _elements(synthetic, property="Go-live") == ["ERP"]
    assert _elements(synthetic, property="cost") == ["ERP", "Kafka", "Web Shop", "legacy_batch"]
    assert _elements(synthetic, property="Cost", propertyOp="exists") == ["ERP", "Kafka", "Web Shop", "legacy_batch"]
    assert _elements(synthetic, property="No such property") == []


def test_filter_by_equal_and_contained_value(synthetic):
    assert _elements(synthetic, property="Owner", propertyValue="finance") == [
        "ERP", "ERP Billing", "Kafka", "Účtování objednávky",
    ]
    assert _elements(synthetic, property="Owner", propertyValue="SALES", propertyOp="eq") == ["Create Order", "Web Shop"]
    assert _elements(synthetic, property="Owner", propertyValue="cz", propertyOp="contains") == ["Účtování objednávky"]
    assert _elements(synthetic, property="Owner", propertyValue="%", propertyOp="contains") == []


def test_filter_by_not_having_a_property(synthetic):
    """Six elements have an Owner; the other 24 do not."""
    without = _elements(synthetic, property="Owner", propertyOp="missing", limit=1000)
    assert len(without) == 24
    assert "Unused Component" in without and "ERP" not in without
    have = _elements(synthetic, property="Owner", propertyOp="exists")
    assert len(have) == 6 and not set(have) & set(without)
    assert len(_elements(synthetic, property="No such property", propertyOp="missing", limit=1000)) == 30


def test_filter_by_a_value_that_is_not_equal(synthetic):
    """
    `ne` is the opposite of `eq`: of the nine application components, ERP,
    ERP Billing and Kafka have the Owner "finance" (in any case); the other
    six have another Owner or none.
    """
    components = {"type": "ApplicationComponent"}
    assert _elements(synthetic, property="Owner", propertyValue="finance", propertyOp="ne", **components) == [
        "Discount 50% Engine", "ERP Stock", "Kafka Connect", "Unused Component", "Web Shop", "legacy_batch",
    ]
    assert _elements(synthetic, property="Owner", propertyValue="finance", **components) == ["ERP", "ERP Billing", "Kafka"]
    # Účtování objednávky has two values, "Finance" and "Finance CZ": one equals, so `ne` is false ...
    processes = {"type": "BusinessProcess"}
    assert _elements(synthetic, property="Owner", propertyValue="finance", propertyOp="ne", **processes) == [
        "Create Order", "Ship Order",
    ]
    # ... and neither equals "sales", so `ne` is true.
    assert "Účtování objednávky" in _elements(
        synthetic, property="Owner", propertyValue="sales", propertyOp="ne", **processes
    )


def test_the_browsers_five_filter_operations_are_available(synthetic):
    """is set, is not set, equals, contains, does not equal (FILTER_OPS in the browser's js/properties.js)."""
    for op, value in (("exists", None), ("missing", None), ("eq", "x"), ("contains", "x"), ("ne", "x")):
        params = {"property": "Owner", "propertyOp": op, **({"propertyValue": value} if value else {})}
        assert synthetic.client.get(f"{synthetic.base}/elements", params=params).status_code == 200, op
        assert synthetic.client.get(f"{synthetic.base}/relationships", params=params).status_code == 200, op


def test_numbers_are_compared_as_numbers(synthetic):
    """Cost: 300, 1200, 90.5 and "n/a". As text, "1200" < "300" < "90.5"."""
    assert _elements(synthetic, property="Cost", propertyValue="100", propertyOp="gt") == ["ERP", "Web Shop"]
    assert _elements(synthetic, property="Cost", propertyValue="100", propertyOp="lt") == ["Kafka"]
    assert _elements(synthetic, property="Cost", propertyValue="90.5", propertyOp="gt") == ["ERP", "Web Shop"]
    assert _elements(synthetic, property="Cost", propertyValue="1200", propertyOp="gt") == []
    # "n/a" is not a number: it matches neither comparison.
    assert _elements(synthetic, property="Cost", propertyValue="-1", propertyOp="gt") == ["ERP", "Kafka", "Web Shop"]
    # A value to compare with that is not a number matches nothing.
    assert _elements(synthetic, property="Cost", propertyValue="cheap", propertyOp="gt") == []


def test_dates_are_compared_as_text(synthetic):
    assert _elements(synthetic, property="Go-live", propertyValue="2021-01-01", propertyOp="gt") == ["ERP"]
    assert _elements(synthetic, property="Go-live", propertyValue="2021-03-01", propertyOp="gt") == []
    assert _elements(synthetic, property="Go-live", propertyValue="2022", propertyOp="lt") == ["ERP"]


def test_property_filter_combines_with_other_filters(synthetic):
    assert _elements(synthetic, property="Owner", propertyValue="finance", type="BusinessProcess") == ["Účtování objednávky"]
    page = synthetic.client.get(
        f"{synthetic.base}/elements", params={"property": "Owner", "limit": 2, "offset": 4}
    ).json()
    assert page["total"] == 6 and len(page["items"]) == 2


def test_property_filter_on_relationships(synthetic):
    def found(**params):
        body = synthetic.client.get(f"{synthetic.base}/relationships", params=params).json()
        return [r["xmiIdentifier"] for r in body["items"]]

    assert found(property="Owner") == ["r-flow-shop-kafka"]
    assert found(property="Owner", propertyValue="integration") == ["r-flow-shop-kafka"]
    assert found(property="Owner", propertyValue="finance") == []
    assert found(property="Owner", type="Serving") == []
    # 31 relationships; one has an Owner, "Integration".
    assert len(found(property="Owner", propertyOp="missing", limit=1000)) == 30
    assert len(found(property="Owner", propertyValue="integration", propertyOp="ne", limit=1000)) == 30
    assert len(found(property="Owner", propertyValue="finance", propertyOp="ne", limit=1000)) == 31


@pytest.mark.parametrize(
    "params",
    [
        {"propertyValue": "x"},
        {"propertyOp": "exists"},
        {"property": "Owner", "propertyOp": "like", "propertyValue": "x"},
        {"property": "Owner", "propertyOp": "contains"},
        {"property": "Owner", "propertyOp": "ne"},
        {"property": "Cost", "propertyOp": "gt"},
    ],
)
def test_invalid_property_filters(synthetic, params):
    for kind in ("elements", "relationships"):
        resp = synthetic.client.get(f"{synthetic.base}/{kind}", params=params)
        assert resp.status_code == 422, (kind, resp.text)
        assert resp.json()["code"] == "VALIDATION_ERROR"
