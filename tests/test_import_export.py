"""
XMI import/export tests.

Fixtures under tests/fixtures/ are the same five sample files used
throughout this project's manual development testing (see api/README.md).
They are vendored into the test suite for the same reason the XSDs were
vendored into api/xsd/: a test suite should be runnable from a clean
checkout of this repo alone.
"""

import pytest

from .conftest import FIXTURES_DIR

SAMPLE_FILES = [
    "Basic_Model.xml",
    "Basic_Model_Organization.xml",
    "Basic_Model_Properties.xml",
    "Basic_Model_Metadata.xml",
    "Basic_Model_View.xml",
]


def _import_bytes(client, xml_bytes: bytes, filename: str = "model.xml"):
    return client.post(
        "/api/v2/models/import",
        files={"file": (filename, xml_bytes, "application/xml")},
    )


def _import_file(client, filename: str):
    xml_bytes = (FIXTURES_DIR / filename).read_bytes()
    return _import_bytes(client, xml_bytes, filename)


def _counts(client, model_id: int) -> dict:
    return {
        "elements": client.get(f"/api/v2/models/{model_id}/elements", params={"limit": 200}).json()["total"],
        "relationships": client.get(f"/api/v2/models/{model_id}/relationships", params={"limit": 200}).json()["total"],
        "propdefs": client.get(f"/api/v2/models/{model_id}/property-definitions", params={"limit": 200}).json()["total"],
        "model_props": client.get(f"/api/v2/models/{model_id}/properties", params={"limit": 200}).json()["total"],
        "org_roots": len(client.get(f"/api/v2/models/{model_id}/organizations").json()),
        "metadata": len(client.get(f"/api/v2/models/{model_id}/metadata").json()),
        "views": client.get(f"/api/v2/models/{model_id}/views", params={"limit": 200}).json()["total"],
    }


@pytest.mark.parametrize("filename", SAMPLE_FILES)
def test_import_sample_file(client, filename):
    resp = _import_file(client, filename)
    assert resp.status_code == 201, resp.text
    body = resp.json()["model"]
    assert body["id"] > 0
    assert body["xmiIdentifier"]


def test_import_duplicate_xmi_identifier_returns_409(client):
    resp1 = _import_file(client, "Basic_Model.xml")
    assert resp1.status_code == 201
    resp2 = _import_file(client, "Basic_Model.xml")
    assert resp2.status_code == 409


def test_import_malformed_xml_returns_422(client):
    resp = _import_bytes(client, b"<not><valid","broken.xml")
    assert resp.status_code == 422


def test_import_wrong_namespace_returns_422(client):
    resp = _import_bytes(client, b'<model xmlns="urn:not-archimate"/>', "wrong-ns.xml")
    assert resp.status_code == 422


def test_export_returns_xml(client):
    imported = _import_file(client, "Basic_Model.xml").json()["model"]
    resp = client.get(f"/api/v2/models/{imported['id']}/export")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/xml")
    assert imported["xmiIdentifier"].encode() in resp.content


def test_export_nonexistent_model_returns_404(client):
    resp = client.get("/api/v2/models/999999/export")
    assert resp.status_code == 404


@pytest.mark.parametrize("filename", SAMPLE_FILES)
def test_round_trip_import_export_reimport(client, filename):
    """Import -> export -> delete original -> re-import the exported bytes;
    entity counts must match exactly (no information loss)."""
    original = _import_file(client, filename).json()["model"]
    original_counts = _counts(client, original["id"])

    export_resp = client.get(f"/api/v2/models/{original['id']}/export")
    assert export_resp.status_code == 200
    exported_bytes = export_resp.content

    # Delete the original so the re-import doesn't collide on xmiIdentifier
    # (export re-emits the same identifier — see xmi_export.py).
    assert client.delete(f"/api/v2/models/{original['id']}").status_code == 204

    reimport_resp = _import_bytes(client, exported_bytes, filename)
    assert reimport_resp.status_code == 201, reimport_resp.text
    reimported = reimport_resp.json()["model"]

    reimport_counts = _counts(client, reimported["id"])
    assert reimport_counts == original_counts


def test_round_trip_preserves_view_node_and_connection_tree(client):
    """Deeper structural check for the views/nodes/connections/bendpoints path,
    beyond the flat entity-count comparison done by the parametrized test above."""
    original = _import_file(client, "Basic_Model_View.xml").json()["model"]

    views = client.get(f"/api/v2/models/{original['id']}/views").json()["items"]
    assert len(views) == 1
    view_id = views[0]["id"]
    original_tree = client.get(f"/api/v2/models/{original['id']}/views/{view_id}/nodes").json()
    original_connections = client.get(
        f"/api/v2/models/{original['id']}/views/{view_id}/connections"
    ).json()["items"]

    export_resp = client.get(f"/api/v2/models/{original['id']}/export")
    assert b"<views>" in export_resp.content or b"<views " in export_resp.content

    client.delete(f"/api/v2/models/{original['id']}")
    reimported = _import_bytes(client, export_resp.content, "reexported.xml").json()["model"]

    new_views = client.get(f"/api/v2/models/{reimported['id']}/views").json()["items"]
    assert len(new_views) == 1
    new_view_id = new_views[0]["id"]
    new_tree = client.get(f"/api/v2/models/{reimported['id']}/views/{new_view_id}/nodes").json()
    new_connections = client.get(
        f"/api/v2/models/{reimported['id']}/views/{new_view_id}/connections"
    ).json()["items"]

    def _shape(nodes):
        """Structural shape independent of DB ids: (type, xmiIdentifier, sorted child shapes)."""
        return sorted(
            (n["type"], n["xmiIdentifier"], _shape(n["children"])) for n in nodes
        )

    assert _shape(original_tree) == _shape(new_tree)
    assert len(original_connections) == len(new_connections)
    assert [c["type"] for c in original_connections] == [c["type"] for c in new_connections]
    assert [len(c["bendpoints"]) for c in original_connections] == [
        len(c["bendpoints"]) for c in new_connections
    ]


def test_import_relationship_with_relationship_as_source(client):
    """A relationship's source/target may reference another relationship,
    not just an element — a valid xs:IDREF combination the XSD allows (see
    xmi-basic-description.md §3). The fixture declares the referencing
    relationship before the one it references, to also exercise
    order-independent resolution on import."""
    imported = _import_file(client, "Relationship_To_Relationship.xml").json()["model"]
    rels = client.get(
        f"/api/v2/models/{imported['id']}/relationships", params={"limit": 200}
    ).json()["items"]
    assert len(rels) == 2

    base = next(r for r in rels if r["xmiIdentifier"] == "base-rel")
    derived = next(r for r in rels if r["xmiIdentifier"] == "derived-rel")
    assert base["sourceRelationshipId"] is None
    assert derived["sourceRelationshipId"] == base["id"]
    assert derived["sourceElementId"] is None
    assert derived["targetRelationshipId"] is None  # target is req1, an element


def test_round_trip_relationship_to_relationship(client):
    original = _import_file(client, "Relationship_To_Relationship.xml").json()["model"]
    export_resp = client.get(f"/api/v2/models/{original['id']}/export")
    assert export_resp.status_code == 200
    exported_bytes = export_resp.content

    client.delete(f"/api/v2/models/{original['id']}")
    reimported = _import_bytes(client, exported_bytes, "reexported.xml").json()["model"]

    rels = client.get(
        f"/api/v2/models/{reimported['id']}/relationships", params={"limit": 200}
    ).json()["items"]
    assert len(rels) == 2
    base = next(r for r in rels if r["xmiIdentifier"] == "base-rel")
    derived = next(r for r in rels if r["xmiIdentifier"] == "derived-rel")
    assert derived["sourceRelationshipId"] == base["id"]


def test_round_trip_preserves_multi_value_properties(client):
    original = _import_file(client, "Basic_Model_Properties.xml").json()["model"]
    original_props = client.get(f"/api/v2/models/{original['id']}/properties").json()["items"]

    export_resp = client.get(f"/api/v2/models/{original['id']}/export")
    client.delete(f"/api/v2/models/{original['id']}")
    reimported = _import_bytes(client, export_resp.content, "reexported.xml").json()["model"]
    new_props = client.get(f"/api/v2/models/{reimported['id']}/properties").json()["items"]

    def _shape(props):
        return sorted((p["propertyDefinitionName"], p["value"], p["lang"]) for p in props)

    assert _shape(original_props) == _shape(new_props)
