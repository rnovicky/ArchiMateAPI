"""
3.13.0: a model as an SQLite database (GET /models/{id}/export?format=sqlite).

A new database with the API's own schema (the tables of app.models, stamped
with the current migration, so that it can also serve as DB_URL of an API),
holding the one model with its ids as they are: elements, relationships,
properties, folders, metadata, views with their nodes, connections and
bendpoints. Users, keys, the record of changes and links to files stay out.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.models import Base

# Not part of a model: who may use the API, what they did, where a linked model's file is.
_LEFT_OUT = {"users", "api_keys", "change_log", "model_links"}
_ROOT = Path(__file__).resolve().parents[2]


def _head() -> str | None:
    """The newest migration, for alembic_version; None without the migrations at hand."""
    try:
        from alembic.config import Config
        from alembic.script import ScriptDirectory

        return ScriptDirectory.from_config(Config(str(_ROOT / "alembic.ini"))).get_current_head()
    except Exception:  # pragma: no cover - an installation always has them
        return None


def _rows_of(table, model_id: int, tables: dict):
    """The select of a table's rows that belong to the model."""
    if table.name == "models":
        return select(table).where(table.c.id == model_id)
    if table.name == "properties":  # an element's value has no model_id: by its definition
        definitions = tables["property_definitions"]
        return select(table).where(table.c.property_definition_id.in_(
            select(definitions.c.id).where(definitions.c.model_id == model_id)))
    if table.name == "bendpoints":
        connections = tables["connections"]
        return select(table).where(table.c.connection_id.in_(
            select(connections.c.id).where(connections.c.model_id == model_id)))
    return select(table).where(table.c.model_id == model_id)


def export_to_sqlite(model_id: int, db: Session) -> bytes:
    tables = [t for t in Base.metadata.sorted_tables if t.name not in _LEFT_OUT]
    by_name = {t.name: t for t in tables}
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "model.sqlite"
        target = create_engine(f"sqlite:///{path.as_posix()}")
        try:
            Base.metadata.create_all(target, tables=tables)
            with target.begin() as out:
                head = _head()
                if head:
                    out.exec_driver_sql("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)")
                    out.exec_driver_sql("INSERT INTO alembic_version (version_num) VALUES (?)", (head,))
                for table in tables:
                    rows = [dict(r) for r in db.execute(_rows_of(table, model_id, by_name)).mappings()]
                    if rows:
                        out.execute(table.insert(), rows)
        finally:
            target.dispose()
        return path.read_bytes()
