"""
The synthetic test model (tests/fixtures/Synthetic_Model.xml) and the
optional real model. See "Test models" in PLAN.md.

The numbers asserted here are counted from the lists in
tests/fixtures/build_synthetic_model.py; they change only when that file does.
"""

import importlib.util

import pytest

from .conftest import FIXTURES_DIR

_spec = importlib.util.spec_from_file_location(
    "build_synthetic_model", FIXTURES_DIR / "build_synthetic_model.py"
)
generator = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(generator)


def _count_nodes(nodes):
    return sum(1 + _count_nodes(n.get("children", [])) for n in nodes)


N_ELEMENTS = len(generator.ELEMENTS)
N_RELATIONSHIPS = len(generator.RELATIONSHIPS)
N_VIEWS = len(generator.VIEWS)


def test_committed_file_is_what_the_generator_produces():
    committed = (FIXTURES_DIR / "Synthetic_Model.xml").read_bytes().replace(b"\r\n", b"\n")
    assert committed == generator.build(), (
        "Synthetic_Model.xml is out of date; run python tests/fixtures/build_synthetic_model.py"
    )


def test_generator_sizes_are_the_documented_ones():
    assert (N_ELEMENTS, N_RELATIONSHIPS, N_VIEWS) == (30, 31, 4)
    assert [_count_nodes(v["nodes"]) for v in generator.VIEWS] == [12, 10, 5, 0]
    assert [len(v["connections"]) for v in generator.VIEWS] == [7, 7, 2, 0]


def test_import(client, synthetic_model):
    base = f"/api/v2/models/{synthetic_model['id']}"
    assert synthetic_model["xmiIdentifier"] == "synthetic-model"
    assert client.get(f"{base}/elements").json()["total"] == N_ELEMENTS
    assert client.get(f"{base}/relationships").json()["total"] == N_RELATIONSHIPS
    assert client.get(f"{base}/property-definitions").json()["total"] == 3
    assert len(client.get(f"{base}/metadata").json()) == 1

    views = client.get(f"{base}/views").json()
    assert [v["name"] for v in views["items"]] == ["Overview", "Order Process", "Technology", "Empty View"]

    for view, spec in zip(views["items"], generator.VIEWS):
        tree = client.get(f"{base}/views/{view['id']}/nodes").json()

        def count(nodes):
            return sum(1 + count(n["children"]) for n in nodes)

        assert count(tree) == _count_nodes(spec["nodes"]), spec["id"]


def test_relationships_on_relationships_are_resolved_regardless_of_order(client, synthetic_model):
    base = f"/api/v2/models/{synthetic_model['id']}"
    rels = {r["xmiIdentifier"]: r for r in client.get(f"{base}/relationships").json()["items"]}
    flow, assoc, influence = (rels[k] for k in ("r-flow-shop-kafka", "r-assoc-req-flow", "r-infl-goal-assoc"))
    assert assoc["targetRelationshipId"] == flow["id"] and assoc["targetElementId"] is None
    assert influence["targetRelationshipId"] == assoc["id"]
    assert sum(1 for r in rels.values() if r["sourceRelationshipId"] or r["targetRelationshipId"]) == 2


def test_names_survive_the_round_trip(client, synthetic_model):
    base = f"/api/v2/models/{synthetic_model['id']}"
    exported = client.get(f"{base}/export").content.decode("utf-8")
    for name in ("Účtování objednávky", "Praha – centrála", "Discount 50% Engine", "legacy_batch", "Order process ↗"):
        assert name in exported


def test_reimporting_the_export_gives_the_same_sizes(client, synthetic_model):
    base = f"/api/v2/models/{synthetic_model['id']}"

    def sizes(model_id):
        b = f"/api/v2/models/{model_id}"
        return (
            client.get(f"{b}/elements").json()["total"],
            client.get(f"{b}/relationships").json()["total"],
            client.get(f"{b}/views").json()["total"],
            client.get(f"{b}/properties").json()["total"],
        )

    before = sizes(synthetic_model["id"])
    exported = client.get(f"{base}/export").content
    assert client.delete(base).status_code == 204
    again = client.post("/api/v2/models/import", files={"file": ("again.xml", exported, "application/xml")})
    assert again.status_code == 201, again.text
    assert sizes(again.json()["model"]["id"]) == before


@pytest.mark.real_model
def test_real_model_imports(client, real_model_xml):
    resp = client.post(
        "/api/v2/models/import",
        files={"file": (real_model_xml.name, real_model_xml.read_bytes(), "application/xml")},
    )
    assert resp.status_code == 201, resp.text[:500]
    base = f"/api/v2/models/{resp.json()['model']['id']}"
    assert client.get(f"{base}/elements", params={"limit": 1}).json()["total"] > 0
    assert client.get(f"{base}/views", params={"limit": 1}).json()["total"] > 0
