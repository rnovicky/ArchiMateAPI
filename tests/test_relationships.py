"""
Relationship CRUD. These tests relate business actors with every kind of relationship, ArchiMate's
rules aside: they run with RELATIONSHIP_RULES=lenient (the rules are tested in test_v38.py).
"""

import pytest

from app.config import settings


@pytest.fixture(autouse=True)
def _lenient(monkeypatch):
    monkeypatch.setattr(settings, "relationship_rules", "lenient")


def _create_element(client, model_id, xmi_id, name):
    return client.post(
        f"/api/v2/models/{model_id}/elements",
        json={"xmiIdentifier": xmi_id, "type": "BusinessActor", "name": name},
    ).json()


def test_create_relationship(client, model):
    a = _create_element(client, model["id"], "a", "A")
    b = _create_element(client, model["id"], "b", "B")
    resp = client.post(
        f"/api/v2/models/{model['id']}/relationships",
        json={
            "xmiIdentifier": "rel-1",
            "type": "Serving",
            "sourceElementId": a["id"],
            "targetElementId": b["id"],
            "name": "serves",
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["type"] == "Serving"
    assert body["sourceElementId"] == a["id"]
    assert body["targetElementId"] == b["id"]


def test_create_access_relationship_with_access_type(client, model):
    a = _create_element(client, model["id"], "a", "A")
    b = _create_element(client, model["id"], "b", "B")
    resp = client.post(
        f"/api/v2/models/{model['id']}/relationships",
        json={
            "xmiIdentifier": "rel-access",
            "type": "Access",
            "sourceElementId": a["id"],
            "targetElementId": b["id"],
            "accessType": "ReadWrite",
        },
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["accessType"] == "ReadWrite"


def test_list_relationships_filters(client, model):
    a = _create_element(client, model["id"], "a", "A")
    b = _create_element(client, model["id"], "b", "B")
    c = _create_element(client, model["id"], "c", "C")
    client.post(
        f"/api/v2/models/{model['id']}/relationships",
        json={"xmiIdentifier": "r1", "type": "Serving", "sourceElementId": a["id"], "targetElementId": b["id"]},
    )
    client.post(
        f"/api/v2/models/{model['id']}/relationships",
        json={"xmiIdentifier": "r2", "type": "Triggering", "sourceElementId": a["id"], "targetElementId": c["id"]},
    )

    resp = client.get(f"/api/v2/models/{model['id']}/relationships", params={"type": "Triggering"})
    items = resp.json()["items"]
    assert len(items) == 1
    assert items[0]["xmiIdentifier"] == "r2"

    resp = client.get(f"/api/v2/models/{model['id']}/relationships", params={"sourceElementId": a["id"]})
    assert resp.json()["total"] == 2

    resp = client.get(f"/api/v2/models/{model['id']}/relationships", params={"targetElementId": b["id"]})
    assert resp.json()["total"] == 1


def test_update_relationship(client, model):
    a = _create_element(client, model["id"], "a", "A")
    b = _create_element(client, model["id"], "b", "B")
    rel = client.post(
        f"/api/v2/models/{model['id']}/relationships",
        json={"xmiIdentifier": "r1", "type": "Serving", "sourceElementId": a["id"], "targetElementId": b["id"]},
    ).json()
    resp = client.put(
        f"/api/v2/models/{model['id']}/relationships/{rel['id']}",
        json={"name": "renamed"},
    )
    assert resp.status_code == 200
    assert resp.json()["name"] == "renamed"


def test_delete_relationship(client, model):
    a = _create_element(client, model["id"], "a", "A")
    b = _create_element(client, model["id"], "b", "B")
    rel = client.post(
        f"/api/v2/models/{model['id']}/relationships",
        json={"xmiIdentifier": "r1", "type": "Serving", "sourceElementId": a["id"], "targetElementId": b["id"]},
    ).json()
    resp = client.delete(f"/api/v2/models/{model['id']}/relationships/{rel['id']}")
    assert resp.status_code == 204
    assert client.get(f"/api/v2/models/{model['id']}/relationships/{rel['id']}").status_code == 404


def test_duplicate_xmi_identifier_via_create_returns_409(client, model):
    """See IMPROVEMENTS.md BL-17."""
    a = _create_element(client, model["id"], "a", "A")
    b = _create_element(client, model["id"], "b", "B")
    payload = {"xmiIdentifier": "dup-1", "type": "Serving", "sourceElementId": a["id"], "targetElementId": b["id"]}
    resp1 = client.post(f"/api/v2/models/{model['id']}/relationships", json=payload)
    assert resp1.status_code == 201
    resp2 = client.post(f"/api/v2/models/{model['id']}/relationships", json=payload)
    assert resp2.status_code == 409


def test_create_relationship_with_missing_source_returns_404(client, model):
    b = _create_element(client, model["id"], "b", "B")
    resp = client.post(
        f"/api/v2/models/{model['id']}/relationships",
        json={"xmiIdentifier": "r1", "type": "Serving", "sourceElementId": 999999, "targetElementId": b["id"]},
    )
    # _validate_relationship_refs() checks each supplied FK with get_or_404
    # before the insert is attempted, so a missing reference is reported
    # precisely instead of surfacing as a 409 via commit_or_409 (IMPROVEMENTS.md
    # BL-17's residual imprecision, now resolved for this endpoint).
    assert resp.status_code == 404


def test_create_relationship_source_is_another_relationship(client, model):
    a = _create_element(client, model["id"], "a", "A")
    b = _create_element(client, model["id"], "b", "B")
    base_rel = client.post(
        f"/api/v2/models/{model['id']}/relationships",
        json={"xmiIdentifier": "base", "type": "Assignment", "sourceElementId": a["id"], "targetElementId": b["id"]},
    ).json()
    resp = client.post(
        f"/api/v2/models/{model['id']}/relationships",
        json={
            "xmiIdentifier": "derived",
            "type": "Association",
            "sourceRelationshipId": base_rel["id"],
            "targetElementId": b["id"],
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["sourceRelationshipId"] == base_rel["id"]
    assert body["sourceElementId"] is None
    assert body["targetElementId"] == b["id"]


def test_create_relationship_requires_exactly_one_source(client, model):
    a = _create_element(client, model["id"], "a", "A")
    b = _create_element(client, model["id"], "b", "B")
    base_rel = client.post(
        f"/api/v2/models/{model['id']}/relationships",
        json={"xmiIdentifier": "base", "type": "Assignment", "sourceElementId": a["id"], "targetElementId": b["id"]},
    ).json()

    # Neither set.
    resp = client.post(
        f"/api/v2/models/{model['id']}/relationships",
        json={"xmiIdentifier": "r-neither", "type": "Association", "targetElementId": b["id"]},
    )
    assert resp.status_code == 400

    # Both set.
    resp = client.post(
        f"/api/v2/models/{model['id']}/relationships",
        json={
            "xmiIdentifier": "r-both",
            "type": "Association",
            "sourceElementId": a["id"],
            "sourceRelationshipId": base_rel["id"],
            "targetElementId": b["id"],
        },
    )
    assert resp.status_code == 400


def test_update_relationship_switches_source_from_element_to_relationship(client, model):
    a = _create_element(client, model["id"], "a", "A")
    b = _create_element(client, model["id"], "b", "B")
    base_rel = client.post(
        f"/api/v2/models/{model['id']}/relationships",
        json={"xmiIdentifier": "base", "type": "Assignment", "sourceElementId": a["id"], "targetElementId": b["id"]},
    ).json()
    rel = client.post(
        f"/api/v2/models/{model['id']}/relationships",
        json={"xmiIdentifier": "r1", "type": "Association", "sourceElementId": a["id"], "targetElementId": b["id"]},
    ).json()

    # Setting sourceRelationshipId alone must implicitly clear sourceElementId.
    resp = client.put(
        f"/api/v2/models/{model['id']}/relationships/{rel['id']}",
        json={"sourceRelationshipId": base_rel["id"]},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["sourceRelationshipId"] == base_rel["id"]
    assert body["sourceElementId"] is None


def test_delete_relationship_cascades_to_dependent_relationships(client, model):
    """Deleting a relationship that is itself the source/target of another
    relationship cascades (ondelete=CASCADE on the self-referential FK)."""
    a = _create_element(client, model["id"], "a", "A")
    b = _create_element(client, model["id"], "b", "B")
    base_rel = client.post(
        f"/api/v2/models/{model['id']}/relationships",
        json={"xmiIdentifier": "base", "type": "Assignment", "sourceElementId": a["id"], "targetElementId": b["id"]},
    ).json()
    derived_rel = client.post(
        f"/api/v2/models/{model['id']}/relationships",
        json={
            "xmiIdentifier": "derived",
            "type": "Association",
            "sourceRelationshipId": base_rel["id"],
            "targetElementId": b["id"],
        },
    ).json()

    resp = client.delete(f"/api/v2/models/{model['id']}/relationships/{base_rel['id']}")
    assert resp.status_code == 204
    assert client.get(f"/api/v2/models/{model['id']}/relationships/{derived_rel['id']}").status_code == 404
