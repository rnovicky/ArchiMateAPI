"""
Shared pytest fixtures.

Test isolation strategy
------------------------
Each test runs against a single throwaway SQLite file, created once per test
session (`_test_database`, `Base.metadata.create_all`). Every HTTP request
uses the real, unmodified `app.database.get_db` dependency — the exact same
engine/SessionLocal the running application uses — so each request gets its
own genuine Session with a real commit, precisely matching production.

Between tests, all tables are truncated (`_clean_tables`, deleting child
tables before parents) rather than relying on a shared-connection/SAVEPOINT
rollback trick. That trick was tried first and reverted: binding multiple
Session objects to one shared Connection (to get transactional rollback)
made SQLAlchemy's delete-orphan cascade (used by the Organization/Node
adjacency-list `children` relationships) misbehave across requests in a way
that does NOT reproduce against two independent, fully-committed sessions —
i.e. it was an artifact of the fixture's connection-sharing, not a real
application bug. Real, independent sessions avoid that class of problem
entirely and are more representative of production besides.

Environment variables are set *before* `app.config`/`app.database`/`app.main`
are imported anywhere, since `Settings()` and the SQLAlchemy `engine` are
both created once, at import time, as module-level singletons.

Running against MariaDB
------------------------
DB_URL defaults to a throwaway SQLite file, but honors a pre-set DB_URL
environment variable (via `setdefault`), so the exact same suite can run
against MariaDB — this is how BL-5 (`IMPROVEMENTS.md`) was verified:

    DB_URL=mysql+pymysql://user:pass@host:3306/some_scratch_db pytest

Point it at a scratch/throwaway database — `_test_database` calls
`Base.metadata.drop_all()` at session end, discarding every table.

Test models
-----------
`tests/fixtures/Synthetic_Model.xml` is the committed, invented model the
suite uses (see `tests/fixtures/build_synthetic_model.py`). Tests marked
`real_model` additionally need a real, non-public model: set REAL_MODEL_XML
to its path, otherwise they are skipped. See "Test models" in PLAN.md.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
from pathlib import Path

_API_ROOT = Path(__file__).resolve().parent.parent
_TEST_DB_PATH = _API_ROOT / "tests" / "_test.db"
_TEST_KEYS_PATH = _API_ROOT / "tests" / "_test_keys.json"

READER_KEY = "test-reader-key"

# What importing the synthetic model warns about with RELATIONSHIP_RULES=strict-writes, the default (3.8.0):
# its Influence onto an Association, a relationship ArchiMate does not allow.
SYNTHETIC_WARNINGS = [
    "Relationship 'r-infl-goal-assoc': Influence from Goal to Relationship is not allowed by ArchiMate (allowed: Association).",
]
EDITOR_KEY = "test-editor-key"
CORS_ORIGIN = "http://127.0.0.1:8090"

# Written before the app is imported: app.auth reads the file at import time.
_TEST_KEYS_PATH.write_text(
    json.dumps(
        [
            {"name": "test-reader", "role": "reader",
             "sha256": hashlib.sha256(READER_KEY.encode()).hexdigest()},
            {"name": "test-editor", "role": "editor",
             "sha256": hashlib.sha256(EDITOR_KEY.encode()).hexdigest()},
        ]
    ),
    encoding="utf-8",
)

os.environ.setdefault("API_KEY", "test-api-key")
os.environ.setdefault("XSD_DIR", str(_API_ROOT / "xsd"))
os.environ.setdefault("DB_URL", f"sqlite:///{_TEST_DB_PATH.as_posix()}")
# Set, not setdefault: the tests rely on exactly these values.
os.environ["API_KEYS_FILE"] = str(_TEST_KEYS_PATH)
os.environ["CORS_ORIGINS"] = CORS_ORIGIN
os.environ["MAX_PAGE_SIZE"] = "1000"
# Linked models (BL-42): no background updates; the tests run them.
os.environ["LINK_SCHEDULER"] = "false"
# The tests that need it set it themselves (test_v312); the .env of a working copy must not (3.21.0).
os.environ["REQUIRE_IF_MATCH"] = "false"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models.base import Base  # noqa: E402

API_KEY = os.environ["API_KEY"]
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture(scope="session", autouse=True)
def _test_database():
    """Create every table once for the test session; drop and delete the file afterwards."""
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    if _TEST_DB_PATH.exists():
        _TEST_DB_PATH.unlink()
    if _TEST_KEYS_PATH.exists():
        _TEST_KEYS_PATH.unlink()


@pytest.fixture()
def _clean_tables():
    """Delete all rows (children before parents) after each test."""
    yield
    with engine.begin() as connection:
        for table in reversed(Base.metadata.sorted_tables):
            connection.execute(table.delete())


def set_origin(view_ids, value: str) -> None:
    """BL-56 (3.15.0): make views source or created views, for setting a test up."""
    from sqlalchemy import update

    from app.models.view import View

    with engine.begin() as connection:
        connection.execute(update(View).where(View.id.in_(view_ids)).values(origin=value))


def as_source(*view_ids: int) -> None:
    """Views made through the API, as if a file had brought them (only source views are filed in folders)."""
    set_origin(view_ids, "source")


@contextlib.contextmanager
def writable(*view_ids: int):
    """
    For setting a test up: source views (BL-56, 3.15.0: no client changes them) changed through the API as
    if they were created views, then source views again, as a file would have brought them.
    """
    set_origin(view_ids, "created")
    try:
        yield
    finally:
        set_origin(view_ids, "source")


@pytest.fixture()
def client(_clean_tables):
    """An authenticated TestClient using the real app.database.get_db (no override)."""
    with TestClient(app, raise_server_exceptions=False) as test_client:
        test_client.headers.update({"X-API-Key": API_KEY})
        yield test_client


@pytest.fixture()
def unauthenticated_client(_clean_tables):
    """A TestClient with no X-API-Key header, for auth-failure tests."""
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def model(client):
    """A freshly created ArchimateModel, returned as its JSON representation."""
    resp = client.post(
        "/api/v2/models",
        json={"xmiIdentifier": "test-model-1", "name": "Test Model", "version": "1.0"},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


@pytest.fixture()
def synthetic_model(client):
    """The synthetic model, imported; returned as its JSON representation."""
    xml_bytes = (FIXTURES_DIR / "Synthetic_Model.xml").read_bytes()
    resp = client.post(
        "/api/v2/models/import",
        files={"file": ("Synthetic_Model.xml", xml_bytes, "application/xml")},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["model"]


class ImportedModel:
    """An imported model with lookups from XMI identifier to database id."""

    def __init__(self, client, model: dict):
        self.client = client
        self.model = model
        self.id = model["id"]
        self.base = f"/api/v2/models/{self.id}"
        self.elements = self._ids("elements")
        self.relationships = self._ids("relationships")
        self.views = self._ids("views")

    def all(self, path: str, **params) -> list[dict]:
        """Every item of a paged list under the model, read page by page."""
        items: list[dict] = []
        while True:
            page = self.client.get(
                f"{self.base}/{path}", params={**params, "limit": 1000, "offset": len(items)}
            ).json()
            items += page["items"]
            if len(items) >= page["total"] or not page["items"]:
                return items

    def _ids(self, path: str) -> dict[str, int]:
        return {item["xmiIdentifier"]: item["id"] for item in self.all(path)}

    def node_ids(self, view: str) -> dict[str, int]:
        """XMI identifier -> id for every node of a view, nested ones included."""
        found: dict[str, int] = {}

        def walk(nodes):
            for node in nodes:
                found[node["xmiIdentifier"]] = node["id"]
                walk(node["children"])

        walk(self.client.get(f"{self.base}/views/{self.views[view]}/nodes").json())
        return found

    def connection_ids(self, view: str) -> dict[str, int]:
        return {c["xmiIdentifier"]: c["id"] for c in self.all(f"views/{self.views[view]}/connections")}


@pytest.fixture()
def synthetic(client, synthetic_model) -> ImportedModel:
    """The synthetic model with its identifier lookups (see ImportedModel)."""
    return ImportedModel(client, synthetic_model)


@pytest.fixture()
def real_model(client, real_model_xml) -> ImportedModel:
    """The real, non-public model, imported. Skipped when REAL_MODEL_XML is not set."""
    resp = client.post(
        "/api/v2/models/import",
        files={"file": (real_model_xml.name, real_model_xml.read_bytes(), "application/xml")},
    )
    assert resp.status_code == 201, resp.text[:500]
    return ImportedModel(client, resp.json()["model"])


@pytest.fixture()
def real_model_xml() -> Path:
    """Path of the real, non-public model; the test is skipped when it is not configured."""
    value = os.environ.get("REAL_MODEL_XML")
    if not value:
        pytest.skip("REAL_MODEL_XML is not set")
    path = Path(value)
    if not path.is_file():
        pytest.fail(f"REAL_MODEL_XML points to a missing file: {path}")
    return path
