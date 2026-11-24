"""
Release 3.19.0: the snapshot of a part of a model (BR-24 of the ArchiMate Browser: an offline copy of a
folder or of some views), GET …/snapshot?folder=…&view=….
"""

from __future__ import annotations

from collections import Counter


def _folder(client, base: str, label: str) -> int:
    return next(f["id"] for f in client.get(f"{base}/organizations").json() if f.get("label") == label)


def _labels(nodes: list[dict]) -> list[str]:
    out = []
    for n in nodes:
        if n.get("label") is not None:
            out.append(n["label"])
        out += _labels(n.get("children") or [])
    return out


def _consistent(part: dict) -> None:
    """The part's statistics and property index are counted over the part."""
    stats = part["stats"]
    assert stats["elements"]["total"] == len(part["elements"])
    assert stats["elements"]["byType"] == dict(sorted(Counter(e["type"] for e in part["elements"]).items()))
    assert sum(stats["elements"]["byLayer"].values()) == len(part["elements"])
    assert stats["relationships"]["total"] == len(part["relationships"])
    assert stats["views"]["total"] == len(part["views"])
    counted = Counter()
    for e in part["elements"]:
        for p in e["properties"]:
            counted[p["propertyDefinitionId"]] += 1
    assert {i["definitionId"]: i["count"] for i in part["propertyIndex"]} == dict(counted)
    elements = {e["id"] for e in part["elements"]}
    ids = {r["id"] for r in part["relationships"]}
    for r in part["relationships"]:  # every kept relationship can be drawn
        for e, rel in (("sourceElementId", "sourceRelationshipId"), ("targetElementId", "targetRelationshipId")):
            assert (r[e] in elements) if r[e] is not None else (r[rel] in ids), r
    assert all(i["id"] in elements for i in part["quality"]["elementsInNoView"])


def test_a_folder_holds_what_is_filed_in_it_and_the_ends_of_its_relationships(client, synthetic):
    base = synthetic.base
    whole = client.get(f"{base}/snapshot").json()
    assert "scope" not in whole
    business = _folder(client, base, "Business")
    resp = client.get(f"{base}/snapshot", params={"folder": business})
    assert resp.status_code == 200, resp.text
    part = resp.json()
    assert part["scope"] == {"folderId": business, "viewIds": []}
    xmi = {e["xmiIdentifier"] for e in part["elements"]}
    filed = {"actor-customer", "role-clerk", "proc-order", "proc-invoice", "proc-ship", "svc-ordering", "obj-order",
             "junc-and", "junc-or"}
    assert filed <= xmi, "everything filed in it, its sub-folder Junctions too"
    assert "app-orphan" not in xmi
    assert len(part["elements"]) < len(whole["elements"])
    # the folder tree: Business with Junctions; a folder only on the way to something kept
    labels = _labels(part["organizations"])
    assert "Business" in labels and "Junctions" in labels
    assert len(labels) < len(_labels(whole["organizations"]))
    assert part["views"] == [] and part["viewContents"] == {}
    _consistent(part)
    assert part["model"] == whole["model"] and part["propertyDefinitions"] == whole["propertyDefinitions"]


def test_views_hold_what_they_show(client, synthetic):
    base = synthetic.base
    overview = synthetic.views["v-overview"]
    part = client.get(f"{base}/snapshot", params={"view": overview}).json()
    assert [v["id"] for v in part["views"]] == [overview]
    assert list(part["viewContents"]) == [str(overview)]
    shown = set()

    def walk(nodes):
        for n in nodes:
            if n.get("elementRefId") is not None:
                shown.add(n["elementRefId"])
            walk(n.get("children") or [])

    walk(part["viewContents"][str(overview)]["nodes"])
    assert shown <= {e["id"] for e in part["elements"]}
    drawn = {c["relationshipRefId"] for c in part["viewContents"][str(overview)]["connections"] if c.get("relationshipRefId")}
    assert drawn <= {r["id"] for r in part["relationships"]}
    _consistent(part)
    # a folder and views together
    both = client.get(f"{base}/snapshot", params={"folder": _folder(client, base, "Business"), "view": [overview]}).json()
    assert {e["id"] for e in part["elements"]} <= {e["id"] for e in both["elements"]}
    assert both["scope"]["viewIds"] == [overview]


def test_an_unknown_folder_or_view_is_404_and_the_etag_depends_on_the_part(client, synthetic):
    base = synthetic.base
    assert client.get(f"{base}/snapshot", params={"folder": 999999}).status_code == 404
    assert client.get(f"{base}/snapshot", params={"view": 999999}).status_code == 404
    whole = client.get(f"{base}/snapshot")
    part = client.get(f"{base}/snapshot", params={"view": synthetic.views["v-overview"]})
    assert whole.headers["etag"] != part.headers["etag"]
    again = client.get(f"{base}/snapshot", params={"view": synthetic.views["v-overview"]}, headers={"If-None-Match": part.headers["etag"]})
    assert again.status_code == 304
