"""HLP-8: the `ids` filter on the element, relationship and view lists."""

import pytest

LISTS = ("elements", "relationships", "views")


def _ids(model, kind):
    return {"elements": model.elements, "relationships": model.relationships, "views": model.views}[kind]


def _get(model, kind, ids, **params):
    return model.client.get(f"{model.base}/{kind}", params={"ids": ids, **params})


@pytest.mark.parametrize("kind", LISTS)
def test_only_the_named_items_are_returned(client, synthetic, kind):
    wanted = sorted(_ids(synthetic, kind).values())[1:3]
    body = _get(synthetic, kind, ",".join(map(str, wanted))).json()
    assert body["total"] == 2
    assert sorted(item["id"] for item in body["items"]) == wanted
    # The items are complete, as in the unfiltered list.
    assert "properties" in body["items"][0]


@pytest.mark.parametrize("kind", LISTS)
def test_unknown_ids_are_ignored(client, synthetic, kind):
    known = next(iter(_ids(synthetic, kind).values()))
    body = _get(synthetic, kind, f"999999,{known},888888").json()
    assert [item["id"] for item in body["items"]] == [known]
    assert _get(synthetic, kind, "999999").json()["total"] == 0


@pytest.mark.parametrize("kind", LISTS)
def test_ids_of_another_model_are_ignored(client, synthetic, model, kind):
    known = next(iter(_ids(synthetic, kind).values()))
    other = client.get(f"/api/v2/models/{model['id']}/{kind}", params={"ids": str(known)}).json()
    assert other["items"] == [] and other["total"] == 0


@pytest.mark.parametrize("kind", LISTS)
@pytest.mark.parametrize("ids", ["abc", "1,two,3", "1.5", "1;2"])
def test_ids_that_are_not_integers_are_rejected(client, synthetic, kind, ids):
    resp = _get(synthetic, kind, ids)
    assert resp.status_code == 422, resp.text
    body = resp.json()
    assert body["code"] == "VALIDATION_ERROR"
    assert body["details"] == ["query → ids: must be a comma-separated list of integer ids."]


@pytest.mark.parametrize("kind", LISTS)
def test_at_most_1000_ids(client, synthetic, kind):
    assert _get(synthetic, kind, ",".join(str(i) for i in range(1, 1001))).status_code == 200
    too_many = _get(synthetic, kind, ",".join(str(i) for i in range(1, 1002)))
    assert too_many.status_code == 422
    assert too_many.json()["details"] == ["query → ids: at most 1000 ids may be given, got 1001."]


def test_spaces_and_repeats_are_tolerated(client, synthetic):
    shop, erp = synthetic.elements["app-shop"], synthetic.elements["app-erp"]
    body = _get(synthetic, "elements", f" {erp}, {shop} ,{erp},").json()
    # Ordered by id, whatever the order of the parameter.
    assert [item["id"] for item in body["items"]] == sorted([shop, erp])


def test_an_empty_list_returns_nothing(client, synthetic):
    """`ids=` is a list of no ids, not a missing filter."""
    assert _get(synthetic, "elements", "").json()["total"] == 0
    assert client.get(f"{synthetic.base}/elements").json()["total"] == 30


def test_ids_combine_with_the_other_filters_and_with_paging(client, synthetic):
    ids = ",".join(str(synthetic.elements[x]) for x in ("app-shop", "app-erp", "proc-order", "goal-fast"))
    components = _get(synthetic, "elements", ids, type="ApplicationComponent").json()
    assert sorted(e["name"] for e in components["items"]) == ["ERP", "Web Shop"]

    page = _get(synthetic, "elements", ids, limit=3, offset=3).json()
    assert page["total"] == 4 and len(page["items"]) == 1

    flow = synthetic.relationships["r-flow-shop-kafka"]
    serving = synthetic.relationships["r-serv-api-shop"]
    flows = _get(synthetic, "relationships", f"{flow},{serving}", type="Flow").json()
    assert [r["id"] for r in flows["items"]] == [flow]

    erp = synthetic.elements["app-erp"]
    views = f"{synthetic.views['v-overview']},{synthetic.views['v-order']}"
    shown = _get(synthetic, "views", views, elementId=erp).json()
    assert [v["name"] for v in shown["items"]] == ["Overview"]


def test_ids_work_in_v1_too(client, synthetic):
    """The list handlers are shared by both versions."""
    shop = synthetic.elements["app-shop"]
    body = client.get(f"/api/v2/models/{synthetic.id}/elements", params={"ids": str(shop)}).json()
    assert [e["name"] for e in body["items"]] == ["Web Shop"]


# ---------------------------------------------------------------- name filters

def test_element_name_filter_is_literal_and_folds_every_letter(client, synthetic):
    def names(value):
        return sorted(e["name"] for e in client.get(f"{synthetic.base}/elements", params={"name": value}).json()["items"])

    assert names("50%") == ["Discount 50% Engine"]
    assert names("y_b") == ["legacy_batch"]
    assert names("%") == ["Discount 50% Engine"]
    assert names("ÚČTOVÁNÍ") == ["Účtování objednávky"]
    assert names("kafka") == ["Kafka", "Kafka Connect"]


def test_relationship_name_filter(client, synthetic):
    def found(value):
        body = client.get(f"{synthetic.base}/relationships", params={"name": value}).json()
        return sorted(r["xmiIdentifier"] for r in body["items"])

    assert found("ORDER EV") == ["r-flow-kafka-erp", "r-flow-shop-kafka"]
    assert found("nightly") == ["r-assoc-legacy-erp"]
    assert found("%") == []
