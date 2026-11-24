"""
app/services/graph.py against the ArchiMate Browser.

Every case of tests/fixtures/parity/synthetic_parity.json is computed again
by the graph module and compared: the browser's own code produced the file
(see tests/fixtures/parity/build_parity.py), so equal results mean the
helpers return what the browser shows today.
"""

import pytest

from app.database import SessionLocal
from app.schemas.enums import ElementType
from app.services import graph
from app.services.layers import LAYERS, LAYER_OF, types_in_layers

from .test_parity_fixture import PARITY

# The browser's layer keys -> the keys of the specification (appendix A).
LAYER_KEY = {
    "strategy": "Strategy", "business": "Business", "application": "Application",
    "technology": "Technology", "physical": "Physical", "motivation": "Motivation",
    "implementation": "ImplementationMigration", "other": "Other",
}


@pytest.fixture()
def g(synthetic):
    """The synthetic model with a graph reader on its own session."""
    db = SessionLocal()

    class Context:
        model = synthetic
        reader = graph.GraphReader(db, synthetic.id)
        e = synthetic.elements
        r = synthetic.relationships
        e_xmi = {v: k for k, v in synthetic.elements.items()}
        r_xmi = {v: k for k, v in synthetic.relationships.items()}

    try:
        yield Context
    finally:
        db.close()


def _filters(case) -> graph.Filters:
    element_types = None
    if case.get("elementTypes"):
        element_types = set(case["elementTypes"])
    if case.get("layers"):
        in_layers = types_in_layers(LAYER_KEY[key] for key in case["layers"])
        element_types = in_layers if element_types is None else element_types & in_layers
    return graph.Filters(
        element_types=None if element_types is None else frozenset(element_types),
        relationship_types=frozenset(case["relationshipTypes"]) if case.get("relationshipTypes") else None,
    )


def test_layers_are_the_browsers():
    assert set(PARITY["layers"]) == {t.value for t in ElementType}
    for element_type, key in PARITY["layers"].items():
        assert LAYER_OF[element_type] == LAYER_KEY[key], element_type
    assert list(LAYERS) == list(LAYER_KEY.values())


def test_default_impact_types_are_the_browsers():
    assert list(graph.DEFAULT_IMPACT_TYPES) == PARITY["defaultImpactTypes"]


def test_neighbourhoods(g):
    """HLP-1, rules 1 to 5: 300 cases, every element at 1, 2 and 3 hops in each direction."""
    assert len(PARITY["neighbourhoods"]) == 300
    for case in PARITY["neighbourhoods"]:
        filters = _filters(case)
        found, truncated = graph.neighbourhood(
            g.reader, [g.e[s] for s in case["seeds"]], case["depth"], direction=case["direction"], filters=filters
        )
        label = {k: case[k] for k in ("seeds", "depth", "direction", "elementTypes", "layers", "relationshipTypes")}
        assert not truncated
        assert sorted(g.e_xmi[i] for i in found) == case["elements"], label
        rels = graph.relationships_of(g.reader, found, filters.relationship_ok)
        assert sorted(g.r_xmi[rel.id] for rel in rels) == case["relationships"], label


def test_neighbourhood_distances(g):
    """The distance of an element is the smallest depth at which the browser first includes it."""
    for seed in g.e:
        found, _ = graph.neighbourhood(g.reader, [g.e[seed]], 3)
        for depth in (1, 2, 3):
            expected = next(
                c["elements"] for c in PARITY["neighbourhoods"]
                if c["seeds"] == [seed] and c["depth"] == depth and c["direction"] == "both"
                and not (c["elementTypes"] or c["layers"] or c["relationshipTypes"])
            )
            assert sorted(g.e_xmi[i] for i, d in found.items() if d <= depth) == expected, (seed, depth)


def test_relationships_of_a_set(g):
    """Rule 5, including chains of relationships on relationships."""
    for case in PARITY["relationshipsOfSets"]:
        types = case["relationshipTypes"]
        rels = graph.relationships_of(
            g.reader, [g.e[x] for x in case["elements"]], lambda rel: not types or rel.type in types
        )
        assert sorted(g.r_xmi[rel.id] for rel in rels) == case["relationships"], case["elements"]


def test_impact(g):
    """HLP-3: 194 cases; level, relationship followed and origin of every element reached."""
    assert len(PARITY["impacts"]) == 194
    for case in PARITY["impacts"]:
        reached, truncated = graph.impact(
            g.reader, [g.e[s] for s in case["starts"]],
            direction=case["direction"], types=case["types"], max_depth=case["maxDepth"],
        )
        label = (case["starts"], case["direction"], case["maxDepth"], case["types"])
        results = {
            g.e_xmi[r.element_id]: {"level": r.level, "via": g.r_xmi[r.via], "from": g.e_xmi[r.origin]}
            for r in reached
        }
        assert results == case["results"], label
        assert truncated == case["truncated"], label
        assert max([r.level for r in reached], default=0) == case["maxLevel"], label


def test_expansion_counts(g):
    """HLP-5: the explorer's "+N" per direction and per relationship type."""
    for case in PARITY["expansions"]:
        element = g.e[case["element"]]
        visible = {g.e[x] for x in case["visible"]}
        for direction, count in case["counts"].items():
            hidden = graph.hidden_neighbours(g.reader, element, visible, direction=direction)
            assert len(hidden) == count, (case["element"], direction)
        hidden = graph.hidden_neighbours(g.reader, element, visible)
        assert sorted(g.e_xmi[i] for i in hidden) == case["hidden"], case["element"]
        assert graph.hidden_by_type(g.reader, element, visible) == case["byType"], case["element"]


def test_nesting(g):
    """HLP-2: the browser's computeNesting, with and without Assignment."""
    for case in PARITY["nestings"]:
        ids = [g.e[x] for x in case["elements"]]
        rels = graph.relationships_of(g.reader, ids)
        types = graph.NESTING_TYPES if case["assignment"] else graph.NESTING_TYPES[:2]
        result = graph.nesting(g.reader, ids, rels, types)
        label = (case["elements"][:5], case["assignment"])
        assert {g.e_xmi[c]: g.e_xmi[p] for c, p in result.parent_of.items()} == case["parentOf"], label
        assert sorted(g.r_xmi[i] for i in result.nested) == case["nestedRelationships"], label
        assert sorted(g.r_xmi[i] for i in result.hidden) == case["ancestorRelationships"], label


def test_a_breadth_first_level_costs_a_fixed_number_of_queries(g):
    """Rule 6: reading is by batch, not by element."""
    from sqlalchemy import event

    from app.database import engine

    statements = []

    def record(_conn, _cursor, statement, *_rest):
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    try:
        found, _ = graph.neighbourhood(g.reader, [g.e["app-erp"]], 3)
    finally:
        event.remove(engine, "before_cursor_execute", record)
    assert len(found) == 17  # the browser gives 17 for app-erp at three hops
    # Per level: outgoing, incoming, relationship ends, element types; a few
    # more where a junction is reached. Far fewer than one per element.
    assert len(statements) <= 16, len(statements)
