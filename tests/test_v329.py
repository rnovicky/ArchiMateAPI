"""
Release 3.29.0:

* `only where` in recipe scripts takes conditions joined by and / or (and binds tighter; no brackets); the recipe
  link writes the more conditions as fa: / fo: after f:, and reading a recipe as a script gives them back;
* `incoming none` / `outgoing none` under a neighbourhood: that side is not walked;
* the graph helpers take `properties`, groups of property conditions (every condition of at least one group).

The model is the synthetic test model (tests/fixtures/build_synthetic_model.py).
"""

from __future__ import annotations

import pytest

from .test_v325 import as_script, compiled_recipe, make_recipe


def check(s, script: str) -> dict:
    resp = s.client.post(f"{s.base}/recipe-scripts/check", json={"script": script})
    assert resp.status_code == 200, resp.text
    return resp.json()


# ================================================================ only where … and / or …

def test_only_where_with_and_and_or(synthetic):
    s = synthetic
    recipe = compiled_recipe(s, 'diagram "D"\n  neighbourhood of "ERP" depth 1\n'
                                '  only where @Owner = "Finance" and @Cost or not @Owner\n')
    assert recipe.endswith("&p=f:Owner.eq.Finance~fa:Cost.has.~fo:Owner.missing.&n=0"), recipe


@pytest.mark.parametrize("cond", [
    '@Owner = "Finance" and @Cost',
    '@Owner != "Sales" or @Owner contains "fin"',
    'not @Owner or @Owner = "Finance" and @Cost',
])
def test_only_where_round_trips(synthetic, cond):
    s = synthetic
    block = f'diagram "D"\n  neighbourhood of "ERP" depth 1\n  only where {cond}\n'
    recipe = compiled_recipe(s, block)
    view = make_recipe(s, recipe)
    body = as_script(s, view["id"])
    assert body["gaps"] == [] and body["sameRecipe"] is True, body
    assert f"only where {cond}" in body["script"]
    assert compiled_recipe(s, body["script"]) == recipe


@pytest.mark.parametrize("cond, message", [
    ('(@Owner = "Finance" or @Cost)', "without brackets"),
    ('@Owner and name = "ERP"', "conditions on properties"),
    ('@Owner and', "A property"),
])
def test_only_where_errors(synthetic, cond, message):
    body = check(synthetic, f'script "x"\ndiagram "D"\n  neighbourhood of "ERP"\n  only where {cond}\n')
    assert not body["ok"] and message in body["errors"][0]["message"], body["errors"]


# ================================================================ incoming / outgoing none

def test_incoming_or_outgoing_none(synthetic):
    s = synthetic
    out_only = compiled_recipe(s, 'diagram "D"\n  neighbourhood of "ERP" depth 2\n    incoming none\n'
                                  '    outgoing Serving\n')
    assert out_only == compiled_recipe(s, 'diagram "D"\n  neighbourhood of "ERP" depth 2\n    outgoing Serving\n')
    in_all = compiled_recipe(s, 'diagram "D"\n  neighbourhood of "ERP" depth 1\n    incoming all\n    outgoing none\n')
    assert in_all.startswith("d=nb~1~app-erp~i"), in_all
    body = check(s, 'script "x"\ndiagram "D"\n  neighbourhood of "ERP"\n    incoming none\n    outgoing none\n')
    assert not body["ok"] and "at least one way" in body["errors"][0]["message"]


# ================================================================ `properties` in the graph helpers

def _ids(s, **filters) -> set[int]:
    resp = s.client.post(f"{s.base}/graph/neighbourhood",
                         json={"seeds": [s.elements["app-shop"]], "depth": 3, **filters})
    assert resp.status_code == 200, resp.text
    return {e["id"] for e in resp.json()["elements"]}


def test_groups_of_property_conditions(synthetic):
    s = synthetic
    finance = {"name": "Owner", "op": "eq", "value": "Finance"}
    unset = {"name": "Owner", "op": "missing"}
    one = _ids(s, property=finance)
    assert _ids(s, properties=[[finance]]) == one
    either = _ids(s, properties=[[finance], [unset]])
    assert one <= either and _ids(s, property=unset) <= either and either != one
    assert _ids(s, properties=[[finance, unset]]) <= _ids(s, property=finance)  # both at once: none but the seed
    # with `property` as well, both must hold
    assert _ids(s, property=finance, properties=[[finance], [unset]]) == one
    assert s.client.post(f"{s.base}/graph/neighbourhood",
                         json={"seeds": [s.elements["app-shop"]], "properties": []}).status_code == 422
