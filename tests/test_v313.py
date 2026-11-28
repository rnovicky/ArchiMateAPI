"""
Release 3.13.0: hide rules in the diagram filter (relationships left out by their type and the types of
their ends, `hideRelationships`), and the export of a model as an SQLite database.
"""

from __future__ import annotations


def _all(synthetic, **extra):
    return synthetic.client.post(f"{synthetic.base}/graph/subgraph",
                                 json={"elementIds": list(synthetic.elements.values()), **extra})


def test_a_hide_rule_leaves_out_matching_relationships(synthetic):
    full = _all(synthetic).json()
    types = {e["id"]: e["type"] for e in full["elements"]}
    flows = [r for r in full["relationships"] if r["type"] == "Flow" and r.get("sourceElementId") in types]
    assert flows, "the synthetic model has flows"
    sample = flows[0]
    source, target = types[sample["sourceElementId"]], types.get(sample["targetElementId"])
    rule = {"type": "Flow", "sourceType": source, "targetType": target}
    hidden = _all(synthetic, hideRelationships=[rule]).json()
    left = {r["id"] for r in hidden["relationships"]}
    gone = {r["id"] for r in full["relationships"] if r["type"] == "Flow"
            and types.get(r.get("sourceElementId")) == source and types.get(r.get("targetElementId")) == target}
    assert sample["id"] not in left and not gone & left
    attached: set[int] = set()  # on a hidden relationship, at any depth
    while True:
        more = {r["id"] for r in full["relationships"] if r["id"] not in attached
                and ({r.get("sourceRelationshipId"), r.get("targetRelationshipId")} & (gone | attached))}
        if not more:
            break
        attached |= more
    assert left == {r["id"] for r in full["relationships"]} - gone - attached, "the others stay; those on a hidden one go"
    assert len(hidden["elements"]) == len(full["elements"]), "elements are not filtered by a hide rule"
    # only the source's type: every relationship from such an element
    from_source = _all(synthetic, hideRelationships=[{"sourceType": source}]).json()
    assert all(types.get(r.get("sourceElementId")) != source for r in from_source["relationships"])


def test_hide_rules_in_the_neighbourhood_and_the_expansion_counts(synthetic):
    erp = synthetic.elements["app-erp"]
    base = f"{synthetic.base}/graph"
    full = synthetic.client.post(f"{base}/neighbourhood", json={"seeds": [erp], "depth": 1}).json()
    rel_types = {r["type"] for r in full["relationships"]}
    one = sorted(rel_types)[0]
    hidden = synthetic.client.post(f"{base}/neighbourhood", json={
        "seeds": [erp], "depth": 1, "hideRelationships": [{"type": one}]}).json()
    assert one not in {r["type"] for r in hidden["relationships"]}
    counts = lambda **x: synthetic.client.post(f"{base}/expansion-counts", json={  # noqa: E731
        "elementIds": [erp], "byType": True, **x}).json()["counts"][str(erp)]
    assert one not in {b["type"] for b in counts(hideRelationships=[{"type": one}])["byType"]}
    assert one in {b["type"] for b in counts()["byType"]}


def test_a_hide_rule_needs_something(synthetic):
    resp = _all(synthetic, hideRelationships=[{}])
    assert resp.status_code == 422
    assert _all(synthetic, hideRelationships=[{"sourceType": "NoSuchType"}]).status_code == 422
    assert _all(synthetic, hideRelationships=[{"targetType": "Relationship"}]).status_code == 200


def test_a_model_exported_as_an_sqlite_database(client, synthetic, tmp_path):
    import sqlite3

    resp = client.get(f"{synthetic.base}/export", params={"format": "sqlite"})
    assert resp.status_code == 200 and resp.headers["content-type"] == "application/vnd.sqlite3"
    assert resp.headers["content-disposition"] == f'attachment; filename="model_{synthetic.id}.sqlite"'
    path = tmp_path / "m.sqlite"
    path.write_bytes(resp.content)
    db = sqlite3.connect(path)
    count = lambda table: db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]  # noqa: E731
    assert db.execute("SELECT id, name FROM models").fetchall() == [(synthetic.id, synthetic.model["name"])]
    assert count("elements") == len(synthetic.elements) and count("relationships") == len(synthetic.relationships)
    assert count("views") == len(synthetic.views)
    stats = client.get(f"{synthetic.base}/stats").json()
    assert count("properties") > 0 and count("nodes") > 0 and count("connections") > 0 and count("organizations") > 0
    assert count("elements") == stats["elements"]["total"]
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert not tables & {"users", "api_keys", "change_log", "model_links"}, "nothing about who uses the API"
    assert db.execute("SELECT version_num FROM alembic_version").fetchone()[0] == "0015"
    assert db.execute("PRAGMA foreign_key_check").fetchall() == [], "every reference is inside the file"
    db.close()
    assert client.get("/api/v2/models/999999/export", params={"format": "sqlite"}).status_code == 404


# ---------------------------------------------------------------- 3.13.1: the folded copies of the searched texts (BL-54)

def test_search_and_filters_find_text_whatever_its_case_also_after_a_change(client, model):
    base = f"/api/v2/models/{model['id']}"
    e = client.post(f"{base}/elements", json={"xmiIdentifier": "e-u", "type": "BusinessObject", "name": "ÚČET Zákazníka",
                                              "documentation": "Straße"}).json()
    found = lambda q, **x: [i["id"] for i in client.get(f"{base}/search", params={"q": q, **x}).json()["elements"]["items"]]  # noqa: E731
    assert found("účet") == [e["id"]] and found("zákazníka") == [e["id"]]
    assert found("STRASSE") == [e["id"]], "casefold, not lower: ß is ss"
    assert [i["id"] for i in client.get(f"{base}/elements", params={"name": "účet"}).json()["items"]] == [e["id"]]
    client.put(f"{base}/elements/{e['id']}", json={"name": "Faktura"})
    assert found("účet") == [] and found("FAKTURA") == [e["id"]], "the folded copy follows a change"
    changes = client.post(f"{base}/changes", json={"operations": [
        {"op": "setProperty", "owner": {"id": e["id"]}, "name": "Vlastník", "value": "Obchodní ODDĚLENÍ"}]})
    assert changes.status_code == 200
    assert found("oddělení", **{"in": "properties"}) == [e["id"]]
    listed = client.get(f"{base}/elements", params={"property": "Vlastník", "propertyValue": "obchodní oddělení"}).json()
    assert [i["id"] for i in listed["items"]] == [e["id"]]
    assert "nameFolded" not in client.get(f"{base}/elements/{e['id']}").json(), "not part of the answer"
    history = client.get(f"{base}/history", params={"kind": "element"}).json()["items"]
    assert all("nameFolded" not in (h["after"] or {}) for h in history), "nor of the record of changes"


def test_0010_fills_the_folded_copies(tmp_path):
    from .test_migrations import alembic, connect

    db = tmp_path / "migration.db"
    alembic(db, "upgrade", "0009")
    with connect(db) as connection:
        connection.executescript(
            """
            INSERT INTO models(id, xmi_identifier, name, etag_salt) VALUES (1, 'm', 'One', 'aa');
            INSERT INTO elements(id, model_id, xmi_identifier, type, name, documentation) VALUES (1, 1, 'e', 'BusinessActor', 'ÚČET', NULL);
            INSERT INTO property_definitions(id, model_id, xmi_identifier, name, data_type) VALUES (1, 1, 'p', 'Owner', 'string');
            INSERT INTO properties(property_definition_id, element_id, value) VALUES (1, 1, 'Straße');
            """
        )
        connection.commit()
    alembic(db, "upgrade", "head")
    with connect(db) as connection:
        assert connection.execute("SELECT name_folded, documentation_folded FROM elements").fetchall() == [("účet", None)]
        assert connection.execute("SELECT value_folded FROM properties").fetchall() == [("strasse",)]
    alembic(db, "downgrade", "0009")
    alembic(db, "upgrade", "head")


# ---------------------------------------------------------------- 3.13.2: writers of a model on MariaDB (BL-53)

import pytest  # noqa: E402

from app.config import settings  # noqa: E402

mariadb_only = pytest.mark.skipif(settings.db_url.startswith("sqlite"), reason="MariaDB's row locks")


def test_connections_to_a_database_server_are_tried_before_use():
    """MariaDB drops connections idle for 8 hours; the pool must not hand them out (3.13.2)."""
    from app.database import engine_options

    assert engine_options("mysql+pymysql://u:p@host/db") == {"pool_pre_ping": True, "pool_recycle": 3600}
    assert engine_options("sqlite:///x.db") == {"connect_args": {"check_same_thread": False}}


def test_a_request_knows_the_model_of_its_path():
    from app import context

    try:
        context.begin("r", None, method="PUT", path="/api/v2/models/12/elements/5")
        assert (context.current().model_id, context.current().reads_only) == (12, False)
        context.begin("r", None, method="DELETE", path="/api/v2/models/3")
        assert context.current().model_id == 3
        context.begin("r", None, method="POST", path="/api/v2/models/import")
        assert context.current().model_id is None
        context.begin("r", None, method="GET", path="/api/v2/models/12x/elements")
        assert context.current().model_id is None
    finally:
        context.begin(None, None, method="POST")


@mariadb_only
def test_writers_of_a_model_follow_one_another_on_mariadb(model):
    """
    The load test of BL-53: writers of one model came between each other (1020 "Record has changed since
    last read", 1213 deadlocks). A writing request locks its model's row first; the next one waits for it.
    """
    import threading
    import time

    from app import context
    from app.database import get_db
    from app.models.archimate_model import ArchimateModel

    path = f"/api/v2/models/{model['id']}/elements"
    order = []
    context.begin("w1", None, method="POST", path=path)
    first_db = get_db()
    first = next(first_db)
    first.get(ArchimateModel, model["id"])  # the model's row is locked here, before this read

    def second():
        context.begin("w2", None, method="POST", path=path)
        gen = get_db()
        db = next(gen)
        try:
            db.get(ArchimateModel, model["id"])
            order.append("second read")
        finally:
            gen.close()

    t = threading.Thread(target=second)
    t.start()
    time.sleep(0.5)
    order.append("first commits")
    first.commit()
    first_db.close()
    t.join(15)
    context.begin(None, None, method="POST")
    assert order == ["first commits", "second read"]


@mariadb_only
def test_a_reader_and_other_models_do_not_wait_for_a_writer_on_mariadb(client, model):
    import threading

    from app import context
    from app.database import get_db
    from app.models.archimate_model import ArchimateModel

    other = client.post("/api/v2/models", json={"xmiIdentifier": "test-model-2", "name": "Other"}).json()
    context.begin("w1", None, method="POST", path=f"/api/v2/models/{model['id']}/elements")
    writer_db = get_db()
    next(writer_db).get(ArchimateModel, model["id"])
    done = []

    def others():
        for method, model_id in (("GET", model["id"]), ("POST", other["id"])):
            context.begin("x", None, method=method, path=f"/api/v2/models/{model_id}/elements")
            gen = get_db()
            next(gen).get(ArchimateModel, model_id)
            gen.close()
            done.append(method)

    t = threading.Thread(target=others)
    t.start()
    t.join(10)
    writer_db.close()
    context.begin(None, None, method="POST")
    assert done == ["GET", "POST"], "a reader of the model and a writer of another one went on"
