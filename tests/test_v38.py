"""
Release 3.8.0: what happens to a relationship ArchiMate does not allow (BL-51),
the setting RELATIONSHIP_RULES.

  strict         refused when created or updated; an import with one is refused
  strict-writes  refused when created or updated; an import keeps it, with a warning (default)
  lenient        kept everywhere, with a warning

The synthetic model has one such relationship: an Influence from a goal onto
an Association (r-infl-goal-assoc).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.config import settings

SYNTHETIC = Path(__file__).parent / "fixtures" / "Synthetic_Model.xml"
NOT_ALLOWED = "Relationship 'r-infl-goal-assoc': Influence from Goal to Relationship is not allowed by ArchiMate"


@pytest.fixture
def rules(monkeypatch):
    def set_mode(mode: str) -> None:
        monkeypatch.setattr(settings, "relationship_rules", mode)
    return set_mode


@pytest.fixture
def made(client, model):
    """Elements of the model to relate: an actor, a role, a goal."""
    mid = model["id"]
    ids = {}
    for xmi, type_ in (("actor", "BusinessActor"), ("role", "BusinessRole"), ("goal", "Goal")):
        ids[xmi] = client.post(f"/api/v2/models/{mid}/elements", json={"xmiIdentifier": xmi, "type": type_, "name": xmi}).json()["id"]
    ids["base"] = f"/api/v2/models/{mid}"
    return ids


def _relate(client, made, xmi, type_, source, target):
    return client.post(f"{made['base']}/relationships", json={
        "xmiIdentifier": xmi, "type": type_, "sourceElementId": made[source], "targetElementId": made[target]})


def _import(client, **params):
    return client.post("/api/v2/models/import", params=params,
                       files={"file": ("s.xml", SYNTHETIC.read_bytes(), "application/xml")})


def test_the_default_is_strict_writes():
    assert settings.model_fields["relationship_rules"].default == "strict-writes"


@pytest.mark.parametrize("mode", ["strict", "strict-writes"])
def test_create_is_refused_when_strict(client, made, rules, mode):
    rules(mode)
    resp = _relate(client, made, "r-bad", "Composition", "goal", "actor")
    assert resp.status_code == 422
    body = resp.json()
    assert body["code"] == "RELATIONSHIP_NOT_ALLOWED"
    assert f"RELATIONSHIP_RULES={mode}" in body["message"]
    assert body["details"] == [
        "Relationship 'r-bad': Composition from Goal to BusinessActor is not allowed by ArchiMate (allowed: Association)."]
    assert client.get(f"{made['base']}/relationships").json()["total"] == 0, "nothing stored"
    ok = _relate(client, made, "r-ok", "Assignment", "actor", "role")
    assert ok.status_code == 201 and "warnings" not in ok.json()


def test_create_is_kept_with_a_warning_when_lenient(client, made, rules):
    rules("lenient")
    resp = _relate(client, made, "r-bad", "Composition", "goal", "actor")
    assert resp.status_code == 201
    assert resp.json()["warnings"] == [
        "Relationship 'r-bad': Composition from Goal to BusinessActor is not allowed by ArchiMate (allowed: Association)."]


def test_update_of_type_or_ends(client, made, rules):
    ok = _relate(client, made, "r-ok", "Assignment", "actor", "role").json()
    url = f"{made['base']}/relationships/{ok['id']}"
    resp = client.put(url, json={"type": "Composition"})       # actor composed of a role: not allowed
    assert resp.status_code == 422 and resp.json()["code"] == "RELATIONSHIP_NOT_ALLOWED"
    resp = client.put(url, json={"sourceElementId": made["goal"]})  # a goal assigned to a role: not allowed
    assert resp.status_code == 422
    assert client.get(url).json()["type"] == "Assignment", "unchanged"
    assert client.put(url, json={"name": "plays"}).status_code == 200
    rules("lenient")
    resp = client.put(url, json={"type": "Composition"})
    assert resp.status_code == 200 and len(resp.json()["warnings"]) == 1


def test_a_stored_relationship_that_breaks_the_rules_is_edited_only_into_a_valid_one(client, made, rules):
    rules("lenient")
    bad = _relate(client, made, "r-bad", "Composition", "goal", "actor").json()
    rules("strict-writes")
    url = f"{made['base']}/relationships/{bad['id']}"
    assert client.put(url, json={"name": "renamed"}).status_code == 422, "kept as it is only by lenient"
    resp = client.put(url, json={"type": "Association"})
    assert resp.status_code == 200 and "warnings" not in resp.json()


def test_changing_an_element_type_is_checked_against_its_relationships(client, made, rules):
    _relate(client, made, "r-ok", "Assignment", "actor", "role")
    url = f"{made['base']}/elements/{made['role']}"
    resp = client.put(url, json={"type": "Goal"})  # an actor assigned to a goal: not allowed
    assert resp.status_code == 422
    body = resp.json()
    assert body["code"] == "RELATIONSHIP_NOT_ALLOWED" and "type to Goal" in body["message"]
    assert body["details"] == [
        "Relationship 'r-ok': Assignment from BusinessActor to Goal is not allowed by ArchiMate (allowed: Realization, Influence, Association)."]
    assert client.get(url).json()["type"] == "BusinessRole", "unchanged"
    resp = client.put(url, json={"type": "BusinessProcess"})  # an actor assigned to a process: allowed
    assert resp.status_code == 200 and "warnings" not in resp.json()
    assert client.put(url, json={"name": "renamed"}).status_code == 200, "a change without a new type is not checked"
    rules("lenient")
    resp = client.put(url, json={"type": "Goal"})
    assert resp.status_code == 200 and resp.json()["warnings"][0].startswith("Relationship 'r-ok': Assignment")


@pytest.mark.parametrize("mode", ["strict-writes", "lenient"])
def test_an_import_keeps_it_with_a_warning(client, rules, mode):
    rules(mode)
    resp = _import(client)
    assert resp.status_code == 201, resp.text
    assert [w for w in resp.json()["warnings"] if "not allowed by ArchiMate" in w][0].startswith(NOT_ALLOWED)


def test_an_import_is_refused_when_strict(client, rules):
    rules("strict")
    for params in ({"dryRun": "true"}, {}):
        resp = _import(client, **params)
        assert resp.status_code == 422, params
        body = resp.json()
        assert body["code"] == "RELATIONSHIP_NOT_ALLOWED"
        assert len(body["details"]) == 1 and body["details"][0].startswith(NOT_ALLOWED)
    assert client.get("/api/v2/models").json()["total"] == 0, "nothing stored"


def test_a_replace_is_refused_when_strict(client, rules):
    model = _import(client).json()["model"]
    rules("strict")
    resp = _import(client, replace="true", modelId=model["id"])
    assert resp.status_code == 422 and resp.json()["code"] == "RELATIONSHIP_NOT_ALLOWED"
    assert client.get(f"/api/v2/models/{model['id']}").json()["revision"] == model["revision"], "the model stays as it was"
