"""
Release 3.28.0: all the recipes a recipe script made, deleted at once (`POST …/recipe-scripts/delete-recipes`).

The model is the synthetic test model (tests/fixtures/build_synthetic_model.py).
"""

from __future__ import annotations

from .conftest import READER_KEY

SCRIPT = """script "Owners"
for each ApplicationComponent where @Owner = "Finance"
  diagram "Around {name}"
    neighbourhood depth 1
"""


def views_of(s, name: str) -> list[dict]:
    return [v for v in s.all("views") if v.get("script") == name]


def delete(s, **body):
    return s.client.post(f"{s.base}/recipe-scripts/delete-recipes", json=body)


def test_deleting_the_recipes_of_a_script(synthetic):
    s = synthetic
    s.client.post(f"{s.base}/recipe-scripts/run", json={"script": SCRIPT})
    made = views_of(s, "Owners")
    assert len(made) == 3
    assert s.client.post(f"{s.base}/recipe-scripts/delete-recipes", json={"script": "Owners"},
                         headers={"X-API-Key": READER_KEY}).status_code == 403
    resp = delete(s, script="Owners")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert sorted(d["id"] for d in body["deleted"]) == sorted(v["id"] for v in made)
    assert body["forgotten"] is False and body["revision"] == s.client.get(s.base).json()["revision"]
    assert views_of(s, "Owners") == []
    # the text stays, listed with no recipes; forgetting it as well
    listed = {x["name"]: x for x in s.client.get(f"{s.base}/recipe-scripts").json()}
    assert listed["Owners"]["recipes"] == 0 and listed["Owners"]["stored"] is True
    again = delete(s, script="Owners", forget=True).json()
    assert again["deleted"] == [] and again["forgotten"] is True
    assert s.client.get(f"{s.base}/recipe-scripts").json() == []
    assert delete(s, script="Owners").status_code == 404


def test_a_detached_recipe_and_other_scripts_stay(synthetic):
    s = synthetic
    s.client.post(f"{s.base}/recipe-scripts/run", json={"script": SCRIPT})
    s.client.post(f"{s.base}/recipe-scripts/run", json={"script": SCRIPT.replace("Owners", "Other")})
    one = views_of(s, "Owners")[0]
    text = s.client.get(f"{s.base}/views/{one['id']}/recipe-script").json()["script"]
    assert s.client.put(f"{s.base}/views/{one['id']}/recipe-script",
                        json={"script": text, "detach": True}).status_code == 200
    assert len(delete(s, script="Owners").json()["deleted"]) == 2
    assert len(views_of(s, "Other")) == 3
    assert s.client.get(f"{s.base}/views/{one['id']}").status_code == 200


def test_an_expected_revision_that_is_not_the_models(synthetic):
    s = synthetic
    s.client.post(f"{s.base}/recipe-scripts/run", json={"script": SCRIPT})
    revision = s.client.get(s.base).json()["revision"]
    resp = delete(s, script="Owners", expectedRevision=revision - 1)
    assert resp.status_code == 409 and resp.json()["code"] == "REVISION_MISMATCH"
    assert len(views_of(s, "Owners")) == 3
    assert delete(s, script="Owners", expectedRevision=revision).status_code == 200
