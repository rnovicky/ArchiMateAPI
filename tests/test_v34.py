"""
Release 3.4.0: the metamodel the API uses (BL-50).

GET /api/v2/metamodel gives the layers with their element types, the
relationship types, and the impact analysis's defaults; fixed data the
ArchiMate MCP server serves to assistants.
"""

from __future__ import annotations

from app.schemas.enums import ElementType, RelationshipType
from app.services.graph import DEFAULT_IMPACT_TYPES, PROPAGATION
from app.services.layers import LAYER_OF

from .conftest import READER_KEY


def test_metamodel(client):
    body = client.get("/api/v2/metamodel").json()
    layers = {layer["key"]: layer for layer in body["layers"]}
    assert list(layers) == ["Strategy", "Business", "Application", "Technology", "Physical", "Motivation",
                            "ImplementationMigration", "Other"]
    assert layers["ImplementationMigration"]["label"] == "Implementation & Migration"
    by_type = {t: key for key, layer in layers.items() for t in layer["elementTypes"]}
    assert by_type == LAYER_OF and set(by_type) == {t.value for t in ElementType}
    assert body["relationshipTypes"] == [t.value for t in RelationshipType]
    assert body["impact"]["propagation"] == {**{t.value: "both" for t in RelationshipType}, **PROPAGATION}
    assert body["impact"]["defaultRelationshipTypes"] == list(DEFAULT_IMPACT_TYPES)


def test_any_key_may_read_it(client):
    assert client.get("/api/v2/metamodel", headers={"X-API-Key": READER_KEY}).status_code == 200
    assert client.get("/api/v2/metamodel", headers={"X-API-Key": "wrong"}).status_code == 401
