"""
Release 3.24.0, for the ArchiMate Browser 2.33.0: a neighbourhood follows chosen relationship types against and along
their direction (`incomingTypes`, `outgoingTypes`), at every step, e.g. "every incoming relationship, but outgoing
only Serving and Realization".
"""

from __future__ import annotations

import pytest

from .test_graph_helpers import s  # noqa: F401  (a fixture)

ALL_TYPES = ["Composition", "Aggregation", "Assignment", "Realization", "Serving", "Access", "Influence",
             "Triggering", "Flow", "Specialization", "Association"]


def _ids(body) -> set[int]:
    return {e["id"] for e in body["elements"]}


def _post(s, **body):
    resp = s.post("neighbourhood", body)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _busy(s) -> int:
    """An element with outgoing relationships of more than one type and incoming ones."""
    rels = s.client.get(f"{s.base}/relationships", params={"limit": 1000}).json()["items"]
    out, inc = {}, {}
    for r in rels:
        if r.get("sourceElementId"):
            out.setdefault(r["sourceElementId"], set()).add(r["type"])
        if r.get("targetElementId"):
            inc.setdefault(r["targetElementId"], set()).add(r["type"])
    return max((e for e in out if e in inc), key=lambda e: (len(out[e]), len(inc[e]), -e))


def test_every_type_is_the_same_as_none(s):
    seed = _busy(s)
    plain = _post(s, seeds=[seed], depth=2)
    typed = _post(s, seeds=[seed], depth=2, incomingTypes=ALL_TYPES, outgoingTypes=ALL_TYPES)
    assert typed["elements"] == plain["elements"]
    assert typed["relationships"] == plain["relationships"]


def test_no_type_against_the_direction_is_the_outgoing_neighbourhood(s):
    seed = _busy(s)
    assert _ids(_post(s, seeds=[seed], depth=2, incomingTypes=[])) == _ids(_post(s, seeds=[seed], depth=2, direction="out"))
    assert _ids(_post(s, seeds=[seed], depth=2, outgoingTypes=[])) == _ids(_post(s, seeds=[seed], depth=2, direction="in"))


def test_outgoing_types_narrow_the_walk_at_every_step(s):
    seed = _busy(s)
    plain = _post(s, seeds=[seed], depth=2, direction="out")
    body = _post(s, seeds=[seed], depth=2, direction="out", outgoingTypes=["Serving"])
    ids, distance = _ids(body), {e["id"]: e["distance"] for e in body["elements"]}
    assert seed in ids and ids < _ids(plain), "the seed has outgoing relationships of other types"
    serving = [r for r in s.client.get(f"{s.base}/relationships", params={"limit": 1000}).json()["items"]
               if r["type"] == "Serving"]
    for e in body["elements"]:
        if e["id"] == seed or e["type"] == "Junction":
            continue
        # reached along a Serving relationship from an element one step nearer (or a junction passed through)
        assert any(r["targetElementId"] == e["id"] and distance.get(r["sourceElementId"], 99) <= e["distance"]
                   for r in serving), e


def test_both_directions_with_types_on_one_side(s):
    seed = _busy(s)
    incoming = _ids(_post(s, seeds=[seed], depth=1, direction="in"))
    serving_out = _ids(_post(s, seeds=[seed], depth=1, direction="out", outgoingTypes=["Serving", "Realization"]))
    body = _post(s, seeds=[seed], depth=1, outgoingTypes=["Serving", "Realization"])
    assert _ids(body) == incoming | serving_out
    assert _ids(body) < _ids(_post(s, seeds=[seed], depth=1))


def test_the_drawn_relationships_are_not_narrowed(s):
    seed = _busy(s)
    body = _post(s, seeds=[seed], depth=1, outgoingTypes=["Serving"], incomingTypes=[])
    ids = _ids(body)
    among = {r["id"] for r in body["relationships"]}
    plain = _post(s, seeds=list(ids), depth=0)
    assert among == {r["id"] for r in plain["relationships"]}


def test_filtered_counts_keep_the_walk(s):
    seed = _busy(s)
    body = _post(s, seeds=[seed], depth=1, outgoingTypes=["Serving"], include=["filtered"])
    assert body["filtered"]["elements"] == 0


@pytest.mark.parametrize("body, word", [
    ({"direction": "out", "incomingTypes": ["Serving"]}, "incomingTypes"),
    ({"direction": "in", "outgoingTypes": ["Serving"]}, "outgoingTypes"),
    ({"outgoingTypes": ["Servng"]}, "outgoingTypes"),
])
def test_refused(s, body, word):
    resp = s.post("neighbourhood", {"seeds": [_busy(s)], **body})
    assert resp.status_code == 422, resp.text
    assert word in resp.text
