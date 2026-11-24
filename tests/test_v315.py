"""
Release 3.15.0: created views (BL-56, CREATED_VIEWS.md).

A view made through the API is a created view; one from the model's source (an import, a replace, the
update of a linked model) is a source view, which no client changes. Created views may be written on a
linked model, are kept by an update from the source (pointed at the new ids by XMI identifier, with what
is gone listed in `lost`), adopted when the source now holds them, and exported only with include=created.
"""

from __future__ import annotations

import pytest
from lxml import etree

from app.config import settings
from app.services import archi_cli, model_links

from .conftest import EDITOR_KEY, READER_KEY

_NS = "http://www.opengroup.org/xsd/archimate/3.0/"


def _xml(*, grouping: bool = True, association_to: str = "loc1", name: str = "Shop") -> bytes:
    """A small model; `grouping=False` leaves out the grouping and what joins it, `association_to` moves relation-2."""
    grouping_element = '<element identifier="grouping1" xsi:type="Grouping"><name>A Grouping</name></element>' if grouping else ""
    grouping_rels = ('<relationship identifier="relation-3" source="grouping1" target="loc1" xsi:type="Aggregation"/>'
                     if grouping else "")
    grouping_node = ('<node identifier="node4" x="396" y="168" w="200" h="155" xsi:type="Element" elementRef="grouping1"/>'
                     if grouping else "")
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<model xmlns="{_NS}" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" identifier="created-views-model">
  <name>{name}</name>
  <elements>
    <element identifier="ba1" xsi:type="BusinessActor"><name>Customer</name></element>
    <element identifier="br1" xsi:type="BusinessRole"><name>Buyer</name></element>
    <element identifier="loc1" xsi:type="Location"><name>Prague</name></element>
    {grouping_element}
  </elements>
  <relationships>
    <relationship identifier="relation-1" source="ba1" target="br1" xsi:type="Assignment"/>
    <relationship identifier="relation-2" source="br1" target="{association_to}" xsi:type="Association"/>
    {grouping_rels}
  </relationships>
  <views>
    <diagrams>
      <view identifier="view1" xsi:type="Diagram">
        <name>Source view</name>
        <node identifier="node1" x="36" y="10" w="120" h="55" xsi:type="Element" elementRef="ba1"/>
        <node identifier="node2" x="430" y="10" w="120" h="55" xsi:type="Element" elementRef="br1"/>
        {grouping_node}
        <connection identifier="conn1" source="node1" target="node2" xsi:type="Relationship" relationshipRef="relation-1"/>
      </view>
    </diagrams>
  </views>
</model>""".encode()


def _import(client, xml: bytes, **params):
    return client.post("/api/v2/models/import", files={"file": ("m.xml", xml, "application/xml")}, params=params)


class Shop:
    def __init__(self, client, model: dict):
        self.client, self.id, self.base = client, model["id"], f"/api/v2/models/{model['id']}"

    def ids(self, kind: str) -> dict[str, int]:
        return {i["xmiIdentifier"]: i["id"] for i in self.client.get(f"{self.base}/{kind}", params={"limit": 1000}).json()["items"]}


@pytest.fixture()
def shop(client) -> Shop:
    resp = _import(client, _xml())
    assert resp.status_code == 201, resp.text
    return Shop(client, resp.json()["model"])


def _content(e: dict, r: dict) -> dict:
    """The grouping with the customer in it, the buyer, Prague; relation-1 and relation-2; a note."""
    return {
        "nodes": [
            {"ref": "g", "elementId": e["grouping1"], "x": 10, "y": 10, "w": 300, "h": 200},
            {"ref": "a", "parentRef": "g", "elementId": e["ba1"], "x": 20, "y": 40, "w": 120, "h": 55},
            {"ref": "r", "elementId": e["br1"], "x": 400, "y": 40, "w": 120, "h": 55},
            {"ref": "l", "elementId": e["loc1"], "x": 400, "y": 200, "w": 120, "h": 55},
            {"ref": "n", "type": "Label", "label": "A note", "x": 10, "y": 300, "w": 185, "h": 80},
        ],
        "connections": [
            {"ref": "c1", "relationshipId": r["relation-1"], "sourceRef": "a", "targetRef": "r",
             "bendpoints": [{"x": 200, "y": 60}]},
            {"relationshipId": r["relation-2"], "sourceRef": "r", "targetRef": "l"},
            {"type": "Line", "sourceRef": "n", "targetRef": "g"},
        ],
    }


def _create(shop: Shop, **body):
    e, r = shop.ids("elements"), shop.ids("relationships")
    return shop.client.post(f"{shop.base}/views", json={"name": "My view", "content": _content(e, r), **body})


def _flat(nodes):
    for n in nodes:
        yield n
        yield from _flat(n["children"])


# ---------------------------------------------------------------------------
# Two kinds of views
# ---------------------------------------------------------------------------

def test_a_view_made_through_the_api_is_a_created_view_with_its_content(shop):
    client = shop.client
    resp = _create(shop, basedOn="view1")
    assert resp.status_code == 201, resp.text
    view = resp.json()
    assert view["origin"] == "created" and view["basedOn"] == "view1"
    assert view["createdBy"] == "default" and view["createdAt"] and view["contentRevision"] == 1
    assert view["xmiIdentifier"].startswith("id-"), "made by the server"
    content = client.get(f"{shop.base}/views/{view['id']}/content").json()
    nodes = list(_flat(content["nodes"]))
    assert len(nodes) == 5 and len(content["connections"]) == 3
    group = next(n for n in content["nodes"] if n["elementRefId"] == shop.ids("elements")["grouping1"])
    assert [c["elementRefId"] for c in group["children"]] == [shop.ids("elements")["ba1"]]
    assert content["connections"][0]["bendpoints"] == [{"x": 200, "y": 60}]

    source = client.get(f"{shop.base}/views/{shop.ids('views')['view1']}").json()
    assert source["origin"] == "source" and source["createdBy"] is None
    assert [v["origin"] for v in client.get(f"{shop.base}/views", params={"origin": "created"}).json()["items"]] == ["created"]
    assert client.get(f"{shop.base}/views", params={"origin": "source"}).json()["total"] == 1
    stats = client.get(f"{shop.base}/stats").json()["views"]
    assert (stats["total"], stats["created"]) == (2, 1)
    # one entry for the view, one for its content: not one per node
    history = client.get(f"{shop.base}/history", params={"kind": "view"}).json()["items"]
    assert sorted(h["op"] for h in history) == ["create", "createContent"]
    assert client.get(f"{shop.base}/history", params={"kind": "node"}).json()["total"] == 0


def test_no_client_changes_what_a_source_view_shows(shop):
    """Its nodes, connections, content and properties; 3.23.0: its name and the view itself, see test_v323.py."""
    client = shop.client
    view_id = shop.ids("views")["view1"]
    nodes = list(_flat(client.get(f"{shop.base}/views/{view_id}/nodes").json()))
    refused = [
        client.put(f"{shop.base}/views/{view_id}/content", json={"nodes": []}),
        client.post(f"{shop.base}/views/{view_id}/nodes", json={"xmiIdentifier": "n9", "type": "Label", "x": 0, "y": 0, "w": 9, "h": 9}),
        client.put(f"{shop.base}/views/{view_id}/nodes/{nodes[0]['id']}", json={"x": 99}),
        client.delete(f"{shop.base}/views/{view_id}/nodes/{nodes[0]['id']}"),
    ]
    for resp in refused:
        assert resp.status_code == 409, resp.text
        assert "comes from the model's source" in resp.json()["message"]
    changes = client.post(f"{shop.base}/changes", json={"operations": [
        {"op": "setProperty", "owner": {"kind": "view", "id": view_id}, "name": "Owner", "value": "me"}]})
    assert changes.status_code == 409 and "Operation 1 (setProperty)" in changes.json()["message"]
    assert client.get(f"{shop.base}/views/{view_id}").json()["name"] == "Source view"


def test_a_created_view_is_changed_like_any_item(shop):
    client = shop.client
    view = _create(shop).json()
    url = f"{shop.base}/views/{view['id']}"
    assert client.put(url, json={"name": "Renamed"}).json()["name"] == "Renamed"
    assert client.post(f"{url}/properties", json={"propertyDefinitionId": _definition(shop, "Owner"),
                                                  "value": "me"}).status_code == 201
    assert client.delete(url).status_code == 204
    assert client.get(url).status_code == 404


def _definition(shop: Shop, name: str) -> int:
    resp = shop.client.post(f"{shop.base}/property-definitions",
                            json={"xmiIdentifier": f"propid-{name}", "name": name, "dataType": "string"})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def test_a_reader_creates_no_view(shop, unauthenticated_client):
    resp = unauthenticated_client.post(f"{shop.base}/views", json={"name": "Mine"}, headers={"X-API-Key": READER_KEY})
    assert resp.status_code == 403
    resp = unauthenticated_client.post(f"{shop.base}/views", json={"name": "Mine"}, headers={"X-API-Key": EDITOR_KEY})
    assert resp.status_code == 201 and resp.json()["createdBy"] == "test-editor"


# ---------------------------------------------------------------------------
# The content
# ---------------------------------------------------------------------------

def test_the_content_shows_the_models_concepts_and_the_relationships_own_ends(shop, client):
    e, r = shop.ids("elements"), shop.ids("relationships")

    def post(nodes, connections=()):
        return client.post(f"{shop.base}/views", json={"name": "X", "content": {"nodes": nodes, "connections": list(connections)}})

    a = {"ref": "a", "elementId": e["ba1"], "x": 0, "y": 0, "w": 10, "h": 10}
    r1 = {"ref": "r", "elementId": e["br1"], "x": 50, "y": 0, "w": 10, "h": 10}
    l1 = {"ref": "l", "elementId": e["loc1"], "x": 90, "y": 0, "w": 10, "h": 10}
    cases = {
        "the model has no element": post([{**a, "elementId": 999999}]),
        "elementId is required": post([{**a, "elementId": None}]),
        "elementId is for Element nodes": post([{**a, "type": "Label"}]),
        "is not a node earlier in the list": post([{**a, "parentRef": "r"}, r1]),
        "the ref is given twice": post([a, {**r1, "ref": "a"}]),
        "is not a node or a connection earlier": post([a], [{"relationshipId": r["relation-1"], "sourceRef": "a", "targetRef": "zz"}]),
        "the target of relationship": post([a, l1], [{"relationshipId": r["relation-1"], "sourceRef": "a", "targetRef": "l"}]),
        "the source of relationship": post([l1, r1], [{"relationshipId": r["relation-1"], "sourceRef": "l", "targetRef": "r"}]),
        "a Line draws no relationship": post([a, r1], [{"type": "Line", "relationshipId": r["relation-1"], "sourceRef": "a", "targetRef": "r"}]),
        "relationshipId is required": post([a, r1], [{"sourceRef": "a", "targetRef": "r"}]),
    }
    for message, resp in cases.items():
        assert resp.status_code == 422, (message, resp.text)
        assert message in resp.json()["message"], (message, resp.json()["message"])
    assert client.get(f"{shop.base}/views", params={"origin": "created"}).json()["total"] == 0, "nothing half-made"


def test_saving_the_content_replaces_it_and_raises_the_views_version(shop):
    client = shop.client
    view = _create(shop).json()
    url = f"{shop.base}/views/{view['id']}/content"
    e = shop.ids("elements")
    new = {"nodes": [{"ref": "a", "elementId": e["ba1"], "x": 5, "y": 5, "w": 120, "h": 55}]}
    resp = client.put(url, json=new, headers={"If-Match": view["version"]})
    assert resp.status_code == 200, resp.text
    saved = resp.json()
    assert len(saved["nodes"]) == 1 and saved["connections"] == []
    assert saved["view"]["contentRevision"] == 2 and saved["view"]["version"] != view["version"]
    stale = client.put(url, json=new, headers={"If-Match": view["version"]})
    assert stale.status_code == 412, "someone saved it in between"
    assert client.put(url, json=new, headers={"If-Match": saved["view"]["version"]}).status_code == 200


def test_a_created_view_links_to_views_and_is_not_filed(shop):
    client = shop.client
    view = _create(shop).json()
    source_id = shop.ids("views")["view1"]
    resp = client.post(f"{shop.base}/views/{view['id']}/nodes", json={
        "xmiIdentifier": "n-link", "type": "Label", "x": 0, "y": 0, "w": 10, "h": 10, "viewRefId": source_id})
    assert resp.status_code == 201, resp.text
    links = client.get(f"{shop.base}/views/{view['id']}/links").json()["outgoing"]
    assert [link["targetViewId"] for link in links] == [source_id]
    resp = client.post(f"{shop.base}/organizations", json={"refViewId": view["id"]})
    assert resp.status_code == 409 and "not filed" in resp.json()["message"]
    folder = client.post(f"{shop.base}/changes", json={"operations": [{"op": "createFolder", "ref": "f", "label": "Mine"}]})
    folder_id = folder.json()["results"][0]["id"]
    resp = client.post(f"{shop.base}/changes", json={"operations": [
        {"op": "fileItem", "item": {"kind": "view", "id": view["id"]}, "folderId": folder_id}]})
    assert resp.status_code == 409 and "not filed" in resp.json()["message"]


def test_views_in_the_changes(shop):
    client = shop.client
    e = shop.ids("elements")
    resp = client.post(f"{shop.base}/changes", json={"operations": [
        {"op": "createView", "ref": "v", "name": "Planned",
         "content": {"nodes": [{"ref": "a", "elementId": e["ba1"], "x": 0, "y": 0, "w": 120, "h": 55}]},
         "properties": {"Status": "draft"}},
        {"op": "updateView", "view": {"ref": "v"}, "documentation": "For the review"},
    ]})
    assert resp.status_code == 200, resp.text
    first = resp.json()["results"][0]
    assert first["nodes"] == 1
    view = client.get(f"{shop.base}/views/{first['id']}").json()
    assert (view["origin"], view["documentation"]) == ("created", "For the review")
    assert [p["value"] for p in view["properties"]] == ["draft"]
    resp = client.post(f"{shop.base}/changes", json={"operations": [
        {"op": "deleteView", "view": {"id": view["id"]}, "expectedVersion": view["version"]}]})
    assert resp.status_code == 200, resp.text
    assert client.get(f"{shop.base}/views/{view['id']}").status_code == 404


# ---------------------------------------------------------------------------
# Updates from the source
# ---------------------------------------------------------------------------

def test_an_update_from_the_source_keeps_the_created_views(shop):
    client = shop.client
    view = _create(shop).json()
    client.post(f"{shop.base}/changes", json={"operations": [
        {"op": "setProperty", "owner": {"kind": "view", "id": view["id"]}, "name": "Owner", "value": "me"}]})

    # the new version: no grouping, and relation-2 now goes from the buyer to the customer
    resp = _import(client, _xml(grouping=False, association_to="ba1"), replace="true")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    created = body["changes"]["createdViews"]
    assert created["kept"] == 1 and created["adopted"] == []
    [affected] = created["affected"]
    assert affected["id"] == view["id"]
    assert {(x["xmiIdentifier"], x["reason"]) for x in affected["lost"]} == {("grouping1", "gone"), ("relation-2", "ends changed")}
    assert any("Created view 'My view'" in w for w in body["warnings"])
    assert body["changes"]["views"]["kept"] == 1, "the source's views only"

    again = client.get(f"{shop.base}/views/{view['id']}").json()
    assert again["origin"] == "created" and again["createdBy"] == "default"
    assert {x["xmiIdentifier"] for x in again["lost"]} == {"grouping1", "relation-2"}
    assert [p["value"] for p in again["properties"]] == ["me"]
    content = client.get(f"{shop.base}/views/{view['id']}/content").json()
    e = shop.ids("elements")
    shown = {n["elementRefId"] for n in _flat(content["nodes"]) if n["elementRefId"]}
    assert shown == {e["ba1"], e["br1"], e["loc1"]}
    customer = next(n for n in content["nodes"] if n["elementRefId"] == e["ba1"])
    assert customer["parentNodeId"] is None, "moved up out of the grouping that went"
    assert len(content["connections"]) == 1 and content["connections"][0]["relationshipRefId"] == shop.ids("relationships")["relation-1"]
    assert content["connections"][0]["bendpoints"] == [{"x": 200, "y": 60}]
    note = next(n for n in content["nodes"] if n["type"] == "Label")
    assert note["label"] == "A note"
    history = client.get(f"{shop.base}/history", params={"kind": "model"}).json()["items"]
    assert history[0]["op"] == "replace" and history[0]["after"]["createdViews"] == {"kept": 1, "adopted": 0, "affected": 1}

    # saving the view clears what was lost
    saved = client.put(f"{shop.base}/views/{view['id']}/content", json={"nodes": []}).json()
    assert saved["view"]["lost"] is None


def test_a_dry_run_says_what_would_happen_to_the_created_views(shop):
    client = shop.client
    view = _create(shop).json()
    resp = _import(client, _xml(grouping=False), replace="true", dryRun="true")
    assert resp.status_code == 200, resp.text
    [affected] = resp.json()["changes"]["createdViews"]["affected"]
    assert [x["xmiIdentifier"] for x in affected["lost"]] == ["grouping1"]
    assert client.get(f"{shop.base}/views/{view['id']}").json()["lost"] is None, "nothing stored"


def test_the_export_holds_the_created_views_only_on_request_and_comes_back_adopted(shop):
    client = shop.client
    view = _create(shop).json()
    plain = client.get(f"{shop.base}/export")
    assert view["xmiIdentifier"].encode() not in plain.content
    full = client.get(f"{shop.base}/export", params={"include": "created"})
    assert full.status_code == 200
    root = etree.fromstring(full.content)
    ns = {"a": _NS}
    exported = root.find(f".//a:view[@identifier='{view['xmiIdentifier']}']", ns)
    assert exported is not None
    labels = [lbl.text for lbl in root.findall(".//a:organizations//a:label", ns)]
    assert "Views created in ArchiMate Tools" in labels
    definition = root.find(".//a:propertyDefinition[a:name='ArchiMate Tools origin']", ns)
    ref = definition.get("identifier")
    assert exported.find(f"a:properties/a:property[@propertyDefinitionRef='{ref}']/a:value", ns).text == "created"
    assert client.get(f"{shop.base}/export", params={"include": "nothing"}).status_code == 422

    # taken into Archi and back as the source: the source's version takes its place
    resp = _import(client, full.content, replace="true")
    assert resp.status_code == 200, resp.text
    adopted = resp.json()["changes"]["createdViews"]["adopted"]
    assert [a["xmiIdentifier"] for a in adopted] == [view["xmiIdentifier"]]
    now = client.get(f"{shop.base}/views", params={"origin": "source"}).json()["items"]
    assert view["xmiIdentifier"] in {v["xmiIdentifier"] for v in now}
    assert client.get(f"{shop.base}/views", params={"origin": "created"}).json()["total"] == 0


# ---------------------------------------------------------------------------
# Linked models
# ---------------------------------------------------------------------------

@pytest.fixture()
def linked(client, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "linked_files_dirs", str(tmp_path))
    monkeypatch.setattr(settings, "archi_path", str(tmp_path / "no-archi.exe"))
    monkeypatch.setattr(model_links, "require_archi", archi_cli.require_archi)
    path = tmp_path / "Shop.xml"
    path.write_bytes(_xml())
    resp = client.post("/api/v2/models/linked", json={"path": str(path)})
    assert resp.status_code == 201, resp.text
    return Shop(client, resp.json()["model"]), path


def test_a_linked_model_takes_created_views(linked):
    shop, path = linked
    client = shop.client
    resp = _create(shop)
    assert resp.status_code == 201, resp.text
    view = resp.json()
    assert client.put(f"{shop.base}/views/{view['id']}", json={"name": "Renamed"}).status_code == 200
    resp = client.post(f"{shop.base}/changes", json={"operations": [{"op": "createView", "name": "Second"}]})
    assert resp.status_code == 200, resp.text
    # the rest stays read-only
    resp = client.post(f"{shop.base}/changes", json={"operations": [
        {"op": "createView", "name": "Third"}, {"op": "createElement", "type": "BusinessActor", "name": "X"}]})
    assert resp.status_code == 409 and "Operation 2 (createElement)" in resp.json()["message"]
    element = shop.ids("elements")["ba1"]
    assert client.put(f"{shop.base}/elements/{element}", json={"name": "Y"}).status_code == 409
    source = shop.ids("views")["view1"]
    assert client.put(f"{shop.base}/views/{source}", json={"name": "Y"}).status_code == 409

    # the update from the file keeps them
    path.write_bytes(_xml(grouping=False))
    update = client.post(f"{shop.base}/link/update")
    assert update.status_code == 200, update.text
    assert update.json()["changes"]["createdViews"]["kept"] == 2
    assert "Created view 'Renamed'" in client.get(f"{shop.base}/link").json()["lastMessage"]
    assert {v["name"] for v in client.get(f"{shop.base}/views", params={"origin": "created"}).json()["items"]} == {"Renamed", "Second"}


def test_an_update_keeps_the_drill_down_links_of_a_created_view(shop):
    client = shop.client
    other = client.post(f"{shop.base}/views", json={"name": "Detail"}).json()
    content = {"nodes": [
        {"ref": "to-source", "type": "Label", "label": "Source", "viewId": shop.ids("views")["view1"], "x": 0, "y": 0, "w": 90, "h": 30},
        {"ref": "to-detail", "type": "Label", "label": "Detail", "viewId": other["id"], "x": 0, "y": 50, "w": 90, "h": 30},
    ]}
    view = client.post(f"{shop.base}/views", json={"name": "Index", "content": content}).json()
    resp = _import(client, _xml(name="Shop 2"), replace="true")
    assert resp.status_code == 200, resp.text
    nodes = client.get(f"{shop.base}/views/{view['id']}/content").json()["nodes"]
    assert {n["label"]: n["viewRefId"] for n in nodes} == {"Source": shop.ids("views")["view1"], "Detail": other["id"]}
    assert client.get(f"{shop.base}/views/{view['id']}").json()["lost"] is None
