"""
Release 3.26.0: recipe scripts kept without running them, and live templates.

* `POST …/recipe-scripts` keeps a script (checked first): `live: true` (the default) as a live template, which makes
  no views; `live: false` as a script to run later.
* `GET …/recipe-scripts/{id}/recipes` works out the diagrams a kept script makes from the model as it is now.

The model is the synthetic test model (tests/fixtures/build_synthetic_model.py).
"""

from __future__ import annotations

from .conftest import READER_KEY

LIVE = """script "Live owners"
for each ApplicationComponent where @Owner = "Finance"
  diagram "Around {name}"
    neighbourhood depth 1
"""


def keep(s, script: str, **extra):
    return s.client.post(f"{s.base}/recipe-scripts", json={"script": script, **extra})


def views_of(s, name: str) -> list[dict]:
    return [v for v in s.all("views") if v.get("script") == name]


def test_a_live_template_makes_no_views_and_follows_the_model(synthetic):
    s = synthetic
    before = s.client.get(s.base).json()["revision"]
    resp = keep(s, LIVE)
    assert resp.status_code == 200, resp.text
    kept = resp.json()
    assert kept["live"] is True and kept["stored"] is True and kept["recipes"] == 0 and kept["diagrams"] == 3
    assert views_of(s, "Live owners") == [] and s.client.get(s.base).json()["revision"] == before
    listed = s.client.get(f"{s.base}/recipe-scripts", headers={"X-API-Key": READER_KEY}).json()
    assert [(x["name"], x["live"]) for x in listed] == [("Live owners", True)]
    expanded = s.client.get(f"{s.base}/recipe-scripts/{kept['id']}/recipes", headers={"X-API-Key": READER_KEY}).json()
    assert expanded["ok"] and expanded["live"] is True
    assert [r["name"] for r in expanded["recipes"]] == ["Around ERP", "Around ERP Billing", "Around Kafka"]
    assert expanded["recipes"][0]["recipe"] == "d=nb~1~app-erp&n=0"
    # the model changes: Web Shop becomes Finance's, and the template has one more diagram, without a run
    resp = s.client.post(f"{s.base}/changes", json={"operations": [
        {"op": "setProperty", "owner": {"id": s.elements["app-shop"]}, "name": "Owner", "value": "Finance"}]})
    assert resp.status_code == 200, resp.text
    again = s.client.get(f"{s.base}/recipe-scripts/{kept['id']}/recipes").json()
    assert "Around Web Shop" in [r["name"] for r in again["recipes"]]


def test_a_template_that_no_longer_fits_the_model_reports_its_errors(synthetic):
    s = synthetic
    kept = keep(s, 'script "Fixed"\ndiagram "ERP"\n  neighbourhood of "ERP Billing"\n').json()
    resp = s.client.post(f"{s.base}/changes", json={"operations": [
        {"op": "updateElement", "element": {"id": s.elements["app-erp-billing"]}, "name": "Billing"}]})
    assert resp.status_code == 200, resp.text
    expanded = s.client.get(f"{s.base}/recipe-scripts/{kept['id']}/recipes").json()
    assert expanded["ok"] is False and expanded["recipes"] == []
    assert "no element" in expanded["errors"][0]["message"]


def test_keeping_checks_the_script_first(synthetic):
    s = synthetic
    resp = keep(s, 'script "Bad"\ndiagram "D"\n  neighbourhod\n')
    assert resp.status_code == 422 and resp.json()["code"] == "SCRIPT_ERRORS"
    assert resp.json()["details"]["errors"][0]["line"] == 3
    assert s.client.get(f"{s.base}/recipe-scripts").json() == []
    assert s.client.post(f"{s.base}/recipe-scripts", json={"script": LIVE},
                         headers={"X-API-Key": READER_KEY}).status_code == 403


def test_a_live_template_does_not_share_its_name_with_a_script_that_made_recipes(synthetic):
    s = synthetic
    s.client.post(f"{s.base}/recipe-scripts/run", json={"script": LIVE})
    resp = keep(s, LIVE)
    assert resp.status_code == 409 and resp.json()["code"] == "SCRIPT_HAS_RECIPES"
    # kept to run later is fine
    later = keep(s, LIVE + "# later\n", live=False)
    assert later.status_code == 200 and later.json()["live"] is False and later.json()["recipes"] == 3


def test_running_a_live_template_makes_its_recipes(synthetic):
    s = synthetic
    kept = keep(s, LIVE).json()
    ran = s.client.post(f"{s.base}/recipe-scripts/run", json={"script": LIVE}).json()
    assert ran["storedScriptId"] == kept["id"] and ran["counts"]["new"] == 3
    assert s.client.get(f"{s.base}/recipe-scripts/{kept['id']}").json()["live"] is False


def test_expanding_a_script_that_is_not_kept(synthetic):
    assert synthetic.client.get(f"{synthetic.base}/recipe-scripts/99999/recipes").status_code == 404


# ---------------------------------------------------------------- 3.27.0: {id} and {xmi} in templates

def test_the_id_and_the_xmi_identifier_in_templates(synthetic):
    s = synthetic
    body = s.client.post(f"{s.base}/recipe-scripts/check", json={"script": """script "Ids"
for each ApplicationComponent where name = "ERP"
  diagram "{name} ({Id}, {XMI identifier})"
    neighbourhood
    documentation "{type} {xmi} {xmiIdentifier} {identifier} {ID}"
"""}).json()
    assert body["ok"], body["errors"]
    erp = s.elements["app-erp"]
    r = body["recipes"][0]
    assert r["name"] == f"ERP ({erp}, app-erp)"
    assert r["documentation"] == f"Application Component app-erp app-erp app-erp {erp}"
    bad = s.client.post(f"{s.base}/recipe-scripts/check", json={
        "script": 'script "x"\ndiagram "{xmi}"\n  whole model\n'}).json()
    assert "used in 'for each'" in bad["errors"][0]["message"] and "{xmi}" in bad["errors"][0]["message"]
    unknown = s.client.post(f"{s.base}/recipe-scripts/check", json={
        "script": 'script "x"\nfor each Node\n  diagram "{uuid}"\n    neighbourhood\n'}).json()
    assert "{id}, {xmi}" in unknown["errors"][0]["message"]
