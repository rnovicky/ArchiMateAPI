"""
Release 3.10.0:

* BL-52, folders in POST /api/v2/models/{id}/changes: createFolder,
  updateFolder, deleteFolder, and `folderRef` to a folder made earlier in the
  same request.
* BL-36, what a replace changes: `addedItems` and `removedItems` with types and
  names, and `changed`, the kept concepts that differ.
"""

from __future__ import annotations

from .test_v23 import replace


def _changes(client, model_id, *operations):
    return client.post(f"/api/v2/models/{model_id}/changes", json={"operations": list(operations)})


def _folder(client, model_id, label, parent=None):
    return client.post(f"/api/v2/models/{model_id}/organizations",
                       json={"label": label, **({"parentId": parent} if parent else {})}).json()["id"]


def _path(client, model_id, kind, item_id):
    return [f["label"] for f in client.get(f"/api/v2/models/{model_id}/{kind}s/{item_id}/folder").json()]


def test_a_new_folder_and_its_content_in_one_request(client, model):
    mid = model["id"]
    application = _folder(client, mid, "Application")
    resp = _changes(client, mid,
                    {"op": "createFolder", "ref": "data", "label": "Data", "parent": {"id": application},
                     "documentation": "Stores."},
                    {"op": "createFolder", "ref": "old", "label": "Old", "parent": {"ref": "data"}},
                    {"op": "createElement", "ref": "order", "type": "DataObject", "name": "Order", "folderRef": "data"},
                    {"op": "createElement", "ref": "bill", "type": "DataObject", "name": "Bill", "folderId": application},
                    {"op": "fileItem", "item": {"ref": "bill"}, "folderRef": "old"},
                    {"op": "createFolder", "label": "Archive"})
    assert resp.status_code == 200, resp.text
    data, old, order, bill, archive = (r["id"] for r in resp.json()["results"] if r["op"] != "fileItem")
    assert resp.json()["results"][0]["xmiIdentifier"].startswith("id-")
    assert _path(client, mid, "element", order) == ["Application", "Data"]
    assert _path(client, mid, "element", bill) == ["Application", "Data", "Old"]
    node = client.get(f"/api/v2/models/{mid}/organizations/{data}").json()
    assert node["documentation"] == "Stores." and node["parentId"] == application
    top = [n["label"] for n in client.get(f"/api/v2/models/{mid}/organizations", params={"foldersOnly": "true"}).json()]
    assert top == ["Application", "Archive"], "a folder without a parent is at the top level, after the others"


def test_update_folder_renames_moves_and_refuses_cycles_and_twins(client, model):
    mid = model["id"]
    business = _folder(client, mid, "Business")
    processes = _folder(client, mid, "Processes", business)
    inner = _folder(client, mid, "Inner", processes)
    other = _folder(client, mid, "Other")
    resp = _changes(client, mid, {"op": "updateFolder", "folder": {"id": processes}, "label": "Process areas",
                                  "parent": {"id": other}, "documentation": "Moved."})
    assert resp.status_code == 200, resp.text
    assert resp.json()["results"][0]["before"]["label"] == "Processes"
    assert resp.json()["results"][0]["before"]["parentId"] == business
    node = client.get(f"/api/v2/models/{mid}/organizations/{processes}").json()
    assert (node["label"], node["parentId"], node["documentation"]) == ("Process areas", other, "Moved.")
    assert [c["id"] for c in node["children"]] == [inner], "it moves with its content"

    to_top = _changes(client, mid, {"op": "updateFolder", "folder": {"id": inner}, "parent": None})
    assert to_top.status_code == 200, to_top.text
    assert client.get(f"/api/v2/models/{mid}/organizations/{inner}").json()["parentId"] is None

    cycle = _changes(client, mid, {"op": "updateFolder", "folder": {"id": other}, "parent": {"id": processes}})
    assert cycle.status_code == 422 and "Operation 1 (updateFolder)" in cycle.json()["message"]
    twin = _changes(client, mid, {"op": "createFolder", "label": "business"})
    assert twin.status_code == 409 and "already" in twin.json()["message"]
    renamed_twin = _changes(client, mid, {"op": "updateFolder", "folder": {"id": other}, "label": "Business "})
    assert renamed_twin.status_code == 409


def test_delete_folder_only_when_empty_or_with_its_content_moved(client, model):
    mid = model["id"]
    application, archive = _folder(client, mid, "Application"), _folder(client, mid, "Archive")
    data = _folder(client, mid, "Data", application)
    sub = _folder(client, mid, "Sub", data)
    made = _changes(client, mid, {"op": "createElement", "type": "DataObject", "name": "Order", "folderId": data}).json()
    order = made["results"][0]["id"]
    refused = _changes(client, mid, {"op": "deleteFolder", "folder": {"id": data}})
    assert refused.status_code == 409 and "not empty" in refused.json()["message"]
    into_itself = _changes(client, mid, {"op": "deleteFolder", "folder": {"id": data}, "moveContentsTo": {"id": sub}})
    assert into_itself.status_code == 422
    resp = _changes(client, mid, {"op": "deleteFolder", "folder": {"id": data}, "moveContentsTo": {"id": archive}})
    assert resp.status_code == 200, resp.text
    assert resp.json()["results"][0]["moved"] == {"to": archive, "entries": 2}
    assert client.get(f"/api/v2/models/{mid}/organizations/{data}").status_code == 404
    assert _path(client, mid, "element", order) == ["Archive"], "the element stays, filed where its folder's content went"
    assert client.get(f"/api/v2/models/{mid}/organizations/{sub}").json()["parentId"] == archive
    empty = _changes(client, mid, {"op": "deleteFolder", "folder": {"id": application}})
    assert empty.status_code == 200, empty.text


def test_folder_refs_are_checked_and_a_failure_undoes_the_new_folders(client, model):
    mid = model["id"]
    before = client.get(f"/api/v2/models/{mid}/organizations").json()
    resp = _changes(client, mid,
                    {"op": "createFolder", "ref": "f", "label": "F"},
                    {"op": "createElement", "ref": "e", "type": "BusinessActor", "name": "A", "folderRef": "f"},
                    {"op": "fileItem", "item": {"ref": "e"}, "folderRef": "e"})
    assert resp.status_code == 422 and "'e' is a element, not a folder" in resp.json()["message"]
    assert client.get(f"/api/v2/models/{mid}/organizations").json() == before
    both = _changes(client, mid, {"op": "fileItem", "item": {"id": 1}})
    assert both.status_code == 422, "fileItem needs folderId or folderRef"


SMALL = """<?xml version="1.0" encoding="UTF-8"?>
<model xmlns="http://www.opengroup.org/xsd/archimate/3.0/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" identifier="id-bl36" version="1.0">
  <name xml:lang="en">Replace names</name>
  <elements>
    <element identifier="e-crm" xsi:type="ApplicationComponent"><name xml:lang="en">{crm}</name>{prop}</element>
    <element identifier="e-sell" xsi:type="BusinessProcess"><name xml:lang="en">Sell</name></element>
    {extra}
  </elements>
  <relationships>
    <relationship identifier="r-serves" source="e-crm" target="{target}" xsi:type="Serving"/>
  </relationships>
  <propertyDefinitions><propertyDefinition identifier="p-owner" type="string"><name xml:lang="en">Owner</name></propertyDefinition></propertyDefinitions>
</model>"""


def _small(crm="CRM", owner="Sales", extra="", target="e-sell"):
    prop = f'<properties><property propertyDefinitionRef="p-owner"><value xml:lang="en">{owner}</value></property></properties>'
    return SMALL.format(crm=crm, prop=prop, extra=extra, target=target).encode()


def test_a_replace_names_what_it_adds_removes_and_changes(client):
    first = _small(extra='<element identifier="e-old" xsi:type="BusinessActor"><name xml:lang="en">Old clerk</name></element>')
    assert replace(client, first).status_code == 201
    second = _small(crm="CRM 2", owner="Finance", target="e-new",
                    extra='<element identifier="e-new" xsi:type="BusinessService"><name xml:lang="en">Selling</name></element>')
    resp = replace(client, second, dryRun="true")
    assert resp.status_code == 200, resp.text
    elements = resp.json()["changes"]["elements"]
    assert elements["added"] == ["e-new"] and elements["removed"] == ["e-old"] and elements["kept"] == 2
    assert elements["addedItems"] == [{"xmiIdentifier": "e-new", "type": "BusinessService", "name": "Selling"}]
    assert elements["removedItems"] == [{"xmiIdentifier": "e-old", "type": "BusinessActor", "name": "Old clerk"}]
    assert elements["changed"] == [{"xmiIdentifier": "e-crm", "type": "ApplicationComponent", "name": "CRM 2", "fields": {
        "name": {"before": "CRM", "after": "CRM 2"},
        "properties": {"before": {"Owner (en)": "Sales"}, "after": {"Owner (en)": "Finance"}}}}]
    relationships = resp.json()["changes"]["relationships"]
    assert relationships["changed"] == [{"xmiIdentifier": "r-serves", "type": "Serving", "name": None, "fields": {
        "target": {"before": "e-sell", "after": "e-new"}}}]
    assert resp.json()["changes"]["views"]["changed"] == []
    done = replace(client, second)
    assert done.status_code == 200 and done.json()["changes"] == resp.json()["changes"], "the dry run said it"
