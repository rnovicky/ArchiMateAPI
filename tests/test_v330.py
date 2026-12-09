"""
Release 3.30.0:

* the search takes `select`, a selection in the language of recipe scripts (what follows `for each`), which may also
  start with `where`, `in` or a condition; it fills the elements group, by name;
* the list of recipe scripts says how many diagrams a live template makes now (`diagrams`, `ok`).

The model is the synthetic test model (tests/fixtures/build_synthetic_model.py).
"""

from __future__ import annotations

import pytest

from .test_v326 import LIVE, keep


def select(s, text: str, **params):
    return s.client.get(f"{s.base}/search", params={"select": text, "kinds": "elements,relationships,views", **params})


def names(resp) -> list[str]:
    assert resp.status_code == 200, resp.text
    return [e["name"] for e in resp.json()["elements"]["items"]]


def test_select_matches_as_a_for_each_does(synthetic):
    s = synthetic
    expected = [r["element"]["name"] for r in s.client.post(f"{s.base}/recipe-scripts/check", json={
        "script": 'script "x"\nfor each ApplicationComponent where @Owner = "Finance"\n  diagram "{name}"\n'
                  '    neighbourhood depth 1\n'}).json()["recipes"]]
    resp = select(s, 'ApplicationComponent where @Owner = "Finance"')
    assert names(resp) == expected == ["ERP", "ERP Billing", "Kafka"]
    body = resp.json()
    assert body["relationships"]["total"] == 0 and body["views"]["total"] == 0
    assert body["elements"]["items"][0]["match"] == {"fields": [], "rank": 0}


@pytest.mark.parametrize("text", ['where @Owner = "Finance" and type = ApplicationComponent',
                                  '@Owner = "Finance" and type = ApplicationComponent',
                                  'element where (@Owner = "Finance") and not type != ApplicationComponent'])
def test_select_may_start_with_a_condition(synthetic, text):
    assert names(select(synthetic, text)) == ["ERP", "ERP Billing", "Kafka"]


def test_select_pages_and_narrows(synthetic):
    s = synthetic
    every = names(select(s, "element", limit=500))
    assert len(every) == len(s.elements)
    first = select(s, "element", limit=2)
    assert first.json()["elements"]["total"] == len(every) and names(first) == every[:2]
    assert names(select(s, "element", limit=2, offset=2)) == every[2:4]
    in_layer = names(select(s, "in layer application", limit=500))
    assert in_layer and set(in_layer) < set(every)
    assert names(select(s, "element", layers="Application", limit=500)) == in_layer


@pytest.mark.parametrize("text, message", [
    ("BusinesService", "did you mean BusinessService"),
    ('where @Ownr = "x"', "did you mean Owner"),
    ("element max 3", "Unexpected max"),
    ("", "empty"),
])
def test_select_errors_name_the_column(synthetic, text, message):
    resp = select(synthetic, text)
    assert resp.status_code == 422, resp.text
    assert message in resp.text, resp.text


def test_select_is_not_combined_with_q(synthetic):
    resp = synthetic.client.get(f"{synthetic.base}/search", params={"select": "element", "q": "erp"})
    assert resp.status_code == 422 and "cannot be combined" in resp.text


def test_the_list_counts_the_diagrams_of_a_live_template(synthetic):
    s = synthetic
    assert keep(s, LIVE).status_code == 200
    assert keep(s, 'script "Draft"\ndiagram "D"\n  neighbourhood of "ERP"\n', live=False).status_code == 200
    listed = {x["name"]: x for x in s.client.get(f"{s.base}/recipe-scripts").json()}
    assert listed["Live owners"]["diagrams"] == 3 and listed["Live owners"]["ok"] is True
    assert "diagrams" not in listed["Draft"]
