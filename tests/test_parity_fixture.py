"""
tests/fixtures/parity/synthetic_parity.json holds what the ArchiMate Browser
computes for the synthetic model (see tests/fixtures/parity/build_parity.py).
The graph helpers are tested against it. These tests only make sure that the
file still belongs to the model it is used with.
"""

import hashlib
import json

from .conftest import FIXTURES_DIR

PARITY = json.loads((FIXTURES_DIR / "parity" / "synthetic_parity.json").read_text(encoding="utf-8"))


def test_fixture_was_made_from_the_current_synthetic_model():
    model = (FIXTURES_DIR / "Synthetic_Model.xml").read_bytes().replace(b"\r\n", b"\n")
    assert PARITY["syntheticModelSha256"] == hashlib.sha256(model).hexdigest(), (
        "Synthetic_Model.xml changed; run python tests/fixtures/parity/build_parity.py --browser <folder>"
    )
    assert PARITY["model"] == {"elements": 30, "relationships": 31}


def test_kept_sections_still_fit_the_model():
    """folders, folderOfElement and propertyIndex are kept, not regenerated (see build_parity.py)."""
    import importlib.util

    path = FIXTURES_DIR / "parity" / "build_parity.py"
    spec = importlib.util.spec_from_file_location("build_parity", path)
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    assert PARITY["keptInputsSha256"] == build.kept_inputs_sha256((FIXTURES_DIR / "Synthetic_Model.xml").read_bytes())
    assert all(name in PARITY for name in build.KEPT_SECTIONS)


def test_fixture_names_the_browser_files_it_came_from():
    assert set(PARITY["browserFilesSha256"]) == {
        "store.js", "impact.js", "explorer.js", "nesting.js", "archimate.js"
    }


def test_fixture_covers_every_element():
    """One neighbourhood per element, depth and direction; one impact per element, direction and depth."""
    single = [c for c in PARITY["neighbourhoods"]
              if len(c["seeds"]) == 1 and not (c["elementTypes"] or c["layers"] or c["relationshipTypes"])]
    assert len({(c["seeds"][0], c["depth"], c["direction"]) for c in single}) == 30 * 3 * 3
    default = [c for c in PARITY["impacts"] if len(c["starts"]) == 1 and c["types"] == PARITY["defaultImpactTypes"]]
    assert len({(c["starts"][0], c["direction"], c["maxDepth"]) for c in default}) == 30 * 2 * 3
    assert len({c["element"] for c in PARITY["expansions"]}) == 30


def test_two_results_checked_by_hand():
    """Junctions are passed through in one hop; a relationship end resolves to that relationship's elements."""

    def out1(seed):
        return next(
            c["elements"] for c in PARITY["neighbourhoods"]
            if c["seeds"] == [seed] and c["depth"] == 1 and c["direction"] == "out"
            and not (c["elementTypes"] or c["layers"] or c["relationshipTypes"])
        )

    # proc-order -> junc-and -> proc-invoice, and junc-and -> junc-or -> proc-ship: all one hop.
    assert {"junc-and", "junc-or", "proc-invoice", "proc-ship"} <= set(out1("proc-order"))
    # req-trace -> (relationship app-shop -> app-kafka): both of its ends are reached.
    assert out1("req-trace") == ["app-kafka", "app-shop", "goal-fast", "req-trace"]
