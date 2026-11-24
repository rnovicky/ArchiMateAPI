"""
Release 3.7.0: the relationships ArchiMate allows between two concepts (BL-51).

* GET /api/v2/metamodel/relationships: the table of Appendix B of the
  ArchiMate 3.2 specification, as Archi has it (app/data/relationships.xml).
* The quality report's check relationshipsNotAllowed.
"""

from __future__ import annotations

from app.config import settings
from app.schemas.enums import ElementType, RelationshipType
from app.services import rules

from .conftest import READER_KEY

URL = "/api/v2/metamodel/relationships"


def test_one_pair(client):
    body = client.get(URL, params={"source": "ApplicationComponent", "target": "DataObject"}).json()
    assert body == {"source": "ApplicationComponent", "target": "DataObject", "allowed": ["Access", "Association"]}
    assert client.get(URL, params={"source": "BusinessActor", "target": "BusinessRole"}).json()["allowed"] == [
        "Assignment", "Serving", "Triggering", "Flow", "Association"]
    # in the order of the relationship types of GET /metamodel
    order = [t.value for t in RelationshipType]
    allowed = client.get(URL, params={"source": "Grouping", "target": "Grouping"}).json()["allowed"]
    assert allowed == sorted(allowed, key=order.index)


def test_junctions_and_relationship_ends(client):
    # both junction types are Archi's Junction
    for junction in ("AndJunction", "OrJunction"):
        assert client.get(URL, params={"source": junction, "target": "Goal"}).json()["allowed"] == [
            "Realization", "Influence", "Association"]
    # a relationship as the end of another: a Grouping may aggregate it, anything may associate with it
    assert client.get(URL, params={"source": "Grouping", "target": "Relationship"}).json()["allowed"] == [
        "Composition", "Aggregation", "Association"]
    assert client.get(URL, params={"source": "BusinessActor", "target": "Relationship"}).json()["allowed"] == ["Association"]


def test_one_side_and_the_whole_table(client):
    targets = client.get(URL, params={"source": "Location"}).json()["targets"]
    assert targets["BusinessActor"] == client.get(URL, params={"source": "Location", "target": "BusinessActor"}).json()["allowed"]
    sources = client.get(URL, params={"target": "Relationship"}).json()["sources"]
    junctions = {"AndJunction", "OrJunction"}
    assert set(sources) == set(rules.CONCEPTS) - junctions - {"Relationship"},         "every element but a junction may at least associate with a relationship"
    table = client.get(URL).json()
    assert table["concepts"] == [t.value for t in ElementType] + ["Relationship"]
    assert set(table["rules"]) == set(table["concepts"])
    assert table["rules"]["ApplicationComponent"]["DataObject"] == ["Access", "Association"]
    # every element type is in Archi's table (the junctions as Junction)
    assert all(rules.table_concept(t) in rules.RULES for t in table["concepts"])


def test_unknown_concepts_are_refused(client):
    for params in ({"source": "Nonsense"}, {"target": "applicationcomponent"}):
        resp = client.get(URL, params=params)
        assert resp.status_code == 422
        assert resp.json()["code"] == "VALIDATION_ERROR"


def test_any_role(client):
    assert client.get(URL, headers={"X-API-Key": READER_KEY}).status_code == 200
    assert client.get(URL, headers={"X-API-Key": "wrong"}).status_code == 401


def test_quality_check_relationships_not_allowed(client, model, monkeypatch):
    monkeypatch.setattr(settings, "relationship_rules", "lenient")  # 3.8.0: otherwise refused when created
    mid = model["id"]
    made = {}
    for xmi, type_, name in (("actor", "BusinessActor", "Clerk"), ("role", "BusinessRole", "Cashier"),
                             ("goal", "Goal", "Faster"), ("group", "Grouping", "Front office")):
        made[xmi] = client.post(f"/api/v2/models/{mid}/elements",
                                json={"xmiIdentifier": xmi, "type": type_, "name": name}).json()["id"]

    def rel(xmi, type_, **ends):
        resp = client.post(f"/api/v2/models/{mid}/relationships", json={"xmiIdentifier": xmi, "type": type_, **ends})
        assert resp.status_code == 201, resp.text  # lenient keeps it: the report finds it
        return resp.json()["id"]

    ok = rel("r-ok", "Assignment", sourceElementId=made["actor"], targetElementId=made["role"])
    wrong = rel("r-wrong", "Composition", sourceElementId=made["goal"], targetElementId=made["actor"])
    on_rel = rel("r-on-rel", "Aggregation", sourceElementId=made["group"], targetRelationshipId=ok)
    wrong_on_rel = rel("r-wrong-on-rel", "Serving", sourceElementId=made["actor"], targetRelationshipId=ok)
    group = client.get(f"/api/v2/models/{mid}/analysis/quality", params={"checks": "relationshipsNotAllowed"}).json()[
        "checks"]["relationshipsNotAllowed"]
    found = {item["id"]: item for item in group["items"]}
    assert set(found) == {wrong, wrong_on_rel}
    assert ok not in found and on_rel not in found
    assert (found[wrong]["type"], found[wrong]["sourceType"], found[wrong]["targetType"]) == ("Composition", "Goal", "BusinessActor")
    assert (found[wrong_on_rel]["sourceType"], found[wrong_on_rel]["targetType"]) == ("BusinessActor", "Relationship")
    assert found[wrong]["sourceElementId"] == made["goal"], "the relationship's ends, as in the other relationship lists"


def test_the_synthetic_model_breaks_one_rule(synthetic):
    # its Influence from a goal onto an Association: a relationship on a relationship that ArchiMate allows
    # only for Association (and Aggregation or Composition from a Grouping)
    group = synthetic.client.get(f"/api/v2/models/{synthetic.id}/analysis/quality",
                                 params={"checks": "relationshipsNotAllowed"}).json()["checks"]["relationshipsNotAllowed"]
    assert [item["id"] for item in group["items"]] == [synthetic.relationships["r-infl-goal-assoc"]]
    assert (group["items"][0]["sourceType"], group["items"][0]["targetType"]) == ("Goal", "Relationship")
