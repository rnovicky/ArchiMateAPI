"""
Release 3.25.0: a recipe edited as a script, and recipe scripts kept with the model.

* `GET …/views/{id}/recipe-script` writes a recipe back as the script of one diagram; compiling that script gives the
  same recipe (the round trip), and what a script cannot say is listed in `gaps`.
* `POST …/views/{id}/recipe-script/check` and `PUT …/views/{id}/recipe-script` check and save such a script.
* Every run of a recipe script keeps its text: `GET …/recipe-scripts`, `GET` and `DELETE …/recipe-scripts/{id}`.

The model is the synthetic test model (tests/fixtures/build_synthetic_model.py).
"""

from __future__ import annotations

import pytest

from .conftest import READER_KEY

SCRIPT = """script "Reviews"
defaults
  layout readable
for each ApplicationComponent where @Owner = "Finance"
  diagram "Review: {name}"
    neighbourhood depth 1
diagram "ERP impact"
  impact of "ERP"
"""


def compiled_recipe(s, block: str) -> str:
    """The recipe of one diagram block, as a script run would write it."""
    resp = s.client.post(f"{s.base}/recipe-scripts/check", json={"script": 'script "x"\n' + block})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"], body["errors"]
    return body["recipes"][0]["recipe"]


def make_recipe(s, recipe: str, name: str = "R", documentation: str | None = None) -> dict:
    resp = s.client.post(f"{s.base}/views", json={"name": name, "recipe": recipe, "documentation": documentation})
    assert resp.status_code == 201, resp.text
    return resp.json()


def as_script(s, view_id: int) -> dict:
    resp = s.client.get(f"{s.base}/views/{view_id}/recipe-script")
    assert resp.status_code == 200, resp.text
    return resp.json()


# ================================================================ the round trip

ROUND_TRIP = [
    'neighbourhood of "ERP" depth 2',
    'neighbourhood of "ERP", "Web Shop" depth 0 incoming',
    'neighbourhood of "ERP" depth 1\n    incoming all\n    outgoing Serving, Realization',
    'neighbourhood of "ERP" depth 3\n    outgoing Flow',
    'neighbourhood of "ERP" depth 1\n    incoming Composition, Serving',
    'impact of "ERP" depth 3 via Serving, Flow',
    'dependencies of "Web Shop" depth 5',
    'elements "ERP", #app-kafka',
    'paths from "Web Shop" to "Database"',
    "all BusinessProcess",
    "layer technology",
    'folder "Application/ERP domain"',
    "relationships Serving",
    "whole model",
]

OPTIONS = [
    "",
    "layout readable",
    "layout compact\n  lines splines\n  bundle off",
    "spacing 1.2\n  effort 30",
    'viewpoint "Application Cooperation"',
    "hide Junction, layer motivation, Association, Flow from Node to any, any from relationship to Goal",
    "show only ApplicationComponent, ApplicationService, Serving",
    "show only layer application\n  hide Flow",
    "label @Owner\n  colour by @Cost\n  language cs",
    'only where @Owner != "Sales"',
    "only where not @Owner",
    'only where @Owner contains "fin.~"',
    "nesting groupings with assignment",
]


@pytest.mark.parametrize("what", ROUND_TRIP)
def test_what_a_diagram_shows_round_trips(synthetic, what):
    s = synthetic
    recipe = compiled_recipe(s, f'diagram "D"\n  {what}\n')
    view = make_recipe(s, recipe)
    body = as_script(s, view["id"])
    assert body["gaps"] == [] and body["sameRecipe"] is True, body
    assert compiled_recipe(s, body["script"]) == recipe


@pytest.mark.parametrize("options", OPTIONS)
def test_options_round_trip(synthetic, options):
    s = synthetic
    block = 'diagram "D"\n  neighbourhood of "ERP" depth 1\n' + (f"  {options}\n" if options else "")
    recipe = compiled_recipe(s, block)
    view = make_recipe(s, recipe)
    body = as_script(s, view["id"])
    assert body["gaps"] == [] and body["sameRecipe"] is True, body
    assert compiled_recipe(s, body["script"]) == recipe


def test_the_script_as_written(synthetic):
    s = synthetic
    recipe = compiled_recipe(s, """diagram "D"
  neighbourhood of "ERP" depth 2
    incoming all
    outgoing Serving
  hide AndJunction, OrJunction
  layout readable
  nesting on
""")
    view = make_recipe(s, recipe, name='Say "hi" {x}', documentation="One line")
    body = as_script(s, view["id"])
    assert body["script"] == (
        'diagram "Say \\"hi\\" {{x}}"\n'
        '  neighbourhood of "ERP" depth 2\n'
        "    incoming all\n"
        "    outgoing Serving\n"
        "  hide Junction\n"
        "  nesting on\n"
        "  layout readable\n"
        '  documentation "One line"\n')
    assert body["documentationInScript"] is True and body["madeBy"] is None and body["viewId"] == view["id"]


def test_elements_named_so_the_script_finds_them(synthetic):
    s = synthetic
    resp = s.client.post(f"{s.base}/changes", json={"operations": [
        {"op": "createElement", "type": "Node", "name": "ERP", "xmiIdentifier": "node-erp"},
        {"op": "createElement", "type": "Node", "name": "Twin", "xmiIdentifier": "twin-1"},
        {"op": "createElement", "type": "Node", "name": "Twin", "xmiIdentifier": "twin-2"}]})
    assert resp.status_code == 200, resp.text
    view = make_recipe(s, "d=el~app-erp.twin-1.app-shop&n=0")
    assert as_script(s, view["id"])["script"].splitlines()[1] == \
        '  elements ApplicationComponent "ERP", #twin-1, "Web Shop"'


def test_a_recipe_encoded_otherwise_is_the_same(synthetic):
    """The Browser and other clients may encode the parameters differently; the recipe is the same."""
    s = synthetic
    view = make_recipe(s, "lo=s1.6_t20_la_pa_ro_h1&d=nb%7E1%7Eapp-erp&f=xe%3AAndJunction.OrJunction")
    body = as_script(s, view["id"])
    assert body["sameRecipe"] is True and body["gaps"] == []
    assert "  hide Junction" in body["script"] and "  layout readable" in body["script"]


def test_elements_by_id_are_the_same_recipe(synthetic):
    """A recipe may name elements by id (the Browser does for one without an identifier); the script by name."""
    s = synthetic
    erp, shop = s.elements["app-erp"], s.elements["app-shop"]
    view = make_recipe(s, f"d=pa~{erp}~{shop}&n=0")
    body = as_script(s, view["id"])
    assert body["script"].splitlines()[1] == '  paths from "ERP" to "Web Shop"' and body["sameRecipe"] is True
    check = s.client.post(f"{s.base}/views/{view['id']}/recipe-script/check", json={"script": body["script"]}).json()
    assert check["ok"] and check["changes"] == []


@pytest.mark.parametrize("recipe, words", [
    ("d=nb~1~app-erp&n=0&m=abc", "moved by hand"),
    ("d=el~app-erp~v1.n1&n=0", "notes"),
    ("d=nb~1~app-erp&lo=s1_t7_lc_pa_ro_h1&n=0", "layering and placement"),
    ("d=nb~1~gone-element&n=0", "no longer has"),
])
def test_what_a_script_cannot_say(synthetic, recipe, words):
    s = synthetic
    body = as_script(s, make_recipe(s, recipe)["id"])
    assert body["script"] is not None
    assert any(words in g for g in body["gaps"]), body["gaps"]


@pytest.mark.parametrize("recipe, words", [
    ("d=ex~app-erp~app-shop&n=0", "explore diagram"),
    ("d=rt~@rel&n=0", "relationships on relationships"),
])
def test_recipes_a_script_cannot_describe(synthetic, recipe, words):
    s = synthetic
    body = as_script(s, make_recipe(s, recipe)["id"])
    assert body["script"] is None and body["sameRecipe"] is False
    assert any(words in g for g in body["gaps"]), body["gaps"]


def test_only_a_recipe_is_edited_as_a_script(synthetic):
    s = synthetic
    view_id = next(iter(s.views.values()))
    assert s.client.get(f"{s.base}/views/{view_id}/recipe-script").status_code == 409
    assert s.client.get(f"{s.base}/views/999999/recipe-script").status_code == 404


# ================================================================ checking and saving one recipe

def test_check_and_save(synthetic):
    s = synthetic
    view = make_recipe(s, "d=nb~1~app-erp&n=0", name="ERP")
    script = as_script(s, view["id"])["script"]
    new = script.replace("depth 1", "depth 2").replace('diagram "ERP"', 'diagram "ERP wider"') + "  layout readable\n"
    resp = s.client.post(f"{s.base}/views/{view['id']}/recipe-script/check", json={"script": new},
                         headers={"X-API-Key": READER_KEY})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] and body["changes"] == ["name", "recipe"]
    assert body["recipe"]["recipe"] == "d=nb~2~app-erp&lo=s1.6_t20_la_pa_ro_h1&n=0"
    assert s.client.put(f"{s.base}/views/{view['id']}/recipe-script", json={"script": new},
                        headers={"X-API-Key": READER_KEY}).status_code == 403
    saved = s.client.put(f"{s.base}/views/{view['id']}/recipe-script",
                         json={"script": new, "expectedVersion": view["version"]})
    assert saved.status_code == 200, saved.text
    assert saved.json()["changed"] is True
    after = s.client.get(f"{s.base}/views/{view['id']}").json()
    assert after["name"] == "ERP wider" and after["recipe"] == "d=nb~2~app-erp&lo=s1.6_t20_la_pa_ro_h1&n=0"
    again = s.client.put(f"{s.base}/views/{view['id']}/recipe-script", json={"script": new}).json()
    assert again["changed"] is False and again["changes"] == []
    stale = s.client.put(f"{s.base}/views/{view['id']}/recipe-script",
                         json={"script": script, "expectedVersion": view["version"]})
    assert stale.status_code == 412, stale.text


def test_a_script_with_errors_saves_nothing(synthetic):
    s = synthetic
    view = make_recipe(s, "d=nb~1~app-erp&n=0", name="ERP")
    resp = s.client.put(f"{s.base}/views/{view['id']}/recipe-script",
                        json={"script": 'diagram "ERP"\n  neighbourhod of "ERP"\n'})
    assert resp.status_code == 422 and resp.json()["code"] == "SCRIPT_ERRORS"
    assert resp.json()["details"]["errors"][0]["line"] == 2
    assert s.client.get(f"{s.base}/views/{view['id']}").json()["recipe"] == "d=nb~1~app-erp&n=0"


@pytest.mark.parametrize("script, line, words", [
    ('script "x"\ndiagram "D"\n  whole model\n', 1, "without 'script'"),
    ('for each Node\n  diagram "{name}"\n    neighbourhood\n', 1, "without 'for each'"),
    ('diagram "A"\n  whole model\ndiagram "B"\n  whole model\n', 3, "one diagram"),
    ("# nothing\n", 1, "one diagram"),
    ('diagram "{name}"\n  whole model\n', 1, "for each"),
])
def test_the_script_of_one_recipe(synthetic, script, line, words):
    s = synthetic
    view = make_recipe(s, "d=wm&n=0")
    body = s.client.post(f"{s.base}/views/{view['id']}/recipe-script/check", json={"script": script}).json()
    assert not body["ok"]
    assert any(e["line"] == line and words in e["message"] for e in body["errors"]), body["errors"]


def test_documentation_of_several_lines_is_kept(synthetic):
    s = synthetic
    view = make_recipe(s, "d=wm&n=0", name="All", documentation="First\nSecond")
    body = as_script(s, view["id"])
    assert body["documentationInScript"] is False and "documentation" not in body["script"]
    assert any("several lines" in g for g in body["gaps"])
    new = body["script"].replace("whole model", "layer business")
    kept = s.client.put(f"{s.base}/views/{view['id']}/recipe-script",
                        json={"script": new, "keepDocumentation": True}).json()
    assert kept["changes"] == ["recipe"]
    assert s.client.get(f"{s.base}/views/{view['id']}").json()["documentation"] == "First\nSecond"
    cleared = s.client.put(f"{s.base}/views/{view['id']}/recipe-script", json={"script": new}).json()
    assert cleared["changes"] == ["documentation"]
    assert s.client.get(f"{s.base}/views/{view['id']}").json()["documentation"] is None


def test_a_folder_without_identifier_by_its_id(synthetic):
    s = synthetic
    resp = s.client.post(f"{s.base}/views/{make_recipe(s, 'd=wm&n=0')['id']}/recipe-script/check",
                         json={"script": 'diagram "D"\n  folder #99999999\n'})
    assert any("no folder" in e["message"] for e in resp.json()["errors"])


# ================================================================ a recipe made by a script

def test_a_recipe_made_by_a_script_points_to_its_script(synthetic):
    s = synthetic
    first = s.client.post(f"{s.base}/recipe-scripts/run", json={"script": SCRIPT}).json()
    erp = next(r for r in first["recipes"] if r["name"] == "Review: ERP")
    impact = next(r for r in first["recipes"] if r["name"] == "ERP impact")
    body = as_script(s, erp["viewId"])
    assert body["madeBy"] == {"script": "Reviews", "scriptKey": erp["key"], "storedScriptId": first["storedScriptId"],
                              "line": 5, "forEach": True}
    assert as_script(s, impact["viewId"])["madeBy"]["line"] == 7
    script = body["script"].replace("depth 1", "depth 2")
    refused = s.client.put(f"{s.base}/views/{erp['viewId']}/recipe-script", json={"script": script})
    assert refused.status_code == 409 and refused.json()["code"] == "MADE_BY_SCRIPT"
    detached = s.client.put(f"{s.base}/views/{erp['viewId']}/recipe-script", json={"script": script, "detach": True})
    assert detached.status_code == 200, detached.text
    assert detached.json()["detached"] is True
    view = s.client.get(f"{s.base}/views/{erp['viewId']}").json()
    assert view["script"] is None and view["scriptKey"] is None and view["recipe"].startswith("d=nb~2~app-erp")
    # the script's next run makes its recipe again, and leaves the detached one alone
    again = s.client.post(f"{s.base}/recipe-scripts/check", json={"script": SCRIPT}).json()
    assert [r["status"] for r in again["recipes"] if r["name"] == "Review: ERP"] == ["new"]


# ================================================================ stored scripts

def test_a_run_keeps_the_text(synthetic):
    s = synthetic
    assert s.client.get(f"{s.base}/recipe-scripts").json() == []
    first = s.client.post(f"{s.base}/recipe-scripts/run", json={"script": SCRIPT}).json()
    listed = s.client.get(f"{s.base}/recipe-scripts", headers={"X-API-Key": READER_KEY}).json()
    assert [(x["id"], x["name"], x["recipes"], x["stored"]) for x in listed] == \
        [(first["storedScriptId"], "Reviews", 4, True)]
    one = s.client.get(f"{s.base}/recipe-scripts/{first['storedScriptId']}").json()
    assert one["text"] == SCRIPT and one["createdAt"] and one["updatedAt"]
    # a run that changes no recipe keeps the new text all the same
    commented = SCRIPT + "# checked again\n"
    second = s.client.post(f"{s.base}/recipe-scripts/run", json={"script": commented}).json()
    assert second["changed"] is False and second["storedScriptId"] == first["storedScriptId"]
    assert s.client.get(f"{s.base}/recipe-scripts/{first['storedScriptId']}").json()["text"] == commented
    # a check keeps nothing
    s.client.post(f"{s.base}/recipe-scripts/check", json={"script": SCRIPT.replace('"Reviews"', '"Other"')})
    assert len(s.client.get(f"{s.base}/recipe-scripts").json()) == 1


def test_forgetting_the_text_keeps_the_recipes(synthetic):
    s = synthetic
    first = s.client.post(f"{s.base}/recipe-scripts/run", json={"script": SCRIPT}).json()
    sid = first["storedScriptId"]
    assert s.client.delete(f"{s.base}/recipe-scripts/{sid}", headers={"X-API-Key": READER_KEY}).status_code == 403
    assert s.client.delete(f"{s.base}/recipe-scripts/{sid}").status_code == 204
    assert s.client.get(f"{s.base}/recipe-scripts/{sid}").status_code == 404
    assert s.client.delete(f"{s.base}/recipe-scripts/{sid}").status_code == 404
    listed = s.client.get(f"{s.base}/recipe-scripts").json()
    assert listed == [{"id": None, "name": "Reviews", "recipes": 4, "stored": False, "live": False}]
    erp = next(r for r in first["recipes"] if r["name"] == "Review: ERP")
    assert as_script(s, erp["viewId"])["madeBy"]["storedScriptId"] is None


def test_stored_scripts_go_with_their_model(client, synthetic):
    s = synthetic
    s.client.post(f"{s.base}/recipe-scripts/run", json={"script": SCRIPT})
    from app.database import SessionLocal
    from app.models.recipe_script import RecipeScript
    with SessionLocal() as db:
        assert db.query(RecipeScript).filter(RecipeScript.model_id == s.id).count() == 1
    assert client.delete(s.base).status_code == 204
    with SessionLocal() as db:
        assert db.query(RecipeScript).filter(RecipeScript.model_id == s.id).count() == 0
