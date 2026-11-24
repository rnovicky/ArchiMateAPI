"""
The SQL skill (skills/archimate-db-sql/) against the real database.

The skill tells an assistant how to write SELECT queries straight against this
API's database. It is only useful while it matches the schema, so:

* its schema revision must be the Alembic head: a new migration fails here
  until the skill is updated (README, *Adding a migration*);
* references/schema.md must list exactly the tables and columns there are;
* the layer CASE of recipe R2 must group the element types as app/services/layers.py;
* every query of references/recipes.md runs on this test's database engine
  (SQLite, or MariaDB with runtests.ps1 -MariaDbUrl) and returns the rows its
  fence line says, on the test models.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import inspect

from app.database import engine
from app.services.layers import LAYER_LABELS, LAYER_OF
from tests.conftest import FIXTURES_DIR

_API_ROOT = Path(__file__).resolve().parent.parent
SKILL = _API_ROOT / "skills" / "archimate-db-sql"
RECIPES = (SKILL / "references" / "recipes.md").read_text(encoding="utf-8")
SCHEMA = (SKILL / "references" / "schema.md").read_text(encoding="utf-8")
ENGINE = "sqlite" if engine.dialect.name == "sqlite" else "mariadb"

# ```sql id=R6 engine=both rows=11 [generates=11]
_BLOCK = re.compile(r"^```sql ([^\n]*)\n(.*?)^```", re.M | re.S)


def _blocks() -> list[dict]:
    blocks = []
    for match in _BLOCK.finditer(RECIPES):
        attrs = dict(part.split("=", 1) for part in match.group(1).split())
        blocks.append({**attrs, "sql": match.group(2)})
    return blocks


BLOCKS = _blocks()


def _head() -> str:
    return ScriptDirectory.from_config(Config(str(_API_ROOT / "alembic.ini"))).get_current_head()


def test_schema_revision_is_the_head():
    head = _head()
    skill_md = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    stated = re.search(r"\*\*Schema: Alembic revision (\w+)\*\*", skill_md)
    assert stated, "SKILL.md has no '**Schema: Alembic revision NNNN**' line"
    assert re.search(rf"^# Schema reference \(Alembic revision {head}\)", SCHEMA, re.M), \
        f"references/schema.md is not written for revision {head}"
    assert stated.group(1) == head, (
        f"The SQL skill describes schema revision {stated.group(1)}, the migrations are at {head}: "
        "update skills/archimate-db-sql (schema.md, the recipes, the revision line), see its SKILL.md")


def _documented_columns() -> dict[str, set[str]]:
    tables: dict[str, set[str]] = {}
    current = None
    for line in SCHEMA.splitlines():
        heading = re.match(r"^### `(\w+)`", line)
        if heading:
            current = tables.setdefault(heading.group(1), set())
            continue
        if line.startswith("## "):
            current = None
        row = re.match(r"^\| `(\w+)` \|", line)
        if row and current is not None:
            current.add(row.group(1))
    return tables


def test_schema_reference_lists_every_table_and_column():
    actual = {t: {c["name"] for c in inspect(engine).get_columns(t)} for t in inspect(engine).get_table_names()}
    actual.pop("alembic_version", None)
    documented = _documented_columns()
    assert sorted(documented) == sorted(actual), "tables in references/schema.md differ from the database"
    for table, columns in actual.items():
        assert documented[table] == columns, (
            f"{table}: missing in schema.md {sorted(columns - documented[table])}, "
            f"not in the database {sorted(documented[table] - columns)}")


def test_layer_case_matches_the_api():
    sql = next(b["sql"] for b in BLOCKS if b["id"] == "R2")
    mapping = {}
    for types, label in re.findall(r"WHEN e\.type IN \(([^)]*)\) THEN '([^']+)'", sql):
        for t in re.findall(r"'(\w+)'", types):
            assert t not in mapping, f"{t} is in two layers in R2"
            mapping[t] = label
    assert mapping == {t: LAYER_LABELS[layer] for t, layer in LAYER_OF.items()}


def test_every_recipe_has_both_engines():
    engines: dict[str, set[str]] = {}
    for block in BLOCKS:
        engines.setdefault(block["id"], set()).add(block["engine"])
    for rid, have in engines.items():
        assert have in ({"both"}, {"sqlite", "mariadb"}), f"{rid}: engines {sorted(have)}"
    assert len(engines) >= 19


@pytest.fixture()
def test_models(client):
    """The three test models, and one rename, so that the record of changes has an update (R15)."""
    for name in ("Synthetic_Model.xml", "Basic_Model.xml", "Relationship_To_Relationship.xml"):
        resp = client.post("/api/v2/models/import",
                           files={"file": (name, (FIXTURES_DIR / name).read_bytes(), "application/xml")})
        assert resp.status_code == 201, resp.text
        if name == "Synthetic_Model.xml":
            base = f"/api/v2/models/{resp.json()['model']['id']}/elements"
            unused = client.get(base, params={"name": "Unused Component"}).json()["items"][0]
            resp = client.put(f"{base}/{unused['id']}", json={**unused, "name": "Spare Component"})
            assert resp.status_code == 200, resp.text


def _run(sql: str) -> list[tuple]:
    with engine.connect() as connection:
        return [tuple(row) for row in connection.exec_driver_sql(sql).fetchall()]


@pytest.mark.parametrize(
    "block", [b for b in BLOCKS if b["engine"] in ("both", ENGINE)], ids=lambda b: f"{b['id']}-{b['engine']}")
def test_recipe_runs(test_models, block):
    rows = _run(block["sql"])
    assert len(rows) == int(block["rows"]), f"{block['id']}: {len(rows)} rows: {rows[:5]}"
    if "generates" in block:
        generated = rows[0][0]
        assert len(_run(generated)) == int(block["generates"]), generated
    if block["id"] == "R15":
        # the JSON of the rename, unquoted: MariaDB's JSON_EXTRACT would give '"Unused Component"'
        assert ("Unused Component", "Spare Component") in [(r[7], r[8]) for r in rows], rows
    if block["id"] == "R19":
        assert [(r[4], r[5], r[6]) for r in rows] == [("element", "Unused Component", "Spare Component")], rows
