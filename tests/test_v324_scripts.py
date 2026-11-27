"""
Release 3.24.0: recipe scripts. A script makes the recipes of many diagrams at once ("a diagram for each business
service with Status XY"); `…/recipe-scripts/check` says what running it would make, `…/run` makes and updates them.
The model is the synthetic test model (tests/fixtures/build_synthetic_model.py).
"""

from __future__ import annotations

import pytest

from app.services.recipe_script import links

from .conftest import READER_KEY

SEP = "\x1f"


def check(s, script: str) -> dict:
    resp = s.client.post(f"{s.base}/recipe-scripts/check", json={"script": script})
    assert resp.status_code == 200, resp.text
    return resp.json()


def run(s, script: str, **extra) -> dict:
    resp = s.client.post(f"{s.base}/recipe-scripts/run", json={"script": script, **extra})
    assert resp.status_code == 200, resp.text
    return resp.json()


def recipes(body) -> dict[str, str]:
    assert body["ok"], body["errors"]
    return {r["name"]: r["recipe"] for r in body["recipes"]}


def errors(body) -> list[tuple[int, str]]:
    return [(e["line"], e["message"]) for e in body["errors"]]


def one_error(s, script: str, line: int, *words: str) -> None:
    found = errors(check(s, script))
    assert any(ln == line and all(w in msg for w in words) for ln, msg in found), found


# ================================================================ the Browser's link parameters

def test_parameters_as_the_browser_writes_them():
    assert links.recipe("nb~1~app-erp") == "d=nb~1~app-erp&n=0"
    assert links.neighbourhood(["a"], 1, "both", None, ["Composition"]) == "nb~1~a~b~~Composition"
    assert links.neighbourhood(["a"], 2, "out", ["Serving"], ["Flow"]) == "nb~2~a~o~~Flow", "types of a direction not walked"
    assert links.neighbourhood(["a", "b"], 1, "in") == "nb~1~a.b~i"
    assert links.neighbourhood(["a"], 1, "both", links.RELATIONSHIP_TYPES, None) == "nb~1~a", "every type is no type"
    assert links.impact(["a"], "impact", 5, list(reversed(links.IMPACT_DEFAULT_TYPES))) == "im~a~i~5"
    assert links.impact(["a"], "dependencies", 3, ["Serving", "Flow"]) == "im~a~d~3~Serving.Flow"
    assert links.escape_ref("id 1.ä") == "id*201*2E*C3*A4"
    assert links.path_token(["Application", "ERP domain"]) == "@Application:ERP*20domain"
    f = links.DiagramFilter()
    f.relationship_types.discard("Flow")
    assert f.encode() == "xr:Flow"
    f = links.DiagramFilter(element_types={"ApplicationComponent", "DataObject"})
    assert f.encode() == "ie:ApplicationComponent.DataObject"
    _, els, rels = links.VIEWPOINTS["applicationCooperation"]
    assert links.DiagramFilter(set(els), set(rels)).encode() == "vp:applicationCooperation"
    f = links.DiagramFilter(hidden=[("Flow", "Node", None), (None, links.REL_END, None)])
    assert f.encode() == "hr:Flow-Node-*.*-Relationship-*"
    assert links.LayoutPrefs(1.6, 20).encode() == "s1.6_t20_la_pa_ro_h1"
    assert links.LayoutPrefs().encode() == ""
    assert links.LayoutPrefs(1, 7, "splines", False).encode() == "s1_t7_la_pa_rs_h0"
    # a property name with '.', '~' and a space: escaped as the Browser's PropertyOptions, then as a link value
    p = links.PropertyOptions(label="a.b~c d", filter_name="Owner", filter_op="eq", filter_value="R&D")
    assert p.encode() == "l:a%2Eb%7Ec%20d~f:Owner.eq.R%26D"
    assert links.recipe("wm", p=p.encode()) == "d=wm&p=l:a%252Eb%257Ec%2520d~f:Owner.eq.R%2526D&n=0"


# ================================================================ what a script makes

def test_a_diagram_for_each_element(synthetic):
    body = check(synthetic, """
script "Owners"
for each ApplicationComponent where @Owner = "finance"   # any case
  diagram "App: {name} ({@Owner})"
    neighbourhood depth 1
      incoming all
      outgoing Serving, Realization
""")
    assert body["script"] == "Owners"
    assert recipes(body) == {
        "App: ERP (Finance)": "d=nb~1~app-erp~b~~Serving.Realization&n=0",
        "App: ERP Billing (Finance)": "d=nb~1~app-erp-billing~b~~Serving.Realization&n=0",
        "App: Kafka (finance)": "d=nb~1~app-kafka~b~~Serving.Realization&n=0",
    }
    first = body["recipes"][0]
    assert first["key"] == "App: {name} ({@Owner})" + SEP + "app-erp"
    assert first["element"]["xmiIdentifier"] == "app-erp" and first["status"] == "new" and first["viewId"] is None
    assert body["counts"] == {"new": 3, "changed": 0, "unchanged": 0, "obsolete": 0}


def test_options_and_defaults(synthetic):
    body = check(synthetic, """
script "Options"
defaults
  layout readable
  hide Junction, layer motivation
  nesting groupings with assignment
diagram "ERP"
  impact of ApplicationComponent "ERP" depth 3 via Serving, Flow
  hide Association, Flow from Node to any
  colour by @cost
  label @Owner
  only where @Owner != "Sales"
  lines splines
  bundle off
  documentation "Generated"
diagram "Cooperation"
  all ApplicationComponent
  viewpoint "Application Cooperation"
  layout balanced
  nesting off
""")
    r = recipes(body)
    hidden = ".".join(["Stakeholder", "Driver", "Assessment", "Goal", "Outcome", "Principle", "Requirement",
                       "Constraint", "Meaning", "Value", "AndJunction", "OrJunction"])
    assert r["ERP"] == (f"d=im~app-erp~i~3~Serving.Flow&f=xe:{hidden}~xr:Association~hr:Flow-Node-*"
                        "&p=l:Owner~c:Cost~f:Owner.ne.Sales&lo=s1.6_t20_la_pa_rs_h0&n=4")
    assert r["Cooperation"] == "d=ty~ApplicationComponent&f=vp:applicationCooperation&n=0"
    assert body["recipes"][0]["documentation"] == "Generated"


@pytest.mark.parametrize("what, d", [
    ('neighbourhood of "ERP", "Kafka" depth 2 outgoing', "nb~2~app-erp.app-kafka~o"),
    ('neighbourhood of all ApplicationComponent in folder "Application/ERP domain" depth 0',
     "nb~0~app-erp.app-erp-billing.app-erp-stock"),
    ('dependencies of "Web Shop"', "im~app-shop~d~5"),
    ('elements "ERP", #app-kafka, "ERP"', "el~app-erp.app-kafka"),
    ('paths from "Web Shop" to "Database"', "pa~app-shop~sw-db"),
    ("all BusinessProcess", "ty~BusinessProcess"),
    ("layer technology", "la~technology"),
    ('folder "application / erp domain"', "fo~@Application:ERP*20domain"),
    ("relationships Serving", "rt~Serving"),
    ("whole model", "wm"),
])
def test_what_a_diagram_shows(synthetic, what, d):
    assert recipes(check(synthetic, f'script "x"\ndiagram "D"\n  {what}\n')) == {"D": f"d={d}&n=0"}


@pytest.mark.parametrize("selection, names", [
    ("ApplicationComponent where @Owner", ["ERP", "ERP Billing", "Kafka", "Web Shop"]),
    ("ApplicationComponent where not @Owner and name contains \"kafka\"", ["Kafka Connect"]),
    ("ApplicationComponent where @Owner = \"Sales\" or @Cost = \"n/a\"", ["legacy_batch", "Web Shop"]),
    ("element in folder \"Application/ERP domain\" where not (@Owner = \"Finance\")", ["ERP Stock"]),
    ("BusinessService, ApplicationService", ["Order API", "Ordering"]),
    ("element in layer strategy", ["Order Handling"]),
    ("Junction", ["(And Junction)", "(Or Junction)"]),
    ("element where type = Goal or name = \"erp\"", ["ERP", "Fast Delivery"]),
    ("ApplicationComponent where @Owner != \"Finance\"", ["Discount 50% Engine", "ERP Stock", "Kafka Connect", "legacy_batch",
                                                          "Unused Component", "Web Shop"]),
])
def test_for_each_selection(synthetic, selection, names):
    body = check(synthetic, f'script "x"\nfor each {selection}\n  diagram "{{name}}"\n    neighbourhood\n')
    assert [r["name"] for r in body["recipes"]] == names, body["errors"]


def test_templates(synthetic):
    body = check(synthetic, """
script "x"
for each ApplicationComponent where name contains "erp"
  diagram "{type}: {name} {{{@Cost or 'no cost'}}}"
    neighbourhood
    documentation "Owner {@Owner}"
""")
    assert [(r["name"], r["documentation"]) for r in body["recipes"]] == [
        ("Application Component: ERP {1200}", "Owner Finance"),
        ("Application Component: ERP Billing {no cost}", "Owner Finance"),
        ("Application Component: ERP Stock {no cost}", "Owner"),
    ]
    assert any("no Owner" in w["message"] for w in body["warnings"]), body["warnings"]


def test_warnings(synthetic):
    body = check(synthetic, """
script "x"
for each element where name = "Order" or name = "Order API"
  diagram "Same"
    neighbourhood
diagram "Order Process"
  elements "Order"
""")
    assert body["ok"]
    messages = [w["message"] for w in body["warnings"]]
    assert any('Two recipes are called "Same"' in m for m in messages), messages
    assert any('A view called "Order Process" exists already' in m for m in messages), messages


# ================================================================ errors

@pytest.mark.parametrize("script, line, words", [
    ('diagram "D"\n  whole model\n', 1, ['script "…"']),
    ('script "x"\nscript "y"\n', 2, ["named twice"]),
    ('script "x"\ndiagramm "D"\n', 2, ["Unknown statement", "did you mean diagram"]),
    ('script "x"\ndiagram "D\n  whole model\n', 2, ["not closed"]),
    ('script "x"\ndiagram "D"\n    whole model\n  nesting on\n', 4, ["indented differently"]),
    ('script "x"\ndiagram "D"\n  nesting on\n', 2, ["needs what it shows"]),
    ('script "x"\ndiagram "D"\n  whole model\n  all Node\n', 4, ["shows one thing"]),
    ('script "x"\ndiagram "D"\n  neighbourhood\n', 2, ["'it'", "of \\\"ERP\\\"".replace("\\", "")]),
    ('script "x"\ndiagram "{name}"\n  whole model\n', 2, ["used in 'for each'"]),
    ('script "x"\ndiagram "D"\n  neighbourhood of "ERP" depth 4\n', 3, ["from 0 to 3", "not 4"]),
    ('script "x"\ndiagram "D"\n  impact of "Kafkaa"\n', 3, ['no element "Kafkaa"', "did you mean Kafka"]),
    ('script "x"\ndiagram "D"\n  folder "Application/ERP domian"\n', 3, ['no folder "ERP domian"', "did you mean ERP domain"]),
    ('script "x"\ndiagram "D"\n  whole model\n  colour by @Owners\n', 4, ["no property @Owners", "did you mean Owner"]),
    ('script "x"\ndiagram "D"\n  whole model\n  hide Servng\n', 4, ["did you mean Serving"]),
    ('script "x"\ndiagram "D"\n  whole model\n  hide Junktion\n', 4, ["did you mean Junction"]),
    ('script "x"\ndiagram "D"\n  whole model\n  viewpoint "Layerd"\n', 4, ["Unknown viewpoint", "Layered"]),
    ('script "x"\ndiagram "D"\n  paths from "ERP"\n', 3, ["need 'to"]),
    ('script "x"\ndiagram "D"\n  neighbourhood of "ERP" outgoing\n    incoming all\n', 3, ["either on this line"]),
    ('script "x"\ndiagram "D"\n  impact of "ERP"\n    incoming all\n', 4, ["no lines under it"]),
    ('script "x"\nfor each ApplicationComponent\n  diagram "{name}"\n    neighbourhood\n', 2,
     ["max"]),
    ('script "x"\nfor each Node where @Owner = Sales\n  diagram "{name}"\n    neighbourhood\n', 2, ["in quotes"]),
    ('script "x"\nfor each Node\n  diagram "{nam}"\n    neighbourhood\n', 3, ["Unknown placeholder {nam}"]),
    ('script "x"\nfor each Node\n  diagram "{name}"\n    neighbourhood\n  diagram "{name}"\n    impact\n', 5,
     ['Two diagrams are called "{name}"']),
    ('script "x"\ndiagram "D"\n  whole model\ndefaults\n  layout readable\n', 4, ["before the first diagram"]),
    ('script "x"\ndiagram "D"\n  paths to it\n', 2, ["'it'"]),
])
def test_errors(synthetic, script, line, words):
    if "max" in words:  # 9 components, a limit of 5
        script = script.replace("ApplicationComponent", "ApplicationComponent max 5")
        words = ["matches 9 elements, more than 5", "max 9"]
    one_error(synthetic, script, line, *words)


def test_all_errors_at_once(synthetic):
    body = check(synthetic, """script "x"
for each BusinesService where @Ownr = "a"
  diagram "{name}"
    neighbourhod
diagram "y"
  impact of "Kafkaa"
  layout fancy
""")
    assert [ln for ln, _ in errors(body)] == [2, 4, 6, 7], errors(body)
    assert body["recipes"] == [] and body["ok"] is False


def test_for_each_with_more_than_50(client):
    xml = ['<model xmlns="http://www.opengroup.org/xsd/archimate/3.0/" '
           'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" identifier="id-m"><name>Many</name><elements>']
    xml += [f'<element identifier="id-n{i}" xsi:type="Node"><name>N{i:03}</name></element>' for i in range(60)]
    xml.append("</elements></model>")
    resp = client.post("/api/v2/models/import", files={"file": ("m.xml", "".join(xml).encode(), "application/xml")})
    assert resp.status_code == 201, resp.text
    base = f"/api/v2/models/{resp.json()['model']['id']}"
    script = 'script "x"\nfor each Node\n  diagram "{name}"\n    neighbourhood\n'
    body = client.post(f"{base}/recipe-scripts/check", json={"script": script}).json()
    assert "matches 60 elements, more than 50" in body["errors"][0]["message"], body["errors"]
    body = client.post(f"{base}/recipe-scripts/check", json={"script": script.replace("Node\n", "Node max 60\n")}).json()
    assert body["ok"] and body["counts"]["new"] == 60


# ================================================================ running

SCRIPT = """script "Reviews"
for each ApplicationComponent where @Owner = "Finance"
  diagram "Review: {name}"
    neighbourhood depth 1
diagram "ERP impact"
  impact of "ERP"
"""


def test_run_makes_tagged_recipes_and_a_rerun_changes_nothing(synthetic):
    s = synthetic
    first = run(s, SCRIPT)
    assert first["changed"] is True and first["counts"]["new"] == 4
    ids = {r["name"]: r["viewId"] for r in first["recipes"]}
    assert all(ids.values())
    view = s.client.get(f"{s.base}/views/{ids['Review: ERP']}").json()
    assert view["recipe"] == "d=nb~1~app-erp&n=0" and view["origin"] == "created"
    assert view["script"] == "Reviews" and view["scriptKey"] == "Review: {name}" + SEP + "app-erp"
    again = run(s, SCRIPT)
    assert again["changed"] is False and again["revision"] == first["revision"]
    assert again["counts"] == {"new": 0, "changed": 0, "unchanged": 4, "obsolete": 0}
    assert {r["name"]: r["viewId"] for r in again["recipes"]} == ids


def test_rerun_updates_and_reports_obsolete_recipes(synthetic):
    s = synthetic
    ids = {r["name"]: r["viewId"] for r in run(s, SCRIPT)["recipes"]}
    # Kafka's owner is 'finance' (the condition ignores case); Web Shop's becomes Finance
    resp = s.client.post(f"{s.base}/changes", json={"operations": [
        {"op": "setProperty", "owner": {"id": s.elements["app-shop"]}, "name": "Owner", "value": "Finance"}]})
    assert resp.status_code == 200, resp.text
    changed = SCRIPT.replace('= "Finance"', '= "Finance" and name != "Kafka"').replace("depth 1", "depth 2")
    body = check(s, changed)
    status = {r["name"]: (r["status"], r.get("changes")) for r in body["recipes"]}
    assert status == {"Review: ERP": ("changed", ["recipe"]), "Review: ERP Billing": ("changed", ["recipe"]),
                      "Review: Web Shop": ("new", None), "ERP impact": ("unchanged", None)}
    assert [o["name"] for o in body["obsolete"]] == ["Review: Kafka"]
    kept = run(s, changed)
    assert kept["counts"] == {"new": 1, "changed": 2, "unchanged": 1, "obsolete": 1}
    assert s.client.get(f"{s.base}/views/{ids['Review: Kafka']}").status_code == 200, "kept unless asked"
    assert s.client.get(f"{s.base}/views/{ids['Review: ERP']}").json()["recipe"] == "d=nb~2~app-erp&n=0"
    gone = run(s, changed, deleteObsolete=True)
    assert gone["obsolete"] == [{"viewId": ids["Review: Kafka"], "name": "Review: Kafka",
                                 "key": "Review: {name}" + SEP + "app-kafka", "deleted": True}]
    assert s.client.get(f"{s.base}/views/{ids['Review: Kafka']}").status_code == 404


def test_a_name_of_several_elements(synthetic):
    s = synthetic
    resp = s.client.post(f"{s.base}/changes", json={"operations": [
        {"op": "createElement", "type": "Node", "name": "ERP", "xmiIdentifier": "node-erp"}]})
    assert resp.status_code == 200, resp.text
    one_error(s, 'script "x"\ndiagram "D"\n  impact of "ERP"\n', 3,
              '"ERP" matches 2 elements', 'ApplicationComponent "ERP" (app-erp)', 'Node "ERP" (node-erp)')
    assert recipes(check(s, 'script "x"\ndiagram "D"\n  impact of Node "ERP"\n')) == {"D": "d=im~node-erp~i~5&n=0"}


def test_rerun_with_require_if_match(synthetic, monkeypatch):
    """Updates and deletes go with the model's revision, which an API with REQUIRE_IF_MATCH asks for."""
    from app.config import settings
    monkeypatch.setattr(settings, "require_if_match", True)
    s = synthetic
    run(s, SCRIPT)
    changed = SCRIPT.replace("depth 1", "depth 2").replace('= "Finance"', '= "Finance" and name != "Kafka"')
    body = run(s, changed, deleteObsolete=True)
    assert body["counts"]["changed"] == 2 and body["obsolete"][0]["deleted"] is True


def test_a_renamed_template_replaces_its_recipes(synthetic):
    s = synthetic
    run(s, SCRIPT)
    body = check(s, SCRIPT.replace("Review: {name}", "Check: {name}"))
    assert body["counts"] == {"new": 3, "changed": 0, "unchanged": 1, "obsolete": 3}


def test_a_script_with_errors_changes_nothing(synthetic):
    s = synthetic
    before = s.client.get(f"{s.base}").json()["revision"]
    resp = s.client.post(f"{s.base}/recipe-scripts/run", json={"script": SCRIPT + "  layout fancy\n"})
    assert resp.status_code == 422, resp.text
    body = resp.json()
    assert body["code"] == "SCRIPT_ERRORS" and "1 error" in body["message"]
    assert body["details"]["errors"][0]["line"] == 7
    assert s.client.get(f"{s.base}").json()["revision"] == before


def test_a_reader_checks_but_does_not_run(synthetic):
    s = synthetic
    headers = {"X-API-Key": READER_KEY}
    assert s.client.post(f"{s.base}/recipe-scripts/check", json={"script": SCRIPT}, headers=headers).status_code == 200
    assert s.client.post(f"{s.base}/recipe-scripts/run", json={"script": SCRIPT}, headers=headers).status_code == 403


def test_two_scripts_keep_to_their_own_recipes(synthetic):
    s = synthetic
    run(s, SCRIPT)
    other = run(s, SCRIPT.replace('"Reviews"', '"Other"'))
    assert other["counts"]["new"] == 4 and other["counts"]["obsolete"] == 0
    assert any("exists already" in w["message"] for w in other["warnings"])
