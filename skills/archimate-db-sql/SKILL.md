---
name: archimate-db-sql
description: Write SQL SELECT queries that pull data straight out of the ArchiMate API's database (SQLite or MariaDB) for exports, reports and spreadsheets - elements, relationships, views, folders, properties, the record of changes. Covers "properties to table" (pivot) queries that turn property values into columns, and fixing such queries when they fail or give odd results (GROUP_CONCAT, CONCAT, JSON and other SQLite/MariaDB differences). Use this skill whenever the user describes data they want out of their ArchiMate models as a table, CSV, Excel sheet or report and the answer should be a query against the database - even if they don't say "SQL", e.g. "I need a list of all application components with owner and cost", "export every relationship with its source and target", "which elements are in no view", "who changed what last week", "give me a query for the archimatexmi database", "my query on archimatexmi returns weird text".
---

# SQL queries against the ArchiMate API's database

The ArchiMate API keeps its models in one relational database: SQLite (a file,
`archimate.db` by default) or MariaDB. This skill turns a description of the data
someone wants into a read-only `SELECT` that gets it, for the engine they use.

**Schema: Alembic revision 0015** (API 3.26.0). `tests/test_sql_skill.py` in the
API's project checks this line against the migrations, the column list in
`references/schema.md` against the database, and runs every query in
`references/recipes.md` on both engines. A new migration fails that test until
this skill is updated (see *Keeping this skill current* below).

## How to answer

1. **Pin down what is wanted**, from the request or by asking only what changes the
   query:
   - **Which engine.** `DB_URL` in the API's `.env` says it: `sqlite:///...` or
     `mysql+...://...`. If unknown and it matters, give both versions.
   - **Which model.** Queries filter by the model's name (`models.name`); names are
     not unique, so mention `models.id` as the safe alternative. Several models in
     one answer need `m.name` as a column.
   - **Which rows and columns**, and for properties: which property names, and
     which language if values carry one.
2. **Read the references you need** - they are short:
   - `references/schema.md`: every table and column, what it means, and the traps
     (read it unless the query is a trivial variation of a recipe).
   - `references/recipes.md`: tested queries for the common requests (elements with
     layer and folder path, relationships with their ends and views, properties long
     and as a table, the spreadsheet export with folders and numbers, the pivot
     generator, views, quality checks, the record of changes and renames). Start
     from the closest recipe rather than from scratch, and combine recipes as CTEs.
   - `references/dialects.md`: where SQLite and MariaDB differ (string
     concatenation, `GROUP_CONCAT`, JSON, dates, quoting, casts, case sensitivity,
     sorting on aggregates). Several differences give wrong data **without an
     error**, so check every query you write against it.
3. **Write the query**, then answer with:
   - the SQL in a fenced block per engine - one block saying *works on both* when
     it is portable (prefer portable SQL; split only where the dialects differ);
   - one or two lines on what each output column holds and any assumption made
     (model name, language, how multiple values are joined, how unfiled items show);
   - how to run it and save the result, if the user is likely to need it (see
     *Running a query* below).

Only ever write `SELECT` (with `WITH` / `WITH RECURSIVE`). The database is the API's
own; changes belong in the API, the Browser or the MCP server, which keep revisions,
the record of changes and the folded search columns consistent. If someone asks for
an `UPDATE` or `DELETE`, say so and point them to the API.

## The model in ten lines

- `models` 1 - n `elements`, `relationships`, `views`, `property_definitions`,
  `organizations` (folders), `model_metadata`; every content table has `model_id`.
- An element's **layer is not stored**: derive it from `elements.type` with the
  `CASE` of recipe R2 (it mirrors `app/services/layers.py`).
- A relationship's source and target are each **an element or a relationship**:
  `source_element_id` / `source_relationship_id` (one is set), same for target.
- **Properties**: `properties` holds values, `property_definitions` the names and
  data types (`string`, `boolean`, `currency`, `date`, `time`, `number`; values are
  always stored as text). A value has exactly one owner: `element_id`,
  `relationship_id`, `view_id` or `model_id`. **`properties.model_id` is set only
  for properties of the model itself** - filter an element's properties through
  `elements.model_id`, never `properties.model_id`.
- A value may have a language (`lang`, e.g. `en`, `cs`) or none (`NULL`); one owner
  can have the same property several times (one per language, or repeated).
- **Folders**: `organizations` is one tree per model. A folder row has all of
  `ref_element_id`, `ref_relationship_id`, `ref_view_id` NULL and a `label`; an item
  row ("leaf") has one of them set and `parent_id` = its folder. An item can be
  filed **more than once**, or nowhere. Paths need `WITH RECURSIVE` (recipe R3).
- **Views**: `views` (with `origin` = `source` from the model's file, or `created`
  in the Browser/API), `nodes` (boxes: `type` `Element` with `element_ref_id`,
  `Container`, `Label`; nested by `parent_node_id`), `connections` (lines:
  `relationship_ref_id`), `bendpoints`. An element can be shown several times in a
  view - use `DISTINCT` or `EXISTS`.
- `change_log` is the record of changes (who, when, what, `before`/`after` as JSON);
  it has no foreign keys, so entries of deleted models stay.

## Running a query

- **SQLite:** `sqlite3 -header -csv archimate.db < query.sql > out.csv`, or DB Browser
  for SQLite / DBeaver. The file is in the API's folder (path in `DB_URL`). Reading
  it while the API runs is fine (WAL mode); older bundled SQLite versions may lack
  `concat()` - the recipes use `||` for SQLite.
- **MariaDB:** `mariadb --batch --raw -u <user> -p <database> < query.sql > out.tsv`
  (tab-separated, header included), or HeidiSQL / DBeaver and *Export*. Use a
  read-only account where one exists.
- Excel: *Data > From Text/CSV*, choose UTF-8 (Czech and other non-ASCII text).
  Numbers come with a decimal point; with a decimal-comma locale (Czech) set the
  column's locale to English in the import dialog, or they arrive as text.

## Keeping this skill current

The skill describes one schema revision. When a migration is added to the API
(`alembic/versions/`), in the same change:

1. update `references/schema.md` (the tables and columns, and their meaning),
2. fix or extend the recipes the change touches, and the layer `CASE` in R2 if
   element types moved,
3. set the revision on the *Schema* line above,
4. run `python -m pytest tests/test_sql_skill.py` on SQLite and on MariaDB
   (`runtests.ps1 -MariaDbUrl ...`), then reinstall the skill
   (`skills\install.ps1`).

The API's README (*Development notes*, *Adding a migration*) lists the same step.
