"""
Phase 2 of the v2 plan: what migration 0004 made possible.

* API-9   connections that end on a connection
* API-11  views in folders; BL-19 folder documentation; BL-9 several
          <organizations> blocks
* BL-3    conceptRef / xpathPart on Label nodes only
* BL-4    import warnings in the v2 response
* HLP-0   model revision and the ETag helpers

Identifiers such as "c-ov-req-flow" are those of the synthetic model; see
tests/fixtures/build_synthetic_model.py for what each one is.
"""

import inspect
import re
from types import SimpleNamespace

import pytest
from fastapi.routing import APIRoute
from lxml import etree
from starlette.requests import Request

from app.routers._utils import bump_revision, etag_for, not_modified

from ._routes import api_routes, without_version
from .conftest import FIXTURES_DIR, SYNTHETIC_WARNINGS, as_source, writable

AM = "{http://www.opengroup.org/xsd/archimate/3.0/}"


# ---------------------------------------------------------------- helpers

def import_xml(client, xml: bytes, version: str = "v2"):
    return client.post(
        f"/api/{version}/models/import", files={"file": ("model.xml", xml, "application/xml")}
    )


def by_xmi(items):
    return {item["xmiIdentifier"]: item for item in items}


def view_named(client, base, name):
    views = client.get(f"{base}/views").json()["items"]
    return next(v for v in views if v["name"] == name)


def connections_of(client, base, view_id):
    return by_xmi(client.get(f"{base}/views/{view_id}/connections").json()["items"])


def folder_paths(tree, id_names, prefix=()):
    """{path of labels: [names of the leaves in that folder]} for an organization tree."""
    result = {}
    for item in tree:
        if item["label"] is None:
            continue
        path = (*prefix, item["label"])
        leaves = []
        for child in item["children"]:
            for kind in ("refElementId", "refRelationshipId", "refViewId"):
                if child[kind] is not None:
                    leaves.append(id_names[(kind, child[kind])])
        result[path] = leaves
        result.update(folder_paths(item["children"], id_names, path))
    return result


def names_by_ref(client, base):
    names = {}
    for kind, resource in (("refElementId", "elements"), ("refRelationshipId", "relationships"), ("refViewId", "views")):
        for item in client.get(f"{base}/{resource}", params={"limit": 1000}).json()["items"]:
            names[(kind, item["id"])] = item["xmiIdentifier"]
    return names


@pytest.fixture()
def base(synthetic_model):
    return f"/api/v2/models/{synthetic_model['id']}"


@pytest.fixture()
def small(client, model):
    """Two elements, a relationship between them, and a view with a node for each."""
    b = f"/api/v2/models/{model['id']}"
    a = client.post(f"{b}/elements", json={"xmiIdentifier": "a", "type": "BusinessActor", "name": "A"}).json()
    z = client.post(f"{b}/elements", json={"xmiIdentifier": "z", "type": "BusinessRole", "name": "Z"}).json()
    rel = client.post(
        f"{b}/relationships",
        json={"xmiIdentifier": "r", "type": "Assignment", "sourceElementId": a["id"], "targetElementId": z["id"]},
    ).json()
    view = client.post(f"{b}/views", json={"xmiIdentifier": "v", "name": "V"}).json()
    nodes = [
        client.post(
            f"{b}/views/{view['id']}/nodes",
            json={"xmiIdentifier": f"n-{e['xmiIdentifier']}", "type": "Element", "x": 0, "y": 0, "w": 10, "h": 10,
                  "elementRefId": e["id"]},
        ).json()
        for e in (a, z)
    ]
    conns = f"{b}/views/{view['id']}/connections"
    first = client.post(
        conns,
        json={"xmiIdentifier": "c1", "type": "Relationship", "sourceNodeId": nodes[0]["id"],
              "targetNodeId": nodes[1]["id"], "relationshipRefId": rel["id"]},
    ).json()
    return {"base": b, "a": a, "z": z, "rel": rel, "view": view, "nodes": nodes, "conns": conns, "c1": first,
            "model": model}


def revision(client, base_url):
    return client.get(base_url).json()["revision"]


# ================================================================ API-9: import and export

def test_import_keeps_connections_that_end_on_connections(client, base):
    overview = view_named(client, base, "Overview")
    conns = connections_of(client, base, overview["id"])
    assert len(conns) == 7, "no connection of the view may be dropped"

    flow, assoc, influence = conns["c-ov-shop-kafka"], conns["c-ov-req-flow"], conns["c-ov-goal-assoc"]
    # c-ov-req-flow is declared before c-ov-shop-kafka, which it ends on.
    assert assoc["targetConnectionId"] == flow["id"] and assoc["targetNodeId"] is None
    assert assoc["sourceNodeId"] is not None and assoc["sourceConnectionId"] is None
    # ... and c-ov-goal-assoc ends on c-ov-req-flow: a chain of two.
    assert influence["targetConnectionId"] == assoc["id"]
    assert flow["sourceConnectionId"] is None and flow["targetConnectionId"] is None


def test_import_of_the_synthetic_model_leaves_nothing_out(client):
    resp = import_xml(client, (FIXTURES_DIR / "Synthetic_Model.xml").read_bytes())
    assert resp.status_code == 201, resp.text
    assert resp.json()["warnings"] == SYNTHETIC_WARNINGS


def test_connections_keep_their_document_order(client, base):
    overview = view_named(client, base, "Overview")
    listed = [c["xmiIdentifier"] for c in client.get(f"{base}/views/{overview['id']}/connections").json()["items"]]
    assert listed == ["c-ov-goal-assoc", "c-ov-req-flow", "c-ov-shop-kafka", "c-ov-kafka-erp",
                      "c-ov-spec", "c-ov-bent", "c-ov-line"]


def test_export_writes_connection_ends(client, base):
    root = etree.fromstring(client.get(f"{base}/export").content)
    conns = {c.get("identifier"): c for c in root.iter(f"{AM}connection")}
    assert conns["c-ov-req-flow"].get("target") == "c-ov-shop-kafka"
    assert conns["c-ov-req-flow"].get("source") == "n-ov-req"
    assert conns["c-ov-goal-assoc"].get("target") == "c-ov-req-flow"
    assert (conns["c-ov-bent"].get("source"), conns["c-ov-bent"].get("target")) == ("n-ov-link", "n-ov-note")


def test_round_trip_is_identical_for_views(client, base, synthetic_model):
    def shape(b):
        result = {}
        for view in client.get(f"{b}/views").json()["items"]:
            nodes = {n["id"]: n["xmiIdentifier"] for n in _flatten(client.get(f"{b}/views/{view['id']}/nodes").json())}
            conns = client.get(f"{b}/views/{view['id']}/connections").json()["items"]
            ids = {c["id"]: c["xmiIdentifier"] for c in conns}
            result[view["xmiIdentifier"]] = [
                (c["xmiIdentifier"], c["type"], nodes.get(c["sourceNodeId"]), ids.get(c["sourceConnectionId"]),
                 nodes.get(c["targetNodeId"]), ids.get(c["targetConnectionId"]), len(c["bendpoints"]))
                for c in conns
            ]
        return result

    before = shape(base)
    exported = client.get(f"{base}/export").content
    assert client.delete(base).status_code == 204
    again = import_xml(client, exported).json()
    assert again["warnings"] == SYNTHETIC_WARNINGS
    assert shape(f"/api/v2/models/{again['model']['id']}") == before


def _flatten(nodes):
    for node in nodes:
        yield node
        yield from _flatten(node["children"])


# ================================================================ API-9: create, update, delete

def test_create_connection_that_ends_on_a_connection(client, small):
    resp = client.post(
        small["conns"],
        json={"xmiIdentifier": "c2", "type": "Relationship", "sourceNodeId": small["nodes"][0]["id"],
              "targetConnectionId": small["c1"]["id"], "relationshipRefId": small["rel"]["id"]},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["targetConnectionId"] == small["c1"]["id"] and body["targetNodeId"] is None
    assert client.get(f"{small['conns']}/{body['id']}").json()["targetConnectionId"] == small["c1"]["id"]


@pytest.mark.parametrize(
    "ends,message",
    [
        ({"sourceNodeId": "n0", "sourceConnectionId": "c1", "targetNodeId": "n1"},
         "Only one of sourceNodeId and sourceConnectionId may be set."),
        ({"sourceNodeId": "n0", "targetNodeId": "n1", "targetConnectionId": "c1"},
         "Only one of targetNodeId and targetConnectionId may be set."),
        ({"sourceNodeId": "n0"}, "Required unless type is 'Line': targetNodeId or targetConnectionId."),
        ({"targetConnectionId": "c1"}, "Required unless type is 'Line': sourceNodeId or sourceConnectionId."),
    ],
)
def test_connection_end_rules_on_create(client, small, ends, message):
    ids = {"n0": small["nodes"][0]["id"], "n1": small["nodes"][1]["id"], "c1": small["c1"]["id"]}
    payload = {"xmiIdentifier": "bad", "type": "Relationship", "relationshipRefId": small["rel"]["id"]}
    payload.update({key: ids[value] for key, value in ends.items()})
    resp = client.post(small["conns"], json=payload)
    assert resp.status_code == 400, resp.text
    assert resp.json()["message"] == message


def test_relationship_connection_needs_a_relationship(client, small):
    resp = client.post(
        small["conns"],
        json={"xmiIdentifier": "bad", "type": "Relationship", "sourceNodeId": small["nodes"][0]["id"],
              "targetNodeId": small["nodes"][1]["id"]},
    )
    assert resp.status_code == 400
    assert resp.json()["message"] == "Required unless type is 'Line': relationshipRefId."


def test_a_line_may_end_on_a_connection_or_nowhere(client, small):
    free = client.post(small["conns"], json={"xmiIdentifier": "l1", "type": "Line"})
    assert free.status_code == 201
    attached = client.post(
        small["conns"], json={"xmiIdentifier": "l2", "type": "Line", "targetConnectionId": small["c1"]["id"]}
    )
    assert attached.status_code == 201
    both = client.post(
        small["conns"],
        json={"xmiIdentifier": "l3", "type": "Line", "targetConnectionId": small["c1"]["id"],
              "targetNodeId": small["nodes"][0]["id"]},
    )
    assert both.status_code == 400


def test_connection_of_another_view_is_not_found(client, small):
    other = client.post(f"{small['base']}/views", json={"xmiIdentifier": "v2", "name": "Other"}).json()
    resp = client.post(
        f"{small['base']}/views/{other['id']}/connections",
        json={"xmiIdentifier": "x", "type": "Line", "targetConnectionId": small["c1"]["id"]},
    )
    assert resp.status_code == 404
    assert client.post(
        small["conns"], json={"xmiIdentifier": "y", "type": "Line", "targetConnectionId": 999999}
    ).status_code == 404


def test_update_switches_an_end_between_node_and_connection(client, small):
    c2 = client.post(
        small["conns"],
        json={"xmiIdentifier": "c2", "type": "Relationship", "sourceNodeId": small["nodes"][0]["id"],
              "targetNodeId": small["nodes"][1]["id"], "relationshipRefId": small["rel"]["id"]},
    ).json()
    url = f"{small['conns']}/{c2['id']}"

    to_connection = client.put(url, json={"targetConnectionId": small["c1"]["id"]})
    assert to_connection.status_code == 200, to_connection.text
    assert (to_connection.json()["targetConnectionId"], to_connection.json()["targetNodeId"]) == (small["c1"]["id"], None)

    back = client.put(url, json={"targetNodeId": small["nodes"][1]["id"]}).json()
    assert (back["targetConnectionId"], back["targetNodeId"]) == (None, small["nodes"][1]["id"])

    both = client.put(url, json={"targetNodeId": small["nodes"][1]["id"], "targetConnectionId": small["c1"]["id"]})
    assert both.status_code == 400
    removed = client.put(url, json={"targetNodeId": None})
    assert removed.status_code == 400, "a relationship connection cannot lose an end"


def test_a_connection_cannot_end_on_itself_or_form_a_cycle(client, small):
    def attached(xmi, target):
        return client.post(
            small["conns"],
            json={"xmiIdentifier": xmi, "type": "Relationship", "sourceNodeId": small["nodes"][0]["id"],
                  "targetConnectionId": target, "relationshipRefId": small["rel"]["id"]},
        ).json()

    c2 = attached("c2", small["c1"]["id"])
    c3 = attached("c3", c2["id"])

    itself = client.put(f"{small['conns']}/{c2['id']}", json={"targetConnectionId": c2["id"]})
    assert itself.status_code == 400
    assert "must not end on itself" in itself.json()["message"]

    # c1 -> c3 would close the loop c1 -> c3 -> c2 -> c1.
    cycle = client.put(f"{small['conns']}/{small['c1']['id']}", json={"targetConnectionId": c3["id"]})
    assert cycle.status_code == 400
    assert client.get(f"{small['conns']}/{small['c1']['id']}").json()["targetConnectionId"] is None


def test_deleting_a_connection_deletes_those_attached_to_it(client, small):
    c2 = client.post(
        small["conns"],
        json={"xmiIdentifier": "c2", "type": "Relationship", "sourceNodeId": small["nodes"][0]["id"],
              "targetConnectionId": small["c1"]["id"], "relationshipRefId": small["rel"]["id"]},
    ).json()
    c3 = client.post(
        small["conns"], json={"xmiIdentifier": "c3", "type": "Line", "sourceConnectionId": c2["id"]}
    ).json()

    assert client.delete(f"{small['conns']}/{small['c1']['id']}").status_code == 204
    assert client.get(f"{small['conns']}/{c2['id']}").status_code == 404
    assert client.get(f"{small['conns']}/{c3['id']}").status_code == 404


# ================================================================ API-11, BL-19: folders

def test_import_files_views_in_their_folders(client, base):
    tree = client.get(f"{base}/organizations").json()
    paths = folder_paths(tree, names_by_ref(client, base))
    assert paths[("Views",)] == ["v-tech"]
    assert paths[("Views", "Overviews")] == ["v-overview"]
    assert paths[("Views", "Details")] == []
    assert paths[("Views", "Details", "Process")] == ["v-order"]
    assert paths[("Archive",)] == []
    assert paths[("Application", "ERP domain")] == ["app-erp", "app-erp-billing", "app-erp-stock"]
    filed_views = [leaf for leaves in paths.values() for leaf in leaves if leaf.startswith("v-")]
    assert sorted(filed_views) == ["v-order", "v-overview", "v-tech"], "v-empty is in no folder"


def test_folder_documentation_is_kept(client, base):
    def find(items, label):
        for item in items:
            if item["label"] == label:
                return item
            found = find(item["children"], label)
            if found:
                return found

    tree = client.get(f"{base}/organizations").json()
    assert find(tree, "ERP domain")["documentation"] == "Everything that belongs to the ERP."
    assert find(tree, "Business")["documentation"] is None


def test_round_trip_keeps_folders(client, base):
    before = folder_paths(client.get(f"{base}/organizations").json(), names_by_ref(client, base))
    exported = client.get(f"{base}/export").content
    assert b"Everything that belongs to the ERP." in exported
    assert client.delete(base).status_code == 204
    again = f"/api/v2/models/{import_xml(client, exported).json()['model']['id']}"
    assert folder_paths(client.get(f"{again}/organizations").json(), names_by_ref(client, again)) == before


def test_a_leaf_goes_with_what_it_references(client, base):
    def leaves():
        return {leaf for found in folder_paths(client.get(f"{base}/organizations").json(),
                                                names_by_ref_snapshot).values() for leaf in found}

    names_by_ref_snapshot = names_by_ref(client, base)
    count = lambda: sum(1 for _ in _flatten(client.get(f"{base}/organizations").json()))  # noqa: E731
    total = count()
    ids = {name: ref[1] for ref, name in names_by_ref_snapshot.items()}

    with writable(ids["v-order"]):
        assert client.delete(f"{base}/views/{ids['v-order']}").status_code == 204
    assert client.delete(f"{base}/elements/{ids['app-erp-stock']}").status_code == 204
    assert client.delete(f"{base}/relationships/{ids['r-flow-kafka-erp']}").status_code == 204

    assert not {"v-order", "app-erp-stock", "r-flow-kafka-erp"} & leaves()
    assert count() == total - 3, "exactly the three leaves are gone, and no empty row is left behind"


def test_create_view_leaf_and_validation(client, small):
    orgs = f"{small['base']}/organizations"
    as_source(small["view"]["id"])  # a created view is not filed (3.15.0)
    folder = client.post(orgs, json={"label": "Views", "documentation": "All views"}).json()
    assert folder["documentation"] == "All views"

    leaf = client.post(orgs, json={"parentId": folder["id"], "refViewId": small["view"]["id"]})
    assert leaf.status_code == 201, leaf.text
    assert leaf.json()["refViewId"] == small["view"]["id"]
    assert client.get(f"{orgs}/{folder['id']}").json()["children"][0]["refViewId"] == small["view"]["id"]

    two = client.post(orgs, json={"refViewId": small["view"]["id"], "refElementId": small["a"]["id"]})
    assert two.status_code == 400
    assert two.json()["message"] == (
        "At most one of refElementId, refRelationshipId and refViewId may be set; got refElementId, refViewId."
    )
    for field in ("refViewId", "refElementId", "refRelationshipId"):
        assert client.post(orgs, json={field: 999999}).status_code == 404, field


def test_reference_of_another_model_is_not_found(client, small):
    other = client.post("/api/v2/models", json={"xmiIdentifier": "other", "name": "Other"}).json()
    resp = client.post(f"/api/v2/models/{other['id']}/organizations", json={"refViewId": small["view"]["id"]})
    assert resp.status_code == 404


def test_update_replaces_the_reference(client, small):
    orgs = f"{small['base']}/organizations"
    as_source(small["view"]["id"])  # a created view is not filed (3.15.0)
    leaf = client.post(orgs, json={"refElementId": small["a"]["id"]}).json()
    url = f"{orgs}/{leaf['id']}"

    updated = client.put(url, json={"refViewId": small["view"]["id"]})
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert (body["refElementId"], body["refRelationshipId"], body["refViewId"]) == (None, None, small["view"]["id"])

    assert client.put(url, json={"refViewId": small["view"]["id"], "refElementId": small["a"]["id"]}).status_code == 400
    assert client.put(url, json={"refRelationshipId": 999999}).status_code == 404
    renamed = client.put(url, json={"sortOrder": 4}).json()
    assert renamed["refViewId"] == small["view"]["id"], "an update that names no reference keeps it"


# ================================================================ BL-9

def test_several_organizations_blocks_are_all_imported(client):
    """The XSD allows more than one <organizations> block. All are imported, and exported as one."""
    resp = import_xml(client, (FIXTURES_DIR / "Two_Organizations_Blocks.xml").read_bytes())
    assert resp.status_code == 201, resp.text
    assert resp.json()["warnings"] == []
    b = f"/api/v2/models/{resp.json()['model']['id']}"

    tree = client.get(f"{b}/organizations").json()
    assert [(item["label"], len(item["children"])) for item in tree] == [
        ("By layer", 2), ("Also by layer", 0), ("By owner", 1)
    ]

    root = etree.fromstring(client.get(f"{b}/export").content)
    blocks = root.findall(f"{AM}organizations")
    assert len(blocks) == 1
    assert [item.findtext(f"{AM}label") for item in blocks[0].findall(f"{AM}item")] == [
        "By layer", "Also by layer", "By owner"
    ]


# ================================================================ BL-3

def test_concept_ref_is_for_label_nodes_only(client, small):
    nodes = f"{small['base']}/views/{small['view']['id']}/nodes"
    box = {"x": 0, "y": 0, "w": 10, "h": 10}

    label = client.post(nodes, json={"xmiIdentifier": "l", "type": "Label", "label": "Note",
                                     "conceptRefElementId": small["a"]["id"], "xpathPart": "name", **box})
    assert label.status_code == 201, label.text

    on_element = client.post(nodes, json={"xmiIdentifier": "e", "type": "Element", "elementRefId": small["a"]["id"],
                                          "conceptRefElementId": small["z"]["id"], **box})
    assert on_element.status_code == 400
    assert on_element.json()["message"] == "conceptRefElementId may be set only when type is 'Label'; this node is 'Element'."

    on_container = client.post(nodes, json={"xmiIdentifier": "c", "type": "Container", "xpathPart": "name",
                                            "conceptRefRelationshipId": small["rel"]["id"], **box})
    assert on_container.status_code == 400
    assert "conceptRefRelationshipId, xpathPart" in on_container.json()["message"]


def test_concept_ref_rule_on_update(client, small):
    nodes = f"{small['base']}/views/{small['view']['id']}/nodes"
    element_node = small["nodes"][0]
    assert client.put(f"{nodes}/{element_node['id']}", json={"xpathPart": "name"}).status_code == 400

    label = client.post(nodes, json={"xmiIdentifier": "l", "type": "Label", "label": "Note", "x": 0, "y": 0,
                                     "w": 10, "h": 10, "conceptRefElementId": small["a"]["id"]}).json()
    url = f"{nodes}/{label['id']}"
    # A Label that carries a conceptRef cannot become a Container ...
    assert client.put(url, json={"type": "Container"}).status_code == 400
    # ... unless the reference is cleared in the same request.
    cleared = client.put(url, json={"type": "Container", "conceptRefElementId": None})
    assert cleared.status_code == 200, cleared.text
    assert client.put(url, json={"label": "Renamed"}).status_code == 200


# ================================================================ BL-4
#
# With XSD validation on, the schema's key references reject most references
# to the wrong kind of thing before the import starts (422). A warning then
# arises only for what the XSD cannot express: a folder item that references
# something that is not an element, relationship or view; connections that
# form a cycle; a connection attached to the wrong connection. With
# validation off (XSD_DIR empty), every unresolvable reference becomes one.

BROKEN_REFERENCES = b"""<?xml version="1.0" encoding="UTF-8"?>
<model xmlns="http://www.opengroup.org/xsd/archimate/3.0/"
       xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" identifier="broken" version="1.0">
  <name xml:lang="en">Broken references</name>
  <properties>
    <property propertyDefinitionRef="a"><value>not a definition</value></property>
  </properties>
  <elements>
    <element identifier="a" xsi:type="BusinessActor"><name>A</name></element>
    <element identifier="b" xsi:type="BusinessRole"><name>B</name></element>
    <element identifier="c" xsi:type="BusinessRole"><name>C</name></element>
  </elements>
  <relationships>
    <relationship identifier="r1" source="a" target="b" xsi:type="Assignment"/>
    <relationship identifier="r2" source="c" target="r1" xsi:type="Association"/>
    <relationship identifier="r3" source="a" target="c" xsi:type="Association"/>
  </relationships>
  <organizations>
    <item><label>Folder</label>
      <item identifierRef="a"/>
      <item identifierRef="n-a"/>
    </item>
  </organizations>
  <views><diagrams>
    <view identifier="v1" xsi:type="Diagram"><name>View</name>
      <node identifier="n-a" x="0" y="0" w="10" h="10" xsi:type="Element" elementRef="a"/>
      <node identifier="n-b" x="0" y="0" w="10" h="10" xsi:type="Element" elementRef="b"/>
      <node identifier="n-c" x="0" y="0" w="10" h="10" xsi:type="Element" elementRef="c"/>
      <node identifier="n-bad" x="0" y="0" w="10" h="10" xsi:type="Element" elementRef="v1"/>
      <node identifier="n-label" x="0" y="0" w="10" h="10" xsi:type="Label" conceptRef="v1">
        <label>Note</label><viewRef ref="a"/>
      </node>
      <connection identifier="c-ok" source="n-a" target="n-b" xsi:type="Relationship" relationshipRef="r1"/>
      <connection identifier="c-attached" source="n-c" target="c-ok" xsi:type="Relationship" relationshipRef="r2"/>
      <connection identifier="c-mismatch" source="n-a" target="c-ok" xsi:type="Relationship" relationshipRef="r3"/>
      <connection identifier="c-no-rel" source="n-a" target="n-b" xsi:type="Relationship" relationshipRef="a"/>
      <connection identifier="c-dangling" source="n-a" target="a" xsi:type="Relationship" relationshipRef="r1"/>
      <connection identifier="c-loop1" source="n-a" target="c-loop2" xsi:type="Relationship" relationshipRef="r1"/>
      <connection identifier="c-loop2" source="n-a" target="c-loop1" xsi:type="Relationship" relationshipRef="r1"/>
    </view>
  </diagrams></views>
</model>
"""

EXPECTED_WARNINGS = [
    "Property references unknown propertyDefinitionRef 'a' — skipped.",
    "Organization identifierRef 'n-a' not found in elements, relationships or views — skipped.",
    "Node 'n-bad' elementRef 'v1' not found among imported elements — skipped.",
    "Node 'n-label' conceptRef 'v1' not found in elements or relationships — reference dropped.",
    "Node 'n-label' viewRef 'a' not found among imported views — reference dropped.",
    "Connection 'c-no-rel' relationshipRef 'a' not found — skipped.",
    "Connection 'c-mismatch' is attached at its target to a connection that does not draw the target "
    "of relationship 'r3' — kept as drawn.",
    "Connection 'c-dangling': source 'n-a' or target 'a' not found among the nodes and connections of "
    "its view, or the connections form a cycle — skipped.",
    "Connection 'c-loop1': source 'n-a' or target 'c-loop2' not found among the nodes and connections of "
    "its view, or the connections form a cycle — skipped.",
    "Connection 'c-loop2': source 'n-a' or target 'c-loop1' not found among the nodes and connections of "
    "its view, or the connections form a cycle — skipped.",
]


# The six references that the XSD itself rejects, and what replaces them to
# get a document that validates but still cannot be imported completely.
_XSD_REJECTS = [
    (b'  <properties>\n    <property propertyDefinitionRef="a"><value>not a definition</value></property>\n'
     b'  </properties>\n', b""),
    (b'<node identifier="n-bad" x="0" y="0" w="10" h="10" xsi:type="Element" elementRef="v1"/>', b""),
    (b'xsi:type="Label" conceptRef="v1">', b'xsi:type="Label">'),
    (b'<viewRef ref="a"/>', b""),
    (b'<connection identifier="c-no-rel" source="n-a" target="n-b" xsi:type="Relationship" relationshipRef="a"/>', b""),
    (b'<connection identifier="c-dangling" source="n-a" target="a" xsi:type="Relationship" relationshipRef="r1"/>', b""),
]


def _valid_but_incomplete() -> bytes:
    xml = BROKEN_REFERENCES
    for old, new in _XSD_REJECTS:
        assert old in xml, old
        xml = xml.replace(old, new)
    return xml


WARNINGS_OF_A_VALID_DOCUMENT = [
    w for w in EXPECTED_WARNINGS
    if w.startswith(("Organization", "Connection 'c-mismatch'", "Connection 'c-loop"))
]


def test_the_xsd_rejects_references_to_the_wrong_kind(client):
    resp = import_xml(client, BROKEN_REFERENCES)
    assert resp.status_code == 422
    assert "XSD validation failed" in resp.json()["message"]
    assert client.get("/api/v2/models").json()["total"] == 0


def test_v2_import_reports_what_it_left_out(client):
    resp = import_xml(client, _valid_but_incomplete())
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert len(WARNINGS_OF_A_VALID_DOCUMENT) == 4
    assert sorted(body["warnings"]) == sorted(WARNINGS_OF_A_VALID_DOCUMENT)

    b = f"/api/v2/models/{body['model']['id']}"
    view = client.get(f"{b}/views").json()["items"][0]
    assert sorted(connections_of(client, b, view["id"])) == ["c-attached", "c-mismatch", "c-ok"]


def test_without_xsd_validation_every_unresolved_reference_is_a_warning(client):
    from app.database import SessionLocal
    from app.services.xmi_import import import_from_bytes

    warnings: list[str] = []
    with SessionLocal() as db:
        model_id = import_from_bytes(BROKEN_REFERENCES, db, xsd_dir="", warnings=warnings).id
    assert sorted(warnings) == sorted(EXPECTED_WARNINGS)

    b = f"/api/v2/models/{model_id}"
    view = client.get(f"{b}/views").json()["items"][0]
    assert sorted(connections_of(client, b, view["id"])) == ["c-attached", "c-mismatch", "c-ok"]
    nodes = by_xmi(client.get(f"{b}/views/{view['id']}/nodes").json())
    assert sorted(nodes) == ["n-a", "n-b", "n-c", "n-label"]
    assert nodes["n-label"]["viewRefId"] is None and nodes["n-label"]["conceptRefElementId"] is None


def test_import_without_a_warnings_list_still_works(client):
    from app.database import SessionLocal
    from app.services.xmi_import import import_from_bytes

    with SessionLocal() as db:
        assert import_from_bytes(_valid_but_incomplete(), db, xsd_dir="").xmi_identifier == "broken"


@pytest.mark.real_model
def test_real_model_loses_no_connection_and_no_folder_item(client, real_model_xml):
    """Before phase 2 the import dropped 11 connections and all 72 folder items that reference a view."""
    xml = real_model_xml.read_bytes()
    resp = import_xml(client, xml)
    assert resp.status_code == 201, resp.text[:500]
    warnings = resp.json()["warnings"]
    assert [w for w in warnings if "skipped" in w] == []

    root = etree.fromstring(xml)
    b = f"/api/v2/models/{resp.json()['model']['id']}"
    in_file = sum(1 for _ in root.iter(f"{AM}connection"))
    imported = attached = 0
    views = client.get(f"{b}/views", params={"limit": 1000}).json()["items"]
    for view in views:
        conns = client.get(f"{b}/views/{view['id']}/connections", params={"limit": 1000}).json()["items"]
        imported += len(conns)
        attached += sum(1 for c in conns if c["sourceConnectionId"] or c["targetConnectionId"])
    assert imported == in_file
    assert attached == 11

    view_ids = {v["id"] for v in views}
    leaves = [o for o in _flatten(client.get(f"{b}/organizations").json()) if o["refViewId"] is not None]
    assert {o["refViewId"] for o in leaves} == view_ids
    assert len(leaves) == 72


# ================================================================ HLP-0

def test_revision_starts_at_zero_and_counts_changes(client, model):
    b = f"/api/v2/models/{model['id']}"
    assert model["revision"] == 0 and revision(client, b) == 0

    element = client.post(f"{b}/elements", json={"xmiIdentifier": "x", "type": "BusinessActor", "name": "X"}).json()
    assert revision(client, b) == 1
    client.put(f"{b}/elements/{element['id']}", json={"name": "Renamed"})
    assert revision(client, b) == 2
    client.delete(f"{b}/elements/{element['id']}")
    assert revision(client, b) == 3
    assert client.put(b, json={"name": "New name"}).json()["revision"] == 4
    assert client.get("/api/v2/models").json()["items"][0]["revision"] == 4
    assert client.get(f"/api/v2/models/{model['id']}").json()["revision"] == 4


def test_reading_and_rejected_requests_do_not_change_the_revision(client, small):
    b = small["base"]
    before = revision(client, b)
    client.get(f"{b}/elements")
    client.get(f"{b}/export")
    assert client.post(f"{b}/elements", json={"xmiIdentifier": "a", "type": "BusinessActor", "name": "dup"}).status_code == 409
    assert client.put(f"{b}/elements/999999", json={"name": "x"}).status_code == 404
    assert client.post(small["conns"], json={"xmiIdentifier": "bad", "type": "Relationship"}).status_code == 400
    assert client.delete(f"{b}/views/999999").status_code == 404
    assert revision(client, b) == before


def test_a_change_in_one_model_does_not_touch_another(client, small):
    other = client.post("/api/v2/models", json={"xmiIdentifier": "other", "name": "Other"}).json()
    client.post(f"{small['base']}/elements", json={"xmiIdentifier": "n", "type": "BusinessActor", "name": "N"})
    assert revision(client, f"/api/v2/models/{other['id']}") == 0


def test_every_kind_of_content_change_counts(client, small):
    """One create, update and delete for each resource below a model."""
    b = small["base"]
    view = f"{b}/views/{small['view']['id']}"
    definition = client.post(f"{b}/property-definitions", json={"xmiIdentifier": "pd", "name": "Owner", "dataType": "string"})
    assert definition.status_code == 201, definition.text
    value = {"propertyDefinitionId": definition.json()["id"], "value": "x"}
    box = {"x": 0, "y": 0, "w": 10, "h": 10}

    resources = [
        (f"{b}/relationships", {"xmiIdentifier": "r2", "type": "Association", "sourceElementId": small["a"]["id"],
                                "targetElementId": small["z"]["id"]}, {"name": "n"}),
        (f"{b}/property-definitions", {"xmiIdentifier": "pd2", "name": "Cost", "dataType": "number"}, {"name": "Costs"}),
        (f"{b}/properties", value, {"value": "y"}),
        (f"{b}/elements/{small['a']['id']}/properties", value, {"value": "y"}),
        (f"{b}/relationships/{small['rel']['id']}/properties", value, {"value": "y"}),
        (f"{view}/properties", value, {"value": "y"}),
        (f"{b}/metadata", {"schemaName": "Dublin Core", "content": "<x/>"}, {"content": "<y/>"}),
        (f"{b}/organizations", {"label": "Folder"}, {"label": "Renamed"}),
        (f"{b}/views", {"xmiIdentifier": "v9", "name": "Nine"}, {"name": "Ten"}),
        (f"{view}/nodes", {"xmiIdentifier": "n9", "type": "Container", "label": "Box", **box}, {"label": "Crate"}),
        (f"{view}/connections", {"xmiIdentifier": "c9", "type": "Line"}, {"label": "Line"}),
    ]
    for url, create, update in resources:
        start = revision(client, b)
        created = client.post(url, json=create)
        assert created.status_code == 201, (url, created.text)
        assert revision(client, b) == start + 1, f"create {url}"
        item = f"{url}/{created.json()['id']}"
        assert client.put(item, json=update).status_code == 200, item
        assert revision(client, b) == start + 2, f"update {url}"
        assert client.delete(item).status_code == 204, item
        assert revision(client, b) == start + 3, f"delete {url}"


def test_every_handler_that_changes_content_counts():
    """
    The test above takes one resource at a time; this one makes sure no
    handler was forgotten: each POST/PUT/DELETE below /models/{model_id} must
    call bump_revision, directly or through a helper of its module. The
    read-only operations that use POST (the graph helpers) are recognised by
    the role they need.
    """
    from app.auth import Role, required_role

    missing = []
    for route in api_routes():
        if not isinstance(route, APIRoute) or route.methods <= {"GET", "HEAD"}:
            continue
        path = without_version(route.path)
        if not path.startswith("/models/{model_id}") or path == "/models/{model_id}" and "DELETE" in route.methods:
            continue
        if path.startswith("/models/{model_id}/link"):
            continue  # the link is not content; an update from the file counts through the import (test_v28)
        if path in ("/models/{model_id}/recipe-scripts/{script_id}", "/models/{model_id}/recipe-scripts"):
            continue  # 3.25.0: the kept text of a recipe script is not content (a run that changes nothing keeps it too)
        if all(required_role(method, route.path) == Role.reader for method in route.methods):
            continue
        source = inspect.getsource(route.endpoint)
        helpers = re.findall(r"\b(_create_prop|_update_prop|changes\.apply|scripts\.run|scripts\.save_view|scripts\.delete_recipes)\(",
                             source)  # scripts.run, save_view and delete_recipes: changes.apply
        if "bump_revision(" not in source and not helpers:
            missing.append(f"{sorted(route.methods)} {route.path}")
    assert missing == []
    import app.routers.properties as properties

    import app.services.changes as changes

    for helper in (properties._create_prop, properties._update_prop, changes.apply):
        assert "bump_revision(" in inspect.getsource(helper)


def test_bump_revision_is_part_of_the_callers_transaction(client, model):
    from app.database import SessionLocal

    with SessionLocal() as db:
        bump_revision(db, model["id"])
        db.rollback()
    assert revision(client, f"/api/v2/models/{model['id']}") == 0
    with SessionLocal() as db:
        bump_revision(db, model["id"])
        bump_revision(db, model["id"])
        db.commit()
    assert revision(client, f"/api/v2/models/{model['id']}") == 2


def _request(headers: dict) -> Request:
    raw = [(k.lower().encode(), v.encode()) for k, v in headers.items()]
    return Request({"type": "http", "method": "GET", "path": "/", "headers": raw})


def _model(id: int, revision: int, salt: str = "salt") -> SimpleNamespace:
    return SimpleNamespace(id=id, revision=revision, etag_salt=salt)


def test_etag_depends_on_model_revision_and_parameters():
    tag = etag_for(_model(3, 7), depth=2, seeds=[1, 2])
    assert re.fullmatch(r'"m3-r7-[0-9a-f]{16}"', tag)
    assert tag == etag_for(_model(3, 7), seeds=[1, 2], depth=2), "the order of the parameters does not matter"
    assert tag != etag_for(_model(3, 8), depth=2, seeds=[1, 2])
    assert tag != etag_for(_model(4, 7), depth=2, seeds=[1, 2])
    assert tag != etag_for(_model(3, 7), depth=3, seeds=[1, 2])
    assert tag != etag_for(_model(3, 7, "other"), depth=2, seeds=[1, 2]), "another model under the same id"


def test_not_modified_reads_if_none_match():
    tag = etag_for(_model(1, 1))
    assert not_modified(_request({"If-None-Match": tag}), tag)
    assert not_modified(_request({"If-None-Match": f'"other", W/{tag}'}), tag)
    assert not_modified(_request({"If-None-Match": "*"}), tag)
    assert not not_modified(_request({"If-None-Match": '"m1-r0-0000000000000000"'}), tag)
    assert not not_modified(_request({}), tag)
