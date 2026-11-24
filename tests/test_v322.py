"""
Release 3.22.0, for the ArchiMate Browser 2.30.0: recipes, created views that hold the recipe of a generated
diagram (the parameters of a Browser link) instead of a drawing (CREATED_VIEWS.md, "Recipes").
"""

from __future__ import annotations

import pytest

from .conftest import READER_KEY
from .test_v315 import Shop, _create, _import, _xml

RECIPE = "d=nb~1~ba1&f=ty~-Location&n=1"


@pytest.fixture()
def shop(client) -> Shop:
    resp = _import(client, _xml())
    assert resp.status_code == 201, resp.text
    return Shop(client, resp.json()["model"])


def _recipe(shop: Shop, recipe: str = RECIPE, **body):
    return shop.client.post(f"{shop.base}/views", json={"name": "Customer and around", "recipe": recipe, **body})


def test_a_recipe_is_a_created_view_with_its_recipe_and_no_content(shop):
    resp = _recipe(shop, documentation="The customer, one step out")
    assert resp.status_code == 201, resp.text
    v = resp.json()
    assert v["origin"] == "created" and v["recipe"] == RECIPE and v["documentation"] == "The customer, one step out"
    content = shop.client.get(f"{shop.base}/views/{v['id']}/content").json()
    assert content["nodes"] == [] and content["connections"] == []
    listed = {x["id"]: x for x in shop.client.get(f"{shop.base}/views", params={"origin": "created"}).json()["items"]}
    assert listed[v["id"]]["recipe"] == RECIPE
    # other views have none
    assert all(x["recipe"] is None for x in shop.client.get(f"{shop.base}/views", params={"origin": "source"}).json()["items"])


def test_a_link_is_stored_as_its_recipe(shop):
    v = _recipe(shop, "http://127.0.0.1:8090/#model=created-views-model&element=ba1&d=nb~1~ba1&lo=b&vn=Mine").json()
    assert v["recipe"] == "d=nb~1~ba1&lo=b", "without the model, the selection and the proposed name"
    assert _recipe(shop, "#d=el~ba1.br1").json()["recipe"] == "d=el~ba1.br1"


@pytest.mark.parametrize("recipe, message", [
    ("f=ty~-Location", "needs d="),
    ("model=x&element=ba1", "needs d="),
    ("d=v~view1", "stored view"),
    ("d=nb~1~ba1&d=nb~2~ba1", "once"),
    ("d=el~" + "x" * 9000, "at most"),
])
def test_what_is_not_a_recipe(shop, recipe, message):
    resp = _recipe(shop, recipe)
    assert resp.status_code == 422 and message in resp.text, resp.text


def test_a_recipe_has_no_content_and_copies_no_view(shop):
    e, r = shop.ids("elements"), shop.ids("relationships")
    both = _recipe(shop, content={"nodes": [{"ref": "a", "elementId": e["ba1"], "x": 0, "y": 0, "w": 120, "h": 55}]})
    assert both.status_code == 422 and "no content" in both.text
    assert _recipe(shop, basedOn="view1").status_code == 422
    v = _recipe(shop).json()
    put = shop.client.put(f"{shop.base}/views/{v['id']}/content", json={"nodes": [], "connections": []})
    assert put.status_code == 409 and "is a recipe" in put.text
    assert r  # the shop has relationships; the recipe names none of them


def test_a_recipe_is_renamed_changed_and_deleted(shop):
    v = _recipe(shop).json()
    url = f"{shop.base}/views/{v['id']}"
    renamed = shop.client.put(url, json={"name": "Renamed", "recipe": "#model=x&d=nb~2~ba1"}, headers={"If-Match": f'"{v["version"]}"'})
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["name"] == "Renamed" and renamed.json()["recipe"] == "d=nb~2~ba1"
    assert renamed.json()["version"] != v["version"]
    assert shop.client.put(url, json={"recipe": "d=v~view1"}).status_code == 422
    assert shop.client.delete(url).status_code == 204
    assert shop.client.get(url).status_code == 404


def test_only_a_recipe_takes_a_recipe(shop):
    drawn = _create(shop).json()
    resp = shop.client.put(f"{shop.base}/views/{drawn['id']}", json={"recipe": RECIPE})
    assert resp.status_code == 409 and "not a recipe" in resp.text
    source = shop.ids("views")["view1"]
    assert shop.client.put(f"{shop.base}/views/{source}", json={"recipe": RECIPE}).status_code == 409


def test_recipes_in_the_changes(shop):
    client = shop.client
    resp = client.post(f"{shop.base}/changes", json={"operations": [
        {"op": "createView", "ref": "r", "name": "From the changes", "recipe": "#model=m&d=ty~BusinessActor"},
        {"op": "updateView", "view": {"ref": "r"}, "documentation": "All actors"},
    ]})
    assert resp.status_code == 200, resp.text
    vid = resp.json()["results"][0]["id"]
    v = client.get(f"{shop.base}/views/{vid}").json()
    assert v["recipe"] == "d=ty~BusinessActor" and v["documentation"] == "All actors"
    bad = client.post(f"{shop.base}/changes", json={"operations": [
        {"op": "updateView", "view": {"id": vid}, "recipe": "d=v~view1"}]})
    assert bad.status_code == 422
    drawn = _create(shop).json()
    refused = client.post(f"{shop.base}/changes", json={"operations": [
        {"op": "updateView", "view": {"id": drawn["id"]}, "recipe": RECIPE}]})
    assert refused.status_code == 409


def test_a_reader_makes_no_recipe(shop, unauthenticated_client):
    unauthenticated_client.headers.update({"X-API-Key": READER_KEY})
    resp = unauthenticated_client.post(f"{shop.base}/views", json={"name": "x", "recipe": RECIPE})
    assert resp.status_code == 403


def test_an_update_from_the_source_keeps_a_recipe(shop):
    v = _recipe(shop).json()
    resp = _import(shop.client, _xml(grouping=False), replace="true")
    assert resp.status_code == 200, resp.text
    again = shop.client.get(f"{shop.base}/views/{v['id']}").json()
    assert again["recipe"] == RECIPE and again["origin"] == "created"


def test_the_export_leaves_recipes_out(shop):
    v = _recipe(shop).json()
    drawn = _create(shop).json()
    full = shop.client.get(f"{shop.base}/export", params={"include": "created"})
    assert full.status_code == 200
    assert drawn["xmiIdentifier"].encode() in full.content
    assert v["xmiIdentifier"].encode() not in full.content
