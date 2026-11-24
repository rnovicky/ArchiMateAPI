"""
Release 2.1.0: what the ArchiMate Browser needed and 2.0.0 could not answer
(BL-22 to BL-30). The expected values are worked out by hand from
tests/fixtures/build_synthetic_model.py.
"""

import pytest


@pytest.fixture()
def s(synthetic):
    synthetic.e_xmi = {v: k for k, v in synthetic.elements.items()}
    synthetic.r_xmi = {v: k for k, v in synthetic.relationships.items()}

    def post(path, body, **kwargs):
        return synthetic.client.post(f"{synthetic.base}/graph/{path}", json=body, **kwargs)

    def get(path, **params):
        return synthetic.client.get(f"{synthetic.base}/{path}", params=params)

    synthetic.post, synthetic.get = post, get

    synthetic.folders = {}

    def walk(items):
        for item in items:
            if all(item[key] is None for key in ("refElementId", "refRelationshipId", "refViewId")):
                synthetic.folders[item["label"]] = item["id"]
                walk(item["children"])

    walk(get("organizations").json())
    return synthetic


def _xmi(items) -> list[str]:
    return sorted(item["xmiIdentifier"] for item in items)


OWNER_FINANCE = {"name": "Owner", "value": "Finance"}


# ---------------------------------------------------------------- BL-22: a property condition in the graph helpers

def test_neighbourhood_with_a_property_condition(s):
    """Kafka has four neighbours; of them only the ERP is owned by Finance."""
    kafka = s.elements["app-kafka"]
    plain = s.post("neighbourhood", {"seeds": [kafka], "depth": 1}).json()
    assert _xmi(plain["elements"]) == ["app-erp", "app-kafka", "app-kafka-connect", "app-shop", "grp-core"]

    body = s.post("neighbourhood", {"seeds": [kafka], "depth": 1, "property": OWNER_FINANCE}).json()
    assert _xmi(body["elements"]) == ["app-erp", "app-kafka"]
    assert _xmi(body["relationships"]) == ["r-flow-kafka-erp"]


def test_an_element_that_fails_the_condition_is_not_passed_through(s):
    """
    Two hops from Kafka. The shop is owned by Sales, so with "Owner =
    Finance" nothing behind the shop is reached, although the process
    behind it would be two hops away; ERP Billing, behind the ERP, is.
    """
    kafka = s.elements["app-kafka"]
    finance = s.post("neighbourhood", {"seeds": [kafka], "depth": 2, "property": OWNER_FINANCE}).json()
    assert _xmi(finance["elements"]) == ["app-erp", "app-erp-billing", "app-kafka"]

    has_owner = s.post("neighbourhood", {"seeds": [kafka], "depth": 2, "property": {"name": "owner"}}).json()
    assert _xmi(has_owner["elements"]) == ["app-erp", "app-erp-billing", "app-kafka", "app-shop", "proc-order"]


def test_a_seed_is_kept_whatever_the_condition_says(s):
    shop = s.elements["app-shop"]   # costs 300
    expensive = {"name": "Cost", "op": "gt", "value": "5000"}
    body = s.post("neighbourhood", {"seeds": [shop], "depth": 1, "property": expensive}).json()
    assert _xmi(body["elements"]) == ["app-shop"]


def test_the_operations_of_a_property_condition(s):
    kafka = s.elements["app-kafka"]

    def reached(condition):
        body = s.post("neighbourhood", {"seeds": [kafka], "depth": 1, "property": condition})
        assert body.status_code == 200, body.text
        return [x for x in _xmi(body.json()["elements"]) if x != "app-kafka"]

    assert reached({"name": "Owner", "op": "exists"}) == ["app-erp", "app-shop"]
    assert reached({"name": "Owner", "op": "missing"}) == ["app-kafka-connect", "grp-core"]
    assert reached({"name": "Owner", "op": "ne", "value": "finance"}) == ["app-kafka-connect", "app-shop", "grp-core"]
    assert reached({"name": "Owner", "op": "contains", "value": "ALE"}) == ["app-shop"]
    assert reached({"name": "Cost", "op": "gt", "value": "500"}) == ["app-erp"]
    assert reached({"name": "No such property"}) == []


def test_a_property_condition_is_validated(s):
    kafka = s.elements["app-kafka"]
    for condition in ({"name": "Owner", "op": "eq"}, {"name": ""}, {"name": "Owner", "op": "like", "value": "x"}, {"value": "x"}):
        resp = s.post("neighbourhood", {"seeds": [kafka], "property": condition})
        assert resp.status_code == 422, condition


def test_impact_and_expansion_counts_take_the_condition_too(s):
    kafka = s.elements["app-kafka"]
    plain = s.post("impact", {"start": [kafka], "maxDepth": 1}).json()
    narrowed = s.post("impact", {"start": [kafka], "maxDepth": 1, "property": OWNER_FINANCE}).json()
    assert {s.e_xmi[r["elementId"]] for r in narrowed["results"]} == {"app-erp"}
    assert len(plain["results"]) > len(narrowed["results"])

    counts = s.post("expansion-counts", {
        "elementIds": [kafka], "visibleIds": [kafka], "property": {"name": "Owner"},
    }).json()["counts"][str(kafka)]
    assert (counts["total"], counts["out"], counts["in"]) == (2, 1, 1)   # out: ERP; in: the shop
    assert counts["byType"] == [{"type": "Flow", "direction": "out", "count": 1}, {"type": "Flow", "direction": "in", "count": 1}]


def test_the_condition_is_part_of_the_etag(s):
    kafka = s.elements["app-kafka"]
    one = s.post("neighbourhood", {"seeds": [kafka], "property": OWNER_FINANCE}).headers["etag"]
    other = s.post("neighbourhood", {"seeds": [kafka], "property": {"name": "Owner", "value": "Sales"}}).headers["etag"]
    assert one != other
    again = s.post("neighbourhood", {"seeds": [kafka], "property": OWNER_FINANCE}, headers={"If-None-Match": one})
    assert again.status_code == 304


# ---------------------------------------------------------------- BL-24: more ways to name the set of a subgraph

APPLICATION_LAYER = [
    "app-discount", "app-erp", "app-erp-billing", "app-erp-stock", "app-kafka", "app-kafka-connect",
    "app-legacy", "app-orphan", "app-shop", "data-order", "svc-order-api",
]


def test_subgraph_of_a_layer(s):
    body = s.post("subgraph", {"layer": "Application"}).json()
    assert _xmi(body["elements"]) == APPLICATION_LAYER
    assert "r-flow-shop-kafka" in _xmi(body["relationships"]) and body["truncated"] is False
    assert "filtered" not in body


def test_subgraph_filters_narrow_the_set(s):
    sales = s.post("subgraph", {"layer": "Application", "property": {"name": "Owner", "value": "sales"}}).json()
    assert _xmi(sales["elements"]) == ["app-shop"]

    components = s.post("subgraph", {
        "layer": "Application", "elementTypes": ["ApplicationComponent"], "include": ["filtered"],
    }).json()
    assert _xmi(components["elements"]) == [x for x in APPLICATION_LAYER if x not in ("data-order", "svc-order-api")]
    assert components["filtered"]["elements"] == 2

    # `layers` as a filter on a set named otherwise: the ERP folder holds application components only
    folder = s.post("subgraph", {"folderId": s.folders["ERP domain"], "layers": ["Business"]}).json()
    assert folder["elements"] == []

    # also on a list of ids
    ids = [s.elements[x] for x in ("app-shop", "app-erp", "proc-order")]
    given = s.post("subgraph", {"elementIds": ids, "layers": ["Application"]}).json()
    assert _xmi(given["elements"]) == ["app-erp", "app-shop"]


def test_subgraph_of_a_relationship_type(s):
    """The ends of the two Flow relationships, and only Flow relationships between them."""
    body = s.post("subgraph", {"relationshipType": "Flow", "include": ["filtered"]}).json()
    assert _xmi(body["elements"]) == ["app-erp", "app-kafka", "app-shop"]
    assert _xmi(body["relationships"]) == ["r-flow-kafka-erp", "r-flow-shop-kafka"]
    assert body["filtered"] == {"elements": 0, "relationships": 0}


def test_subgraph_of_the_relationships_on_relationships(s):
    """
    goal -Influence-> (req -Association-> (shop -Flow-> kafka)). The set is
    the four elements at those ends; returned are the two relationships that
    end on a relationship and the Flow they are attached to, and not the
    Influence between the requirement and the goal.
    """
    body = s.post("subgraph", {"onRelationships": True, "include": ["filtered"]}).json()
    assert _xmi(body["elements"]) == ["app-kafka", "app-shop", "goal-fast", "req-trace"]
    assert _xmi(body["relationships"]) == ["r-assoc-req-flow", "r-flow-shop-kafka", "r-infl-goal-assoc"]
    assert body["filtered"] == {"elements": 0, "relationships": 1}   # r-infl-req-goal


def test_subgraph_wants_exactly_one_set(s):
    for body in ({"layer": "Application", "elementType": "Goal"}, {"onRelationships": False}, {"elementTypes": ["Goal"]},
                 {"layer": "Nowhere"}, {"relationshipType": "Flow", "onRelationships": True}):
        assert s.post("subgraph", body).status_code == 422, body


# ---------------------------------------------------------------- BL-25: relationships to leave out

def test_subgraph_without_some_relationships(s):
    ids = [s.elements[x] for x in ("app-erp", "app-erp-billing", "app-erp-stock")]
    whole = s.post("subgraph", {"elementIds": ids, "nesting": {}}).json()
    assert _xmi(whole["relationships"]) == ["r-agg-erp-stock", "r-comp-erp-billing"]
    assert len(whole["nesting"]["parentOf"]) == 2

    composition = s.relationships["r-comp-erp-billing"]
    body = s.post("subgraph", {
        "elementIds": ids, "nesting": {}, "excludeRelationshipIds": [composition, 999999], "include": ["filtered"],
    }).json()
    assert _xmi(body["relationships"]) == ["r-agg-erp-stock"]
    assert body["nesting"]["parentOf"] == {str(s.elements["app-erp-stock"]): s.elements["app-erp"]}
    assert body["nesting"]["nestedRelationshipIds"] == [s.relationships["r-agg-erp-stock"]]
    assert body["filtered"] == {"elements": 0, "relationships": 1}


def test_a_left_out_relationship_takes_what_is_attached_to_it_along(s):
    """Without the Flow, the Association that ends on it has nothing to end on."""
    ids = [s.elements[x] for x in ("app-shop", "app-kafka", "req-trace")]
    assert _xmi(s.post("subgraph", {"elementIds": ids}).json()["relationships"]) == ["r-assoc-req-flow", "r-flow-shop-kafka"]
    body = s.post("subgraph", {"elementIds": ids, "excludeRelationshipIds": [s.relationships["r-flow-shop-kafka"]]}).json()
    assert body["relationships"] == []


# ---------------------------------------------------------------- BL-30: what the filters left out

def test_neighbourhood_says_what_the_filters_left_out(s):
    kafka = s.elements["app-kafka"]
    assert "filtered" not in s.post("neighbourhood", {"seeds": [kafka]}).json()

    none = s.post("neighbourhood", {"seeds": [kafka], "include": ["filtered"]}).json()
    assert none["filtered"] == {"elements": 0, "relationships": 0}

    by_property = s.post("neighbourhood", {"seeds": [kafka], "property": OWNER_FINANCE, "include": ["filtered", "degree"]}).json()
    assert by_property["filtered"] == {"elements": 3, "relationships": 0}
    assert "degree" in by_property["elements"][0]

    # Only Aggregation is followed: the group is reached, three neighbours are not.
    by_type = s.post("neighbourhood", {"seeds": [kafka], "relationshipTypes": ["Aggregation"], "include": ["filtered"]}).json()
    assert _xmi(by_type["elements"]) == ["app-kafka", "grp-core"]
    assert by_type["filtered"] == {"elements": 3, "relationships": 0}

    # Everything is reached, but the two Flow relationships are not drawn.
    no_flow = s.post("neighbourhood", {
        "seeds": [kafka, s.elements["app-shop"], s.elements["app-erp"]], "depth": 0,
        "relationshipTypes": ["Serving"], "include": ["filtered"],
    }).json()
    assert no_flow["relationships"] == [] and no_flow["filtered"] == {"elements": 0, "relationships": 2}


# ---------------------------------------------------------------- BL-23, BL-29: the relationships list

def test_relationships_that_end_on_a_relationship(s):
    on = s.get("relationships", onRelationship="true").json()
    assert _xmi(on["items"]) == ["r-assoc-req-flow", "r-infl-goal-assoc"] and on["total"] == 2
    plain = s.get("relationships", onRelationship="false", limit=1000).json()
    assert plain["total"] == len(s.relationships) - 2
    assert not {"r-assoc-req-flow", "r-infl-goal-assoc"} & set(_xmi(plain["items"]))
    assert s.get("relationships", onRelationship="true", type="Influence").json()["total"] == 1
    assert s.get("relationships", onRelationship="maybe").status_code == 422


def test_relationships_with_their_ends(s):
    assert "ends" not in s.get("relationships", limit=3).json()

    body = s.get("relationships", onRelationship="true", include="ends").json()
    # goal -> (req -> (shop -> kafka)): every element and relationship on the way is there
    assert _xmi(body["ends"]["elements"]) == ["app-kafka", "app-shop", "goal-fast", "req-trace"]
    assert _xmi(body["ends"]["relationships"]) == ["r-assoc-req-flow", "r-flow-shop-kafka"]
    shop = next(e for e in body["ends"]["elements"] if e["xmiIdentifier"] == "app-shop")
    assert shop == {"id": s.elements["app-shop"], "xmiIdentifier": "app-shop", "type": "ApplicationComponent", "name": "Web Shop"}
    flow = next(r for r in body["ends"]["relationships"] if r["xmiIdentifier"] == "r-flow-shop-kafka")
    assert (flow["sourceElementId"], flow["targetElementId"]) == (s.elements["app-shop"], s.elements["app-kafka"])

    page = s.get("relationships", type="Composition", include="ends").json()
    assert _xmi(page["ends"]["elements"]) == ["app-erp", "app-erp-billing"] and page["ends"]["relationships"] == []
    assert s.get("relationships", include="everything").status_code == 422


def test_relationships_sorted_by_their_ends(s):
    def order(**params):
        body = s.get("relationships", sort="ends", **params)
        assert body.status_code == 200, body.text
        return [item["xmiIdentifier"] for item in body.json()["items"]]

    # Database, Order API, Ordering, Web Shop
    assert order(type="Serving") == ["r-serv-db-erp", "r-serv-api-shop", "r-serv-ordering-customer", "r-serv-shop-order"]
    # one source, two targets: ERP -> ERP Billing | ERP Stock | Order API | Order Record
    assert order(sourceElementId=s.elements["app-erp"]) == [
        "r-comp-erp-billing", "r-agg-erp-stock", "r-real-erp-api", "r-access-erp-data",
    ]
    # a junction has no name: its relationships come after the named sources
    triggering = order(type="Triggering")
    assert triggering[0] == "r-trig-order-and" and set(triggering[1:]) == {"r-trig-and-invoice", "r-trig-and-or", "r-trig-or-ship"}
    # paging keeps the order
    assert order(type="Serving", limit=2, offset=2) == ["r-serv-ordering-customer", "r-serv-shop-order"]
    assert [i["id"] for i in s.get("relationships", sort="id", limit=1000).json()["items"]] == sorted(s.relationships.values())
    assert s.get("relationships", sort="name").status_code == 422


# ---------------------------------------------------------------- BL-26: folder contents in the order of the model

def test_folder_contents_in_model_order(s):
    folder = s.folders["Application"]
    by_name = s.get(f"organizations/{folder}/contents", recursive="false", kinds="elements").json()["elements"]
    in_model = s.get(f"organizations/{folder}/contents", recursive="false", kinds="elements", order="model").json()["elements"]
    filed = ["app-shop", "app-kafka", "app-kafka-connect", "svc-order-api", "data-order", "app-discount", "app-legacy"]
    assert [i["xmiIdentifier"] for i in in_model["items"]] == filed
    assert [i["xmiIdentifier"] for i in by_name["items"]] != filed and _xmi(by_name["items"]) == sorted(filed)
    assert in_model["total"] == by_name["total"] == 7

    page = s.get(f"organizations/{folder}/contents", recursive="false", order="model", limit=2, offset=3).json()
    assert [i["xmiIdentifier"] for i in page["elements"]["items"]] == ["svc-order-api", "data-order"]
    assert page["relationships"]["items"] == [] and page["views"]["total"] == 0

    below = s.get(f"organizations/{folder}/contents", order="model").json()["elements"]
    assert below["total"] == 10 and _xmi(below["items"]) == sorted(filed + ["app-erp", "app-erp-billing", "app-erp-stock"])

    views = s.get(f"organizations/{s.folders['Views']}/contents", order="model", kinds="views").json()["views"]
    assert _xmi(views["items"]) == ["v-order", "v-overview", "v-tech"]
    assert s.get(f"organizations/{folder}/contents", order="size").status_code == 422


def test_the_order_is_part_of_the_etag(s):
    folder = s.folders["Application"]
    by_name = s.get(f"organizations/{folder}/contents").headers["etag"]
    assert s.get(f"organizations/{folder}/contents", order="model").headers["etag"] != by_name
    assert s.get(f"organizations/{folder}/contents", order="name").headers["etag"] == by_name


# ---------------------------------------------------------------- BL-27: a view with what it refers to

def test_view_content_with_its_concepts(s):
    view = s.views["v-overview"]
    plain = s.get(f"views/{view}/content").json()
    assert set(plain) == {"view", "nodes", "connections"}

    body = s.get(f"views/{view}/content", include="concepts").json()
    assert {k: body[k] for k in plain} == plain
    # eight elements drawn; the note names the ERP, which is drawn anyway
    assert _xmi(body["elements"]) == [
        "app-erp", "app-erp-billing", "app-erp-stock", "app-kafka", "app-kafka-connect", "app-shop", "goal-fast", "req-trace",
    ]
    # five relationships drawn; the note "Asynchronous" names one of them
    assert _xmi(body["relationships"]) == [
        "r-assoc-req-flow", "r-flow-kafka-erp", "r-flow-shop-kafka", "r-infl-goal-assoc", "r-spec-connect-kafka",
    ]
    assert [e["id"] for e in body["elements"]] == sorted(e["id"] for e in body["elements"])
    assert set(body["elements"][0]) == {"id", "xmiIdentifier", "type", "name"}
    assert {"sourceElementId", "targetRelationshipId", "accessType"} <= set(body["relationships"][0])

    empty = s.get(f"views/{s.views['v-empty']}/content", include="concepts").json()
    assert empty["elements"] == [] and empty["relationships"] == []
    assert s.get(f"views/{view}/content", include="everything").status_code == 422


def test_every_reference_of_a_view_is_in_its_concepts(s):
    """Whatever a node or connection refers to can be looked up in the same response."""
    for view in s.views.values():
        body = s.get(f"views/{view}/content", include="concepts").json()
        elements = {e["id"] for e in body["elements"]}
        relationships = {r["id"] for r in body["relationships"]}
        todo = list(body["nodes"])
        while todo:
            node = todo.pop()
            todo += node["children"]
            for key in ("elementRefId", "conceptRefElementId"):
                assert node[key] is None or node[key] in elements
            assert node["conceptRefRelationshipId"] is None or node["conceptRefRelationshipId"] in relationships
        for connection in body["connections"]:
            assert connection["relationshipRefId"] is None or connection["relationshipRefId"] in relationships


# ---------------------------------------------------------------- BL-28: property conditions on views and in the search

def test_views_by_property(s):
    def views(**params):
        body = s.get("views", **params)
        assert body.status_code == 200, body.text
        return _xmi(body.json()["items"])

    assert views(property="Owner") == ["v-order", "v-overview"]
    assert views(property="Owner", propertyOp="missing") == ["v-empty", "v-tech"]
    assert views(property="owner", propertyValue="sales") == ["v-order"]
    assert views(property="Owner", propertyOp="contains", propertyValue="ARCH") == ["v-overview"]
    assert views(property="Owner", propertyOp="ne", propertyValue="Sales") == ["v-empty", "v-overview", "v-tech"]
    assert views(property="Owner", elementId=s.elements["app-erp"]) == ["v-overview"]
    assert s.get("views", propertyValue="Sales").status_code == 422
    assert s.get("views", property="Owner", propertyOp="eq").status_code == 422


def test_search_by_property_with_an_operation(s):
    def found(**params):
        body = s.get("search", kinds="elements,relationships,views", **params)
        assert body.status_code == 200, body.text
        return {kind: _xmi(group["items"]) for kind, group in body.json().items() if kind != "query"}

    contains = found(property="Owner", propertyOp="contains", propertyValue="fin")
    assert contains == {
        "elements": ["app-erp", "app-erp-billing", "app-kafka", "proc-invoice"], "relationships": [], "views": [],
    }
    missing = found(property="Owner", propertyOp="missing")
    assert missing["views"] == ["v-empty", "v-tech"]
    assert "r-flow-shop-kafka" not in missing["relationships"] and len(missing["relationships"]) == len(s.relationships) - 1
    assert "app-erp" not in missing["elements"] and "app-orphan" in missing["elements"]

    # as before 2.1.0: a property alone means "has it", with a value "equals"
    assert found(property="Owner")["views"] == ["v-order", "v-overview"]
    assert found(property="Owner", propertyValue="SALES")["elements"] == ["app-shop", "proc-order"]
    # together with a text
    assert found(q="erp", property="Owner", propertyOp="ne", propertyValue="Finance")["elements"] == ["app-erp-stock", "art-jar", "wp-migrate"]

    assert s.get("search", propertyOp="missing").status_code == 422
    assert s.get("search", property="Owner", propertyOp="contains").status_code == 422
    assert s.get("search", property="Owner", propertyOp="like", propertyValue="x").status_code == 422


def test_a_reader_may_use_all_of_it(s):
    from .conftest import READER_KEY

    reader = {"X-API-Key": READER_KEY}
    assert s.post("subgraph", {"layer": "Application", "property": OWNER_FINANCE}, headers=reader).status_code == 200
    assert s.client.get(f"{s.base}/relationships", params={"include": "ends", "sort": "ends"}, headers=reader).status_code == 200
