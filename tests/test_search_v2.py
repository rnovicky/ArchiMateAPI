"""
API-6: the search: ranked, paged per kind, with filters; `%` and `_` taken
literally, case folding beyond ASCII.

Names and properties come from tests/fixtures/build_synthetic_model.py. The
ones these tests rely on:

* "Kafka" and "Kafka Connect";
* eight element names with a word starting with "order" (Order, Order API,
  Order Handling, Order Record, Ordering, Create Order, Ship Order, Traceable
  orders), and "order" in the documentation of Kafka and of ERP;
* "Discount 50% Engine", "legacy_batch", "Účtování objednávky",
  "Praha – centrála";
* property Owner: Sales (Create Order, Web Shop), Finance (ERP, ERP Billing),
  finance (Kafka), Finance and Finance CZ in two languages (Účtování
  objednávky), Integration (relationship r-flow-shop-kafka), on two views;
* property Cost: 300 (Web Shop), 1200 (ERP), 90.5 (Kafka), n/a (legacy_batch);
* property Go-live: 2021-03-01 (ERP).
"""

import time

import pytest


def _search(model, **params):
    resp = model.client.get(f"{model.base}/search", params=params)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _names(group):
    return [item["name"] for item in group["items"]]


def _ranked(group):
    return [(item["name"], item["match"]["rank"]) for item in group["items"]]


# ---------------------------------------------------------------- shape

def test_default_kinds_and_envelopes(client, synthetic):
    body = _search(synthetic, q="kafka")
    assert set(body) == {"query", "elements", "relationships"}
    assert body["query"] == "kafka"
    assert body["relationships"] == {"items": [], "total": 0, "limit": 50, "offset": 0}
    assert (body["elements"]["total"], body["elements"]["limit"], body["elements"]["offset"]) == (2, 50, 0)


def test_items_are_complete_and_carry_the_match(client, synthetic):
    kafka = _search(synthetic, q="kafka")["elements"]["items"][0]
    assert kafka["match"] == {"fields": ["name"], "rank": 1}
    assert kafka["id"] == synthetic.elements["app-kafka"]
    assert kafka["type"] == "ApplicationComponent"
    assert kafka["documentation"].startswith("Message broker")
    assert sorted(p["propertyDefinitionName"] for p in kafka["properties"]) == ["Cost", "Owner"]


def test_only_requested_kinds_are_present(client, synthetic):
    body = _search(synthetic, q="order", kinds="views")
    assert set(body) == {"query", "views"}
    # "Order Process" by name; Overview by its documentation ("… the order flow").
    assert _ranked(body["views"]) == [("Order Process", 2), ("Overview", 6)]
    assert body["views"]["items"][1]["match"]["fields"] == ["documentation"]
    assert body["views"]["items"][0]["viewpoint"] == "Business Process Cooperation"

    assert set(_search(synthetic, q="order", kinds="views,elements,relationships")) == {
        "query", "elements", "relationships", "views"
    }


def test_empty_query_without_filters_is_empty(client, synthetic):
    for q in ("", "   "):
        body = _search(synthetic, q=q)
        assert body["elements"]["total"] == 0 and body["elements"]["items"] == []
        assert body["relationships"]["total"] == 0
    assert _search(synthetic)["query"] == ""


def test_unknown_model_is_not_found(client):
    assert client.get("/api/v2/models/999999/search", params={"q": "x"}).status_code == 404


# ---------------------------------------------------------------- ranking

def test_exact_name_ranks_first(client, synthetic):
    """Acceptance: `q=kafka` ranks the element named Kafka first."""
    assert _ranked(_search(synthetic, q="kafka")["elements"]) == [("Kafka", 1), ("Kafka Connect", 2)]


def test_all_six_ranks_in_order(client, synthetic):
    elements = _search(synthetic, q="order")["elements"]
    assert _ranked(elements) == [
        ("Order", 1),
        ("Order API", 2), ("Order Handling", 2), ("Order Record", 2), ("Ordering", 2),
        ("Create Order", 3), ("Ship Order", 3), ("Traceable orders", 3),
        ("ERP", 6), ("Kafka", 6),
    ]
    assert elements["total"] == 10
    assert elements["items"][-1]["match"] == {"fields": ["documentation"], "rank": 6}


def test_rank_four_is_a_match_inside_a_word(client, synthetic):
    assert _ranked(_search(synthetic, q="afka")["elements"]) == [("Kafka", 4), ("Kafka Connect", 4)]


def test_rank_five_is_a_property_value(client, synthetic):
    body = _search(synthetic, q="sales", **{"in": "name,properties"})
    assert _ranked(body["elements"]) == [("Sales Clerk", 2), ("Create Order", 5), ("Web Shop", 5)]
    assert body["elements"]["items"][1]["match"]["fields"] == ["properties"]


def test_every_matching_field_is_listed(client, synthetic):
    """An element named like its own Owner and documentation matches in all three."""
    created = client.post(
        f"{synthetic.base}/elements",
        json={"xmiIdentifier": "x", "type": "Goal", "name": "Zeta", "documentation": "All about zeta."},
    ).json()
    owner = next(
        d for d in client.get(f"{synthetic.base}/property-definitions").json()["items"] if d["name"] == "Owner"
    )
    client.post(
        f"{synthetic.base}/elements/{created['id']}/properties",
        json={"propertyDefinitionId": owner["id"], "value": "Team Zeta"},
    )
    (hit,) = _search(synthetic, q="zeta", **{"in": "documentation,properties,name"})["elements"]["items"]
    assert hit["match"] == {"fields": ["name", "documentation", "properties"], "rank": 1}


@pytest.mark.parametrize(
    "name,rank",
    [("Beta", 1), ("Betamax", 2), ("Alpha Beta", 3), ("Alpha-Beta", 3), ("alpha_beta", 3),
     ("v1.beta", 3), ("Alpha (beta)", 3), ("Alpha [beta]", 3), ("Alphabeta", 4), ("Alpha/beta", 4)],
)
def test_where_a_word_starts(client, model, name, rank):
    base = f"/api/v2/models/{model['id']}"
    client.post(f"{base}/elements", json={"xmiIdentifier": "e", "type": "Goal", "name": name})
    (hit,) = client.get(f"{base}/search", params={"q": "beta"}).json()["elements"]["items"]
    assert hit["match"]["rank"] == rank


def test_same_rank_is_ordered_by_name_then_unnamed_last(client, synthetic):
    """`layers=Other` without `q`: two named elements, then the two junctions, which have no name."""
    elements = _search(synthetic, layers="Other")["elements"]
    assert _names(elements) == ["Core Systems", "Praha – centrála", None, None]
    assert [e["type"] for e in elements["items"][2:]] == ["AndJunction", "OrJunction"]
    assert all(e["match"] == {"fields": [], "rank": 0} for e in elements["items"])


def test_relationships_are_searched_by_name(client, synthetic):
    relationships = _search(synthetic, q="order")["relationships"]
    assert relationships["total"] == 2
    assert [r["xmiIdentifier"] for r in relationships["items"]] == ["r-flow-shop-kafka", "r-flow-kafka-erp"]
    assert all(r["match"] == {"fields": ["name"], "rank": 2} for r in relationships["items"])
    assert relationships["items"][0]["sourceElementId"] == synthetic.elements["app-shop"]


# ---------------------------------------------------------------- literal text, case

@pytest.mark.parametrize(
    "q,expected",
    [
        ("50%", ["Discount 50% Engine"]),   # acceptance
        ("%", ["Discount 50% Engine"]),
        ("5_%", []),
        ("_", ["legacy_batch"]),
        ("y_b", ["legacy_batch"]),
        ("lega_y", []),
        ("\\", []),
        ("%%", []),
    ],
)
def test_wildcard_characters_are_literal(client, synthetic, q, expected):
    assert _names(_search(synthetic, q=q)["elements"]) == expected


def test_backslash_is_literal(client, model):
    base = f"/api/v2/models/{model['id']}"
    for i, name in enumerate(("C:\\temp", "C:/temp", "100%", "100\\%")):
        client.post(f"{base}/elements", json={"xmiIdentifier": f"e{i}", "type": "Artifact", "name": name})

    def names(q):
        return sorted(e["name"] for e in client.get(f"{base}/search", params={"q": q}).json()["elements"]["items"])

    assert names("\\") == ["100\\%", "C:\\temp"]
    assert names("C:\\") == ["C:\\temp"]
    assert names("\\%") == ["100\\%"]
    assert names("0%") == ["100%"]


@pytest.mark.parametrize("q", ["účt", "ÚČT", "Účtování", "OBJEDNÁVKY"])
def test_case_is_folded_for_every_letter(client, synthetic, q):
    """Acceptance: `q=účet`-style queries find names that differ in the case of non-ASCII letters."""
    assert _names(_search(synthetic, q=q)["elements"]) == ["Účtování objednávky"]


def test_non_ascii_name_in_other_case(client, synthetic):
    assert _names(_search(synthetic, q="CENTRÁLA")["elements"]) == ["Praha – centrála"]
    assert _ranked(_search(synthetic, q="praha – CENTRÁLA")["elements"]) == [("Praha – centrála", 1)]


def test_query_is_trimmed(client, synthetic):
    body = _search(synthetic, q="  kafka ")
    assert body["query"] == "  kafka "
    assert _ranked(body["elements"]) == [("Kafka", 1), ("Kafka Connect", 2)]


# ---------------------------------------------------------------- fields

def test_documentation_only(client, synthetic):
    elements = _search(synthetic, q="order", **{"in": "documentation"})["elements"]
    assert _ranked(elements) == [("ERP", 6), ("Kafka", 6)]


def test_name_only(client, synthetic):
    assert _search(synthetic, q="order", **{"in": "name"})["elements"]["total"] == 8


def test_property_values_are_searched_only_on_request(client, synthetic):
    assert _search(synthetic, q="finance")["elements"]["total"] == 0
    elements = _search(synthetic, q="finance", **{"in": "properties"})["elements"]
    # Účtování objednávky has two matching values and is still one row.
    assert _names(elements) == ["ERP", "ERP Billing", "Kafka", "Účtování objednávky"]
    assert elements["total"] == 4
    assert all(e["match"] == {"fields": ["properties"], "rank": 5} for e in elements["items"])


def test_property_search_covers_relationships_and_views(client, synthetic):
    body = _search(synthetic, q="integration", kinds="relationships,views", **{"in": "properties"})
    assert [r["xmiIdentifier"] for r in body["relationships"]["items"]] == ["r-flow-shop-kafka"]
    assert body["views"]["total"] == 0
    views = _search(synthetic, q="architecture", kinds="views", **{"in": "properties"})["views"]
    assert _names(views) == ["Overview"]


def test_property_search_limited_to_one_property(client, synthetic):
    """`0` occurs in the Cost of three elements, and in the Go-live date of ERP."""
    any_property = _search(synthetic, q="0", **{"in": "properties"})["elements"]
    assert _names(any_property) == ["ERP", "Kafka", "Web Shop"]

    go_live = _search(synthetic, q="0", property="Go-live", **{"in": "properties"})["elements"]
    assert _names(go_live) == ["ERP"]
    # "2021" is in no Cost: the Go-live value is not searched.
    assert _search(synthetic, q="2021", property="Cost", **{"in": "properties"})["elements"]["total"] == 0


# ---------------------------------------------------------------- filters

def test_property_and_value_without_query(client, synthetic):
    """Acceptance: `property=Owner&propertyValue=finance` lists the items with that value."""
    body = _search(synthetic, property="Owner", propertyValue="finance")
    # "Finance" and "finance" both count; "Finance CZ" alone would not.
    assert _names(body["elements"]) == ["ERP", "ERP Billing", "Kafka", "Účtování objednávky"]
    assert body["relationships"]["total"] == 0
    assert body["elements"]["items"][0]["match"] == {"fields": [], "rank": 0}

    integration = _search(synthetic, property="owner", propertyValue="INTEGRATION")
    assert integration["elements"]["total"] == 0
    assert [r["xmiIdentifier"] for r in integration["relationships"]["items"]] == ["r-flow-shop-kafka"]


def test_property_without_value_lists_what_has_the_property(client, synthetic):
    body = _search(synthetic, property="Owner", kinds="elements,relationships,views")
    # Compared as a set: where "Ú" sorts relative to "W" depends on the database's collation.
    assert set(_names(body["elements"])) == {
        "Create Order", "ERP", "ERP Billing", "Kafka", "Web Shop", "Účtování objednávky"
    }
    assert _names(body["elements"])[:4] == ["Create Order", "ERP", "ERP Billing", "Kafka"]
    assert body["relationships"]["total"] == 1
    assert _names(body["views"]) == ["Order Process", "Overview"]
    assert _search(synthetic, property="No such property")["elements"]["total"] == 0


def test_property_filter_narrows_a_text_search(client, synthetic):
    """"order" in the name, and an Owner of Sales: Create Order only."""
    body = _search(synthetic, q="order", property="Owner", propertyValue="sales")
    assert _ranked(body["elements"]) == [("Create Order", 3)]


def test_property_value_needs_a_property(client, synthetic):
    resp = client.get(f"{synthetic.base}/search", params={"propertyValue": "finance"})
    assert resp.status_code == 422
    assert resp.json()["code"] == "VALIDATION_ERROR"
    assert "propertyValue" in resp.json()["details"][0]


def test_element_type_filter(client, synthetic):
    body = _search(synthetic, q="order", elementTypes="BusinessProcess,DataObject")
    assert _ranked(body["elements"]) == [("Order Record", 2), ("Create Order", 3), ("Ship Order", 3)]
    # The filter is for elements; the relationships are searched as before.
    assert body["relationships"]["total"] == 2


def test_filters_without_query_apply_to_their_own_kind(client, synthetic):
    body = _search(synthetic, elementTypes="Goal,Requirement")
    assert _names(body["elements"]) == ["Fast Delivery", "Traceable orders"]
    assert body["relationships"] == {"items": [], "total": 0, "limit": 50, "offset": 0}

    flows = _search(synthetic, relationshipTypes="Flow")
    assert flows["elements"]["total"] == 0
    assert flows["relationships"]["total"] == 2

    assert _search(synthetic, elementTypes="Goal", kinds="views")["views"]["total"] == 0


def test_layer_filter(client, synthetic):
    assert _names(_search(synthetic, layers="Motivation")["elements"]) == ["Fast Delivery", "Traceable orders"]
    assert _search(synthetic, layers="Application")["elements"]["total"] == 11
    assert _search(synthetic, layers="Physical,Strategy")["elements"]["total"] == 2
    # With elementTypes, an element must pass both.
    both = _search(synthetic, layers="Application", elementTypes="ApplicationService,BusinessActor")
    assert _names(both["elements"]) == ["Order API"]
    assert _ranked(_search(synthetic, q="order", layers="Business")["elements"]) == [
        ("Order", 1), ("Ordering", 2), ("Create Order", 3), ("Ship Order", 3),
    ]


@pytest.mark.parametrize(
    "params,parameter",
    [
        ({"elementTypes": "BusinessActor,Nonsense"}, "elementTypes"),   # acceptance
        ({"relationshipTypes": "Flows"}, "relationshipTypes"),
        ({"layers": "application"}, "layers"),
        ({"kinds": "elements,folders"}, "kinds"),
        ({"in": "name,label"}, "in"),
    ],
)
def test_unknown_values_are_rejected(client, synthetic, params, parameter):
    resp = client.get(f"{synthetic.base}/search", params={"q": "x", **params})
    assert resp.status_code == 422, resp.text
    body = resp.json()
    assert body["code"] == "VALIDATION_ERROR"
    assert body["details"][0].startswith(f"query → {parameter}: unknown value(s): ")


# ---------------------------------------------------------------- paging

def test_paging_is_per_kind_and_keeps_the_total(client, synthetic):
    """Acceptance: the elements `total` stays correct with `limit=1`."""
    first = _search(synthetic, q="order", limit=1)
    assert first["elements"]["total"] == 10 and _names(first["elements"]) == ["Order"]
    assert first["relationships"]["total"] == 2 and len(first["relationships"]["items"]) == 1
    assert first["elements"]["limit"] == 1

    second = _search(synthetic, q="order", limit=1, offset=1)
    assert _names(second["elements"]) == ["Order API"]
    assert [r["xmiIdentifier"] for r in second["relationships"]["items"]] == ["r-flow-kafka-erp"]

    walked = []
    for offset in range(0, 10, 4):
        walked += _names(_search(synthetic, q="order", limit=4, offset=offset)["elements"])
    assert walked == _names(_search(synthetic, q="order")["elements"])


# ---------------------------------------------------------------- real model

@pytest.mark.real_model
def test_search_on_the_real_model(client, real_model):
    """Acceptance: an exact name ranks first; typical queries answer in under 200 ms."""
    body = _search(real_model, q="kafka")
    elements = body["elements"]
    assert elements["total"] > 0
    ranks = [e["match"]["rank"] for e in elements["items"]]
    assert ranks == sorted(ranks)
    if any(e["name"].casefold() == "kafka" for e in elements["items"]):
        assert elements["items"][0]["name"].casefold() == "kafka" and ranks[0] == 1

    for params in ({"q": "kafka"}, {"q": "a", "in": "name,documentation,properties"},
                   {"q": "order", "kinds": "elements,relationships,views"}):
        timings = []
        for _ in range(3):
            started = time.perf_counter()
            _search(real_model, **params)
            timings.append(time.perf_counter() - started)
        assert min(timings) < 0.2, (params, timings)
