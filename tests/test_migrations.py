"""
The Alembic migrations, run for real on throwaway SQLite files.

The rest of the suite builds its tables from the ORM (`create_all`); a
deployed database is built by the migrations. `test_migrated_schema_matches_orm`
is what keeps the two from drifting apart. The MariaDB side of the migrations
is verified by hand (see PLAN.md), because these tests always use SQLite.
"""

from __future__ import annotations

import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect

from app.models.base import Base

from .conftest import _API_ROOT


def alembic(db_path: Path, *args: str) -> None:
    env = dict(os.environ, DB_URL=f"sqlite:///{db_path.as_posix()}")
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=_API_ROOT, env=env, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr[-3000:]


def connect(db_path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(db_path)
    connection.execute("PRAGMA foreign_keys=ON")
    return connection


def _normalize_sql(text: str) -> str:
    return re.sub(r"[\s\"`()]", "", text).lower()


def describe(db_path: Path) -> dict:
    """The schema of a database, in a form that can be compared."""
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    inspector = inspect(engine)
    schema = {}
    for table in inspector.get_table_names():
        if table == "alembic_version":
            continue
        schema[table] = {
            "columns": {
                c["name"]: (c["nullable"], bool(c.get("primary_key")))
                for c in inspector.get_columns(table)
            },
            "foreign_keys": {
                (
                    tuple(fk["constrained_columns"]),
                    fk["referred_table"],
                    tuple(fk["referred_columns"]),
                    (fk.get("options") or {}).get("ondelete"),
                )
                for fk in inspector.get_foreign_keys(table)
            },
            # By columns, not by name: 0001 named one index differently from
            # the ORM (ix_properties_propdef_id), which changes nothing.
            "indexes": {
                (tuple(ix["column_names"]), bool(ix["unique"]))
                for ix in inspector.get_indexes(table)
            },
            "unique": {tuple(sorted(u["column_names"])) for u in inspector.get_unique_constraints(table)},
            "checks": {
                (c["name"], _normalize_sql(c["sqltext"])) for c in inspector.get_check_constraints(table)
            },
        }
    engine.dispose()
    return schema


@pytest.fixture()
def db(tmp_path) -> Path:
    return tmp_path / "migration.db"


def test_migrated_schema_matches_orm(db, tmp_path):
    alembic(db, "upgrade", "head")

    orm_db = tmp_path / "orm.db"
    engine = create_engine(f"sqlite:///{orm_db.as_posix()}")
    Base.metadata.create_all(engine)
    engine.dispose()

    migrated, from_orm = describe(db), describe(orm_db)
    assert set(migrated) == set(from_orm)
    for table in sorted(from_orm):
        for aspect in ("columns", "foreign_keys", "indexes", "unique", "checks"):
            assert migrated[table][aspect] == from_orm[table][aspect], f"{table}: {aspect}"


def test_full_chain_up_down_up(db):
    alembic(db, "upgrade", "head")
    alembic(db, "downgrade", "base")
    with connect(db) as connection:
        tables = {r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert tables <= {"alembic_version", "sqlite_sequence"}
    alembic(db, "upgrade", "head")


# ---------------------------------------------------------------- 0004

def _seed_0003(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        INSERT INTO models(id, xmi_identifier, name) VALUES (1, 'm', 'M');
        INSERT INTO elements(id, model_id, xmi_identifier, type, name) VALUES
            (1, 1, 'a', 'BusinessActor', 'A'), (2, 1, 'b', 'BusinessActor', 'B');
        INSERT INTO relationships(id, model_id, xmi_identifier, type, source_element_id, target_element_id)
            VALUES (1, 1, 'r', 'Serving', 1, 2);
        -- 1 folder; 2, 3 leaves; 4 orphan leaf; 5 unlabelled but with a child (6).
        INSERT INTO organizations(id, model_id, parent_id, label, sort_order, ref_element_id) VALUES
            (1, 1, NULL, 'Folder', 0, NULL),
            (2, 1, 1, NULL, 0, 1),
            (3, 1, 1, NULL, 1, 2),
            (4, 1, 1, NULL, 2, NULL),
            (5, 1, NULL, NULL, 1, NULL),
            (6, 1, 5, 'Child of an unlabelled folder', 0, NULL);
        INSERT INTO views(id, model_id, xmi_identifier, name) VALUES (1, 1, 'v', 'V');
        INSERT INTO nodes(id, model_id, view_id, xmi_identifier, type, x, y, w, h, element_ref_id) VALUES
            (1, 1, 1, 'n1', 'Element', 0, 0, 1, 1, 1), (2, 1, 1, 'n2', 'Element', 0, 0, 1, 1, 2);
        INSERT INTO connections(id, model_id, view_id, xmi_identifier, type,
                                source_node_id, target_node_id, relationship_ref_id)
            VALUES (1, 1, 1, 'c1', 'Relationship', 1, 2, 1);
        INSERT INTO bendpoints(connection_id, x, y, sort_order) VALUES (1, 5, 5, 0);
        """
    )
    connection.commit()


def test_0004_upgrade_keeps_data_and_removes_orphan_leaves(db):
    alembic(db, "upgrade", "0003")
    with connect(db) as connection:
        _seed_0003(connection)
    alembic(db, "upgrade", "0004")

    with connect(db) as connection:
        assert [r[0] for r in connection.execute("SELECT id FROM organizations ORDER BY id")] == [1, 2, 3, 5, 6]
        assert connection.execute("SELECT revision FROM models").fetchall() == [(0,)]
        assert connection.execute(
            "SELECT source_node_id, target_node_id, source_connection_id, target_connection_id FROM connections"
        ).fetchall() == [(1, 2, None, None)]
        assert connection.execute("SELECT COUNT(*) FROM bendpoints").fetchone() == (1,)


def test_0004_constraints(db):
    alembic(db, "upgrade", "0003")
    with connect(db) as connection:
        _seed_0003(connection)
    alembic(db, "upgrade", "0004")

    with connect(db) as connection:
        # A connection may end on a connection, and a leaf may reference a view.
        connection.execute(
            "INSERT INTO connections(id, model_id, view_id, xmi_identifier, type,"
            " source_node_id, target_connection_id, relationship_ref_id)"
            " VALUES (2, 1, 1, 'c2', 'Relationship', 1, 1, 1)"
        )
        connection.execute("INSERT INTO organizations(id, model_id, parent_id, sort_order, ref_view_id) VALUES (7, 1, 1, 5, 1)")
        connection.commit()

        rejected = [
            # an end that is both a node and a connection
            "INSERT INTO connections(model_id, view_id, xmi_identifier, type, source_node_id,"
            " source_connection_id, target_node_id, relationship_ref_id)"
            " VALUES (1, 1, 'x1', 'Relationship', 1, 1, 2, 1)",
            # a relationship connection without a target
            "INSERT INTO connections(model_id, view_id, xmi_identifier, type, source_node_id, relationship_ref_id)"
            " VALUES (1, 1, 'x2', 'Relationship', 1, 1)",
            # a leaf with two references
            "INSERT INTO organizations(model_id, sort_order, ref_view_id, ref_element_id) VALUES (1, 9, 1, 1)",
        ]
        for statement in rejected:
            with pytest.raises(sqlite3.IntegrityError):
                connection.execute(statement)

        # A Line needs no ends.
        connection.execute("INSERT INTO connections(model_id, view_id, xmi_identifier, type) VALUES (1, 1, 'l', 'Line')")

        # Leaves go with what they reference; attached connections go with their target.
        connection.execute("DELETE FROM views WHERE id = 1")
        connection.commit()
        assert connection.execute("SELECT COUNT(*) FROM organizations WHERE id = 7").fetchone() == (0,)
        assert connection.execute("SELECT COUNT(*) FROM connections").fetchone() == (0,)
        connection.execute("DELETE FROM elements WHERE id = 2")
        connection.commit()
        assert [r[0] for r in connection.execute("SELECT id FROM organizations ORDER BY id")] == [1, 2, 5, 6]


def test_0004_downgrade_drops_only_what_the_old_schema_cannot_hold(db):
    alembic(db, "upgrade", "0003")
    with connect(db) as connection:
        _seed_0003(connection)
    alembic(db, "upgrade", "0004")
    with connect(db) as connection:
        connection.executescript(
            """
            INSERT INTO connections(id, model_id, view_id, xmi_identifier, type,
                                    source_node_id, target_connection_id, relationship_ref_id)
                VALUES (2, 1, 1, 'c2', 'Relationship', 1, 1, 1);
            INSERT INTO connections(id, model_id, view_id, xmi_identifier, type,
                                    source_node_id, target_connection_id, relationship_ref_id)
                VALUES (3, 1, 1, 'c3', 'Relationship', 2, 2, 1);
            INSERT INTO bendpoints(connection_id, x, y, sort_order) VALUES (2, 7, 7, 0), (3, 8, 8, 0);
            INSERT INTO organizations(id, model_id, parent_id, sort_order, ref_view_id) VALUES (7, 1, 1, 5, 1);
            UPDATE organizations SET documentation = 'About this folder' WHERE id = 1;
            UPDATE models SET revision = 12;
            """
        )
        connection.commit()

    alembic(db, "downgrade", "0003")

    with connect(db) as connection:
        assert [r[0] for r in connection.execute("SELECT id FROM connections")] == [1]
        assert connection.execute("SELECT connection_id FROM bendpoints").fetchall() == [(1,)]
        assert [r[0] for r in connection.execute("SELECT id FROM organizations ORDER BY id")] == [1, 2, 3, 5, 6]
        columns = lambda table: {r[1] for r in connection.execute(f"PRAGMA table_info({table})")}  # noqa: E731
        assert "revision" not in columns("models")
        assert not {"ref_view_id", "documentation"} & columns("organizations")
        assert not {"source_connection_id", "target_connection_id"} & columns("connections")

    alembic(db, "upgrade", "head")


# ---------------------------------------------------------------- 0005

def test_0005_links_go_with_their_model_and_the_downgrade_drops_them(db):
    alembic(db, "upgrade", "0005")
    with connect(db) as connection:
        connection.executescript(
            """
            INSERT INTO models(id, xmi_identifier, name) VALUES (1, 'm1', 'One'), (2, 'm2', 'Two');
            INSERT INTO model_links(model_id, path, interval_minutes) VALUES (1, 'D:\\Models\\one.archimate', 30),
                                                                             (2, 'D:\\Models\\two.archimate', NULL);
            DELETE FROM models WHERE id = 1;
            """
        )
        connection.commit()
        assert connection.execute("SELECT model_id, interval_minutes FROM model_links").fetchall() == [(2, None)]
    alembic(db, "downgrade", "0004")
    with connect(db) as connection:
        tables = {r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert "model_links" not in tables
        assert connection.execute("SELECT name FROM models").fetchall() == [("Two",)]
    alembic(db, "upgrade", "head")


# ---------------------------------------------------------------- 0007

def test_0007_models_may_share_an_identifier_and_keep_their_content(db):
    alembic(db, "upgrade", "0006")
    with connect(db) as connection:
        connection.executescript(
            """
            INSERT INTO models(id, xmi_identifier, name, etag_salt) VALUES (1, 'm', 'One', 'aa');
            INSERT INTO elements(id, model_id, xmi_identifier, type, name) VALUES (1, 1, 'a', 'BusinessActor', 'A');
            INSERT INTO model_links(model_id, path) VALUES (1, 'one.archimate');
            """
        )
        connection.commit()
    alembic(db, "upgrade", "0007")
    with connect(db) as connection:
        # the table rebuild deleted nothing that hangs on the models
        assert connection.execute("SELECT name FROM elements").fetchall() == [("A",)]
        assert connection.execute("SELECT model_id FROM model_links").fetchall() == [(1,)]
        assert connection.execute("SELECT etag_salt FROM models").fetchall() == [("aa",)]
        connection.execute("INSERT INTO models(id, xmi_identifier, name) VALUES (2, 'm', 'Copy')")
        connection.commit()
    failed = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "0006"], cwd=_API_ROOT, capture_output=True, text=True,
        env=dict(os.environ, DB_URL=f"sqlite:///{db.as_posix()}"),
    )
    assert failed.returncode != 0 and "share these XMI identifiers" in failed.stderr
    with connect(db) as connection:
        connection.execute("DELETE FROM models WHERE id = 2")
        connection.commit()
    alembic(db, "downgrade", "0006")
    with connect(db) as connection:
        assert connection.execute("SELECT name FROM elements").fetchall() == [("A",)]
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO models(id, xmi_identifier, name) VALUES (2, 'm', 'Copy')")
    alembic(db, "upgrade", "head")


# ---------------------------------------------------------------- reference SQL (BL-8)

def test_reference_sqlite_script_is_what_the_migrations_produce():
    import importlib.util

    path = _API_ROOT / "docs" / "generate_reference_sql.py"
    spec = importlib.util.spec_from_file_location("generate_reference_sql", path)
    generator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(generator)

    committed = (_API_ROOT / "docs" / "create_sqlite.sql").read_text(encoding="utf-8").replace("\r\n", "\n")
    assert committed == generator.sqlite_script(), (
        "docs/create_sqlite.sql is out of date; run python docs/generate_reference_sql.py"
    )
    assert f"revision {generator.head_revision()}" in (
        _API_ROOT / "docs" / "create_mariadb.sql"
    ).read_text(encoding="utf-8"), "docs/create_mariadb.sql was generated from an older migration"
