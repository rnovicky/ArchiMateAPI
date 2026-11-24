"""
ETags tell apart models that had the same id (BL-43).

SQLite gives a new model the id of the deleted model with the highest id,
and every new model starts at revision 0. The ETag therefore also covers
the model's etag_salt, which is random and set when the model is inserted.
"""

from __future__ import annotations

from types import SimpleNamespace

from app.config import settings
from app.routers._utils import etag_for

from .conftest import FIXTURES_DIR
from .test_migrations import alembic, connect


def _import(client) -> dict:
    xml = (FIXTURES_DIR / "Synthetic_Model.xml").read_bytes()
    resp = client.post(
        "/api/v2/models/import", files={"file": ("Synthetic_Model.xml", xml, "application/xml")}
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["model"]


def test_a_model_under_a_reused_id_has_other_etags(client):
    first = _import(client)
    urls = [f"/api/v2/models/{first['id']}/{path}" for path in ("stats", "properties/index")]
    old = [client.get(url) for url in urls]
    assert all(r.status_code == 200 for r in old)
    assert client.delete(f"/api/v2/models/{first['id']}").status_code == 204

    # The same file again: same xmiIdentifier, revision 0 and, on SQLite, the same id.
    second = _import(client)
    if settings.db_url.startswith("sqlite"):
        assert (second["id"], second["revision"]) == (first["id"], first["revision"]) == (first["id"], 0)
    for url, before in zip(urls, old):
        url = url.replace(f"/{first['id']}/", f"/{second['id']}/")
        after = client.get(url, headers={"If-None-Match": before.headers["etag"]})
        assert after.status_code == 200, url
        assert after.headers["etag"] != before.headers["etag"]


def test_the_salt_is_set_on_insert_and_differs_between_models(client):
    a = client.post("/api/v2/models", json={"xmiIdentifier": "a", "name": "A"}).json()
    b = client.post("/api/v2/models", json={"xmiIdentifier": "b", "name": "B"}).json()
    from app.database import SessionLocal
    from app.models.archimate_model import ArchimateModel

    with SessionLocal() as db:
        salts = [db.get(ArchimateModel, m["id"]).etag_salt for m in (a, b)]
    assert all(salts) and salts[0] != salts[1]


def test_etag_for_depends_on_the_salt():
    model = SimpleNamespace(id=3, revision=0, etag_salt="aaaa")
    other = SimpleNamespace(id=3, revision=0, etag_salt="bbbb")
    assert etag_for(model, endpoint="stats").startswith('"m3-r0-')
    assert etag_for(model, endpoint="stats") != etag_for(other, endpoint="stats")


def test_migration_0006_gives_existing_models_a_salt(tmp_path):
    db = tmp_path / "migration.db"
    alembic(db, "upgrade", "0005")
    with connect(db) as connection:
        connection.executescript(
            """
            INSERT INTO models(id, xmi_identifier, name) VALUES (1, 'm1', 'M1'), (2, 'm2', 'M2');
            INSERT INTO elements(id, model_id, xmi_identifier, type, name) VALUES
                (1, 1, 'a', 'BusinessActor', 'A');
            """
        )
    alembic(db, "upgrade", "0006")
    with connect(db) as connection:
        salts = [s for (s,) in connection.execute("SELECT etag_salt FROM models ORDER BY id")]
        assert connection.execute("SELECT count(*) FROM elements").fetchone()[0] == 1
    assert all(len(s) == 16 for s in salts) and salts[0] != salts[1]

    alembic(db, "downgrade", "0005")
    with connect(db) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(models)")}
        assert "etag_salt" not in columns
        assert connection.execute("SELECT count(*) FROM elements").fetchone()[0] == 1
