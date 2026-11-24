# Backlog: Known Limitations, Improvements, and Follow-Up Fixes

This is a working backlog, not a changelog. The status of each item is in
the table *At a glance* (struck through and **done**, with the release, or
open) and at its section's heading. The order of work and the status of every item, together with
the items of the v2 specification ([API_IMPROVEMENTS.md](API_IMPROVEMENTS.md)),
are tracked in [PLAN.md](PLAN.md). Items marked
**[by design]** in the appendix are deliberate, documented simplifications
(see `xmi_basic_db_description.md` §4), not bugs — kept here only for
visibility, not scheduled as work.

## Conventions

- **ID** — stable reference for picking up work later (e.g. "let's do BL-1 next").
- **Priority**
  - **P0** — do next; either blocking or highest leverage for everything after it.
  - **P1** — important, schedule soon; real correctness/reliability gaps.
  - **P2** — valuable, not urgent; edge cases, drift risk, untested paths.
  - **P3** — nice-to-have; low urgency, mostly ergonomics/scale headroom.
- **Effort** is a rough gut-feel (S / M / L), not a estimate to hold anyone to.

## At a glance

> **Epic: several users, writing at the same time, over HTTP** —
> [EPIC_MULTIUSER.md](EPIC_MULTIUSER.md) (2026-10-24; stages 1 to 3 done
> in 3.11.0, 3.12.0 and 3.17.0). It takes in BL-10, BL-11, BL-12, BL-13,
> BL-38 and the open points of BL-51, together with work in the MCP server
> and the Browser, in five stages. Designs of single features:
> [CREATED_VIEWS.md](CREATED_VIEWS.md) (BL-56, 3.15.0) and
> [BROWSER_EDITING.md](BROWSER_EDITING.md) (BL-57, BL-58, 3.16.0).

| ID | Priority | Effort | Title |
| --- | --- | --- | --- |
| [BL-1](#bl-1-automated-test-suite--done) | ~~P0~~ | L | Automated test suite — **done** |
| [BL-2](#bl-2-enforce-xsd-permitted-value-ranges--done) | ~~P1~~ | M | Enforce XSD-permitted value ranges — **done** in 3.5.0, on writes |
| [BL-3](#bl-3-restrict-conceptrefxpathpart-to-label-nodes--done) | ~~P1~~ | S | Restrict `conceptRef`/`xpathPart` to Label nodes — **done** |
| [BL-4](#bl-4-surface-import-warnings-in-the-api-response--done) | ~~P1~~ | S | Surface import warnings in the API response — **done** |
| [BL-5](#bl-5-verify-mariadb-end-to-end--done) | ~~P1~~ | M | Verify MariaDB end-to-end — **done** |
| [BL-6](#bl-6-real-db-connectivity-health-check--done) | ~~P1~~ | S | Real DB-connectivity health check — **done** |
| [BL-7](#bl-7-configurable-xsd-extension-vocabulary-registry) | P2 | M | Configurable XSD extension-vocabulary registry |
| [BL-8](#bl-8-resolve-sql-ddl-vs-alembic-drift--done) | ~~P2~~ | S | Resolve SQL DDL vs. Alembic drift — **done** |
| [BL-9](#bl-9-test-multi-organizations-block-behavior--done) | ~~P2~~ | S | Test multi-`<organizations>`-block behavior — **done** |
| [BL-10](#bl-10-load-test-large-filesmodels-add-upload-limits) | P2 | M | Load-test large files/models; add upload limits — **partly done** (the load test of concurrent readers and writers, 3.12.0) |
| [BL-11](#bl-11-auth-hardening-beyond-a-single-static-key) | P2 | M | Auth hardening beyond a single static key — **partly done** (roles, several keys; users and keys in the database with expiry and revocation, 3.11.0) |
| [BL-12](#bl-12-structured-logging--observability--ci-pipeline) | P2 | M | Structured logging / observability / CI pipeline — **partly done** (two-database test script; request ids and a log line per request with the user, 3.11.0) |
| [BL-13](#bl-13-bulk-endpoints) | ~~P3~~ | M | Bulk endpoints — **done** in 3.9.0: changes in one transaction |
| [BL-14](#bl-14-full-text-search-upgrade) | P3 | M | Full-text search upgrade (FTS5/FULLTEXT) |
| [BL-15](#bl-15-openapi-examples--done) | ~~P3~~ | S | OpenAPI request/response examples — **done** for the v2 endpoints |
| [BL-16](#bl-16-api-versioning-strategy--done) | ~~P3~~ | S | API versioning strategy — **done** |
| [BL-17](#bl-17-post-models-and-similar-return-500-on-duplicate-xmiidentifier--done) | ~~P1~~ | S | `POST /models` (and similar) return 500 on duplicate `xmiIdentifier` — **done** |
| [BL-18](#bl-18-relationship-sourcetarget-could-not-reference-another-relationship--done) | ~~P0~~ | M | Relationship source/target could not reference another relationship — **done** |
| [BL-19](#bl-19-folder-documentation-was-not-imported--done) | ~~P1~~ | S | Folder `<documentation>` was not imported — **done** |
| [BL-20](#bl-20-a-folder-can-be-moved-below-one-of-its-own-descendants--done) | ~~P2~~ | S | A folder can be moved below one of its own descendants — **done** in 3.5.0 |
| [BL-21](#bl-21-property-handlers-do-not-check-that-the-owner-belongs-to-the-model-in-the-url--done) | ~~P2~~ | S | Property handlers do not check that the owner belongs to the model in the URL — **done**: they did; tests in 3.5.0 |
| [BL-22 – BL-30](#bl-22-to-bl-30-what-the-archimate-browser-needed-beyond-200--done) | ~~P1~~ | M | What the ArchiMate Browser needed beyond 2.0.0 — **done** in 2.1.0 |
| [BL-31, BL-32](#bl-31-and-bl-32-one-request-per-diagram--done) | ~~P1~~ | S | One request per diagram: nesting and relationships from every graph helper, complete concepts of a view — **done** in 2.2.0 |
| [BL-33](#bl-33-replacing-a-model-with-a-new-version--done) | ~~P1~~ | S | Replacing a model with a new version of its file in one step — **done** in 2.3.0 |
| [BL-34](#bl-34-a-dry-run-of-an-import--done) | ~~P1~~ | S | A dry run of an import: what it would change, nothing stored — **done** in 2.4.0 |
| [BL-35](#bl-35-look-up-concepts-by-xmi-identifier--done) | ~~P2~~ | S | Look up elements, relationships and views by XMI identifier — **done** in 2.5.0 |
| [BL-40](#bl-40-folders-by-their-path-of-labels--done) | ~~P2~~ | S | Folders by their path of labels, for folders without an identifier — **done** in 2.6.0 |
| [BL-42](#bl-42-archi-files-and-linked-models--done) | ~~P1~~ | M | Archi's own files (import, export) and models linked to a file, updated by hand or on a schedule — **done** in 2.8.0 |
| [BL-41](#bl-41-lines-without-ends-in-the-export--done) | ~~P2~~ | S | Lines without ends: valid by the XSD, refused by Archi — warn, and leave them out on request — **done** in 2.7.0 |
| [BL-43](#bl-43-etags-of-a-model-under-a-reused-id--done) | ~~P1~~ | S | A model created under the id of a deleted one answered with its `ETag`s — **done** in 2.9.0 |
| [BL-44](#bl-44-nesting-only-inside-elements-of-given-types--done) | ~~P2~~ | S | Nesting only inside elements of given types, e.g. only inside a Grouping — **done** in 2.9.0 |
| [BL-45](#bl-45-models-that-share-an-xmi-identifier--done) | ~~P1~~ | S | Models that share an XMI identifier, e.g. copied by copying the file — **done** in 2.10.0 |
| [BL-46](#bl-46-remove-apiv1--done) | ~~P2~~ | S | Remove `/api/v1`: only v2 is served — **done** in 3.0.0 |
| [BL-47](#bl-47-linked-exchange-files--done) | ~~P2~~ | S | Link a model to an `.xml` exchange file, without Archi — **done** in 3.1.0 |
| [BL-48](#bl-48-semicolon-csv-of-the-impact-analysis--done) | ~~P3~~ | S | The impact analysis as a semicolon CSV (`csvDelimiter`) — **done** in 3.2.0 |
| [BL-49](#bl-49-the-folder-tree-without-its-items--done) | ~~P3~~ | S | The folder tree without its items (`foldersOnly`) — **done** in 3.3.0 |
| [BL-50](#bl-50-the-metamodel-the-api-uses--done) | ~~P3~~ | S | The metamodel the API uses: `GET /api/v2/metamodel` — **done** in 3.4.0 |
| [BL-51](#bl-51-the-relationships-archimate-allows--done) | ~~P2~~ | S | The relationships ArchiMate allows between two concepts, the quality check, and the setting `RELATIONSHIP_RULES` — **done** in 3.7.0 and 3.8.0 |
| [BL-52](#bl-52-folders-in-the-changes-in-one-transaction) | ~~P3~~ | S | Folders in the changes in one transaction: create, update, delete, and `@ref` to a new folder — **done** in 3.10.0 |
| ~~[BL-53](#bl-53-migration-0008-on-mariadb)~~ | done | S | Migrations 0008 to 0010 on MariaDB: **done 2026-10-27, 3.13.2**: migrations up and down (one downgrade fixed), the suite, `docs/create_mariadb.sql`, the load test (writers of one model failed together; fixed) |
| BL-57 | ~~P2~~ | S | **Done in 3.16.0.** What a replace would undo: a replace of a model edited since its import refused unless `overwriteChanges=true`, listing the changes (also in the dry run). For BR-11; design [BROWSER_EDITING.md](BROWSER_EDITING.md) |
| BL-58 | ~~P2~~ | S | **Done in 3.16.0.** The master of a model answered: `master: file \| api` and `editedSinceImport` on the model. For BR-11; [BROWSER_EDITING.md](BROWSER_EDITING.md) |
| [BL-56](#bl-56-created-views) | ~~P2~~ | M | **Done in 3.15.0.** Created views: views made through the API told apart from the source's (`origin`), writable on linked models, kept and re-attached by an update from the source, exported only on request; the Browser's *Save as view* and MCP-28 build on it. Design: [CREATED_VIEWS.md](CREATED_VIEWS.md) |
| [BL-55](#bl-55-mariadb-slower-than-sqlite-under-load) | ~~P3~~ | S | **Done in 3.18.0:** the C driver `mysqlclient` (`mysql+mysqldb://`): 82 instead of 57 requests/s, as fast as SQLite. Was: MariaDB slower than SQLite under load (56 against 82 requests/s): the pure-Python driver in one process; try `mysqlclient` or worker processes |
| [BL-54](#bl-54-search-under-load) | ~~P3~~ | S | Search under load: about 2 s (median) on a model of the real one's size while others write — **done** in 3.13.1 (207 ms) |
| [BL-36](#bl-36-say-more-about-what-a-replace-changes) | ~~P3~~ | S | Say more about what a replace changes: names, types, changed concepts — **done** in 3.10.0 |
| [BL-37](#bl-37-the-409-of-the-import-names-the-existing-model--done) | ~~P3~~ | S | The `409` of the import names the existing model — **done** in 2.10.0, with BL-45 |
| [BL-38](#bl-38-replace-a-model-and-keep-the-ids-of-what-did-not-change) | P3 | L | Replace a model and keep the ids of what did not change |
| [BL-39](#bl-39-createinstallpackageps1-fails-when-run-with-powershell--file--done) | ~~P3~~ | S | `createinstallpackage.ps1` fails when run with `powershell -File` — **done** |

---

## Done

### BL-1: Automated test suite — done

`ArchiMateAPI/tests/` now has a `pytest` suite (104 tests) covering CRUD + validation
+ cascade-delete behavior for every resource (models, elements,
relationships, property definitions, all four `properties` owner scopes,
organizations, metadata, views/nodes/connections/bendpoints), auth,
full-text search, and — using the same 5 sample files referenced throughout
this doc, vendored into `tests/fixtures/` — full import → export → re-import
round-trip checks asserting exact entity-count and tree-shape equality.
Run with `pytest` after `pip install -r requirements-dev.txt` (see
`ArchiMateAPI/README.md` § Testing for details and the isolation-strategy rationale).

This already paid for itself: writing plain CRUD tests surfaced a real,
previously-unnoticed inconsistency, fixed immediately after as BL-17 below.
Separately, an early draft of the round-trip tests hit a *fixture* bug
(sessions sharing one connection for rollback confused SQLAlchemy's
delete-orphan cascade on the organizations/nodes tree) — see
`ArchiMateAPI/README.md` § Testing for how that was resolved; it did not turn out to
be an application bug.

### BL-17: `POST /models` (and similar) return 500 on duplicate `xmiIdentifier` — done

Found while writing `tests/test_models.py`. `create_model` in
`app/routers/models.py` did not catch `IntegrityError` on the unique
`xmi_identifier` constraint, so a duplicate value bubbled up to the generic
`Exception` handler and returned a bare `500 INTERNAL_SERVER_ERROR` instead
of a client-actionable `409 CONFLICT` — inconsistent with `POST
/models/import` (`xmi_import.py`), which explicitly catches this exact case
and returns 409. The same gap existed on every other `POST`/`PUT` endpoint
that writes a column with a unique constraint: `elements`, `relationships`,
`property-definitions`, `views`, `nodes`, `connections` (all have a
`UniqueConstraint("model_id", "xmi_identifier")`).

**Fix applied:** added `commit_or_409()` in `app/routers/_utils.py` — wraps
`db.commit()` and translates any `IntegrityError` into `409 CONFLICT` with a
useful message — and swapped it in for the bare `db.commit()` call in every
affected create/update handler. Regression tests added per-resource
(`test_duplicate_xmi_identifier_via_create_returns_409` and an `..._update_`
variant where applicable).

**Known residual imprecision:** `commit_or_409` catches *any* `IntegrityError`,
not just unique-constraint violations — so a foreign-key violation now also
returns 409 rather than a 500, which is strictly better but not perfectly
precise (400/404 would describe "missing reference" more accurately than
409 "conflict"). Distinguishing FK-violations from unique-violations (e.g.
by inspecting `exc.orig`) would be a reasonable future refinement if it
turns out to matter to API consumers; not done here since 409 was already
a strict improvement over the prior 500. (`POST .../relationships` no longer
hits this gap at all, as of BL-18 below — it now validates `sourceElementId`/
`sourceRelationshipId`/`targetElementId`/`targetRelationshipId` with
`get_or_404` before touching the database.)

### BL-18: Relationship source/target could not reference another relationship — done

Reported by a user: importing a valid XMI file where a `<relationship>`'s
`source`/`target` pointed at **another relationship** (not an element) failed.
The XSD declares `source`/`target` as plain `xs:IDREF` on `RelationshipType`
— unconstrained to a concept kind — so this is a legal combination (used,
for example, to attach a derived `Association`/`Influence` to an existing
relationship rather than to one of its endpoint elements). The DB schema and
every code path built around it assumed an element-only endpoint:
`relationships.source_id`/`target_id` were `NOT NULL` foreign keys to
`elements` alone, so `xmi_import.py` raised a `400` the moment it couldn't
resolve a `source`/`target` XMI identifier among the model's elements.

**Fix applied:**
- **Schema** (migration `0003`): `source_id`/`target_id` replaced with two
  nullable FK pairs per endpoint — `source_element_id`/`source_relationship_id`
  and `target_element_id`/`target_relationship_id` — plus a `CHECK` requiring
  exactly one of each pair to be set. Mirrors the pattern already used for
  `nodes.concept_ref_element_id`/`concept_ref_relationship_id`. Existing rows
  backfilled into the `*_element_id` columns. Verified upgrade/downgrade/
  upgrade on both SQLite and a real MariaDB 11.7 instance.
- **Import** (`xmi_import.py`): relationships are now resolved in passes
  instead of one top-to-bottom loop, since a relationship referencing another
  relationship may appear before or after it in the document — each pass
  inserts whatever is currently resolvable (against elements or
  already-inserted relationships) until a full pass makes no further
  progress. What's left afterwards is a genuinely missing reference or a
  source/target cycle, reported with the same `400` as before.
- **Export** (`xmi_export.py`): re-emits `source`/`target` by looking up
  whichever of the two FK columns is set against the model's combined
  element+relationship XMI-identifier map (already built for organizations/
  nodes/connections), instead of assuming `rel.source`/`rel.target` are
  always elements.
- **API**: `RelationshipCreate`/`Read`/`Update` and `GET .../relationships`'s
  filters now expose `sourceElementId`/`sourceRelationshipId`/
  `targetElementId`/`targetRelationshipId` instead of a single `sourceId`/
  `targetId` pair (a breaking rename — there were no external consumers of
  this pre-1.0 API yet). The router validates each supplied reference with
  `get_or_404` and requires exactly one of each pair via an explicit `400`,
  rather than relying on the DB `CHECK` constraint plus `commit_or_409`'s
  generic 409. Updating a relationship with e.g. `sourceRelationshipId` alone
  implicitly clears `sourceElementId` (and vice versa), so switching an
  endpoint's reference kind doesn't require a separate clearing request.
- `GET .../elements/{id}/neighbours`: the element on "the other end" of a
  relationship may now itself be a relationship; `NeighbourEntry` gained an
  `otherRelationship` field alongside `element` (exactly one is set).
- **Found along the way, fixed in the same migration**: `0002`'s own
  `downgrade()` had the identical latent bug — dropping `properties.view_id`
  via SQLite batch mode without first dropping `ix_properties_view_id` failed
  with "no such column: view_id" (the column-drop auto-removes the index on
  MariaDB, per BL-5's verification, but not under SQLite's batch-mode table
  recreate). Never caught because nothing had exercised a full
  `downgrade base` chain on SQLite before. Fixed with an explicit
  `batch_op.drop_index()`, same shape as the fix in `0003`.
- Regression tests added in `tests/test_relationships.py` (relationship as
  source, exactly-one-of-pair validation, cascade delete of a dependent
  relationship, switching reference kind on update) and
  `tests/test_import_export.py` (import + full round-trip using a new
  `tests/fixtures/Relationship_To_Relationship.xml`, with the referencing
  relationship deliberately declared *before* the one it references, to
  exercise order-independent resolution).

### BL-5: Verify MariaDB end-to-end — done

Verified against a real MariaDB 11.7.2 instance: both migrations
(`alembic upgrade head`) and a full downgrade/upgrade round trip
(`alembic downgrade -1` then `upgrade head` again) run cleanly, and the
entire `pytest` suite (122 tests) passes unmodified against it (see
`ArchiMateAPI/README.md` § Running against MariaDB for how — `tests/conftest.py`
now honors a pre-set `DB_URL`).

Getting there surfaced **two real, MariaDB-specific migration bugs** in
`alembic/versions/0002_metadata_and_views.py`, both now fixed:

1. **The `properties` table silently ended up with no CHECK constraint at
   all on MariaDB.** The migration passed the new 4-way owner constraint via
   `batch_alter_table(..., table_args=(...))`, but `table_args` is only
   applied when Alembic actually *recreates* the table — which SQLite's
   batch mode always does, but MariaDB (supporting native `ALTER TABLE`)
   does not. So on MariaDB the old 3-way constraint was dropped and the new
   one was never created — confirmed empirically: a raw `INSERT` with zero
   owner columns set succeeded where it should have been rejected. Fixed by
   replacing `table_args=` with an explicit `batch_op.create_check_constraint(...)`
   call, which Alembic applies on every dialect, not just recreate-requiring ones.
2. **The downgrade path failed outright on MariaDB** (`Cannot drop index
   'ix_properties_view_id': needed in a foreign key constraint`, error 1553).
   `downgrade()` dropped the index as a standalone step *before* dropping the
   `fk_properties_view` foreign key that depended on it — fine for SQLite's
   full-table-recreate batch mode, fatal for MariaDB's direct `ALTER TABLE`.
   Fixed by dropping the FK constraint (and then the column, which removes
   the index with it) before anything references the index, removing the
   need for a separate `drop_index` call.

Both were real defects that would have surfaced the first time anyone tried
this migration against MariaDB in anger — not found by manual review, only
by actually running it.

**Confirmed (not fixed here):** the predicted column-type divergence between
`create_mariadb.sql` (hand-written, uses `TINYINT UNSIGNED` for RGB color
columns) and the Alembic-driven schema (plain `INTEGER`, since the ORM
models don't specify a MariaDB-specific type) is real —
`information_schema.columns` confirms `int(11)` for every color column on
the live MariaDB instance. Retiring or regenerating the standalone SQL
scripts to eliminate this drift is BL-8's scope, not repeated here.

### BL-6: Real DB-connectivity health check — done

`GET /health` now runs `SELECT 1` against the configured database. It
returns `200` with `"status": "ok"` when that works and `503` with
`"status": "unavailable"` when it does not, and in both cases the service
version and the API versions served (`"apiVersions": ["v1", "v2"]`). Built
with section 0.4 of the v2 specification.

### BL-16: API versioning strategy — done

Defined by section 0.1 of the v2 specification and built in phase 1 of
[PLAN.md](PLAN.md): the service answers under `/api/v1` and `/api/v2`. Both
prefixes share their handlers; a handler that exists in v2 only, or replaces
a v1 handler there, lives in `app/routers/v2/`. `xmi_oas.json` describes a
version-neutral endpoint once and `app/openapi.py` repeats it per version.
The deprecation headers on v1 follow with release 2.0.0.

### BL-3: Restrict `conceptRef`/`xpathPart` to Label nodes — done

The XSD declares `conceptRef` and `xpathPart` on `Label` nodes only. Creating
or updating a node now returns `400` when `conceptRefElementId`,
`conceptRefRelationshipId` or `xpathPart` is set on a node of another type.
An update is judged by what the node will be afterwards, so a `Label` that
carries a reference cannot be turned into a `Container` unless the same
request clears the reference.

### BL-4: Surface import warnings in the API response — done

`POST /api/v2/models/import` returns `{ "model": …, "warnings": […] }`, with
one message for every item the import skipped and every reference it
dropped. `POST /api/v1/models/import` returns the model alone, as before, so
that v1 clients keep working; there the messages go to the server log only.

Writing the tests showed when warnings occur at all. With XSD validation on,
the schema's key references reject a reference to the wrong kind of thing
before the import starts (`422`). A warning is left for what the XSD cannot
express: connections that end on each other in a circle, a connection
attached to the wrong connection, a folder item that references a node. With
validation off (`XSD_DIR` empty), every unresolvable reference becomes a
warning. Two cases that used to be dropped without even a log line now
produce one: a `conceptRef` and a `viewRef` that resolve to nothing.

### BL-8: Resolve SQL DDL vs. Alembic drift — done

`docs/create_sqlite.sql` and `docs/create_mariadb.sql` are no longer written
by hand. `docs/generate_reference_sql.py` runs the migrations on an empty
database and writes down the schema the database reports. A test fails when
the SQLite script no longer matches the migrations, or when the MariaDB
script was generated from an older revision. The hand-written comments in
the old scripts are gone; the design is described in
`docs/xmi_basic_db_description.md`.

The generator lists the named constraints of a SQLite table by name.
Alembic's batch mode rebuilds a table with its constraints in an order that
differs from run to run, which made the test above fail about one run in
five until phase 3 of the v2 plan fixed it.

A second test, `test_migrated_schema_matches_orm`, compares a migrated
database with the tables the ORM declares. The test suite builds its tables
from the ORM while a deployed database is built by the migrations, and the
two had drifted: the ORM declared indexes on `organizations.ref_element_id`
and `ref_relationship_id` that no migration created. Migration `0004` adds
them.

### BL-9: Test multi-`<organizations>`-block behavior — done

Tested with `tests/fixtures/Two_Organizations_Blocks.xml`. The top-level
items of all blocks are imported as root folders, in document order. The
export writes them as one `<organizations>` block: which block an item came
from is not stored.

### BL-19: Folder `<documentation>` was not imported — done

Found while reading the import for phase 2 of the v2 plan. An `<item>` in
`<organizations>` may carry `<documentation>`; the `organizations` table had
no column for it, so it was lost on import. Migration `0004` adds
`organizations.documentation`; import, export and the API
(`documentation` on `Organization`) carry it.

---

## P1 — important, schedule soon

### BL-2: Enforce XSD-permitted value ranges — done

**Done in 3.5.0** (`tests/test_v35.py`), on writes: the create and update
schemas of nodes and connections (`NodeCreate`, `NodeUpdate`,
`ConnectionCreate`, `ConnectionUpdate`, with `StyleIn`, `RGBColorIn`,
`FontIn`, `PointIn`, `BendpointIn`) hold every value of the table below to
the XSD's range, `lineWidth` (`xs:positiveInteger`) too, and answer `422`.
The read schemas stay without the ranges, so values stored before, or
imported with `XSD_DIR` empty, are still answered. **No CHECK constraints
were added** to the database: the API is its only writer, the import is held
to the same ranges by the XSD, and a migration that changes the node,
connection and bendpoint tables could not be verified on MariaDB at the
time. Add them, with a rule for rows already out of range, if another writer
appears.

What was found (2025, before v2):

The XSD constrains several numeric attributes, but neither the Pydantic
schemas nor the database layer currently enforce these bounds. A client can
POST out-of-range values today and they will be silently accepted and stored.

| Field | XSD constraint | Currently enforced? |
| --- | --- | --- |
| `RGBColor.r` / `.g` / `.b` | `xs:unsignedByte`, 0–255 | ❌ No `ge=0, le=255` on the Pydantic model; MariaDB uses `TINYINT UNSIGNED` (0–255, coincidentally correct) but SQLite/ORM have no bound at all |
| `RGBColor.a` (alpha) | 0–100 | ❌ Not enforced anywhere in the running app (only in the standalone `create_sqlite.sql` reference script, which has an explicit `CHECK (... BETWEEN 0 AND 100)`; the **MariaDB reference script uses plain `TINYINT UNSIGNED` for alpha too, allowing 0–255** — an inconsistency between the two SQL files) |
| `Node.x` / `Node.y` | `xs:nonNegativeInteger` (≥0) | ❌ Plain `int` in Pydantic and ORM |
| `Node.w` / `Node.h` | `xs:positiveInteger` (≥1) | ❌ Plain `int` |
| `Bendpoint.x` / `.y` | `xs:nonNegativeInteger` | ❌ Plain `int` |
| `Font.size` | `nonNegativeHalfGranularityDecimal` — must match `[1-9][0-9]*(\.0|\.5)?` (whole numbers or .5 increments, never 0) | ❌ Plain `float` |
| `Font.style` | Space-separated combination of `plain`\|`bold`\|`italic`\|`underline` | ❌ Free-form string, no validator |

**Suggested fix:** add `Field(ge=0, le=255)` / `Field(ge=0, le=100)` / `Field(gt=0)`
constraints to the Pydantic schemas in `app/schemas/style.py` and `app/schemas/node.py`,
and matching `CheckConstraint`s in a follow-up Alembic migration. Fix the MariaDB
alpha-channel columns (`create_mariadb.sql`) to also range-check 0–100 (e.g. via
a `CHECK` constraint, since `TINYINT UNSIGNED` alone can't express it).

---

## P2 — valuable, not urgent

### BL-7: Configurable XSD extension-vocabulary registry

`xmi_import.py`'s `_get_xsd_schema()` builds a combined schema from
`archimate3_Diagram.xsd` (a strict superset of `archimate3_Model.xsd` that
also declares `<views>`) plus `dc.xsd`, so that `<metadata>` blocks using
Dublin Core validate correctly under the base schema's
`processContents="strict"` wildcard. **[by design, but limited]** A
`<metadata>` block using any *other* vocabulary (a custom company schema, for
example) will fail strict validation and the whole import will be rejected
with a 422, even though the XSD itself is explicitly designed to allow
arbitrary extension namespaces.

**Suggested fix:** either (a) make the set of registered extension schemas
configurable (e.g. an `xsd/extensions/` directory scanned at startup), or
(b) relax validation specifically for `<metadata>` content — e.g. validate the
rest of the document strictly but skip/lax-validate the `##other` wildcard
content — which is closer to the spirit of an extensible metadata container.

### BL-10: Load-test large files/models; add upload limits

- `POST /models/import` reads the entire uploaded file into memory
  (`await file.read()`) with no size limit — a very large XMI file (or a
  malicious oversized upload) could exhaust memory. Consider a max upload
  size check (FastAPI/Starlette supports this via a custom middleware or
  reverse-proxy limit).
- `GET .../views/{id}/nodes` and `GET .../organizations` always return the
  **full nested tree** with no depth limit or pagination. For a diagram with
  thousands of nodes this could be a slow, large response. No load testing
  has been done against a model of realistic "enterprise" scale (thousands of
  elements/relationships/nodes).
- **3.12.0:** the load test of concurrent readers and writers is there
  (`tests/load/run_load.py`, README *Testing*). It found two faults, fixed
  in 3.12.0 (one transaction per request on SQLite; authentication on the
  event loop). Still open: upload limits, the full trees, and its MariaDB
  run (BL-53).

### BL-11: Auth hardening beyond a single static key

Not urgent for a single-tenant internal tool, but worth doing before this API
is exposed more broadly:

- ~~**Single static API key** shared by all clients.~~ **Done** (API-8 of the
  v2 specification): several named keys with the roles `reader`, `editor`
  and `admin`, stored as SHA-256 digests in the file named by
  `API_KEYS_FILE`. A key is rotated by adding the new one to the file,
  switching the client over, and removing the old one; each step needs a
  restart.
- Still open: **no per-model access scoping** (a key sees every model), and
  no user accounts.
- Still open: **no rate limiting** on any endpoint, including the
  file-upload import endpoint.

### BL-12: Structured logging / observability / CI pipeline

- No structured logging / request IDs / APM integration.
- No CI pipeline — no automated lint (`ruff`), type-check (`mypy`), or test
  run on push.
- **Done:** `runtests.ps1` runs the suite on SQLite and then on MariaDB with
  one command and fails if either run fails. A CI pipeline would call it.
- **Done (2026-10-24):** `runtests.ps1` also lints (`ruff`, errors only),
  runs the migration chain on MariaDB, and with `-WithClients` the suites
  of the ArchiMate Browser and the ArchiMate MCP server against this API.
  Still open: a CI service that runs it on every change (the projects have
  no remote), `mypy`, structured logging and request ids.

---

### BL-20: A folder can be moved below one of its own descendants — done

**Done in 3.5.0** (`tests/test_v35.py`): `_require_no_folder_cycle` in
`app/routers/organizations.py` walks up from the new parent and answers
`400` when it meets the node itself.


`PUT /models/{id}/organizations/{id}` accepts any existing folder of the
model as `parentId`, including the folder itself and the folders below it.
Moving folder A below its own sub-folder B closes a loop: A's parent is B and
B's parent is A. Neither hangs below a root any more, so both, with
everything filed in them, disappear from `GET …/organizations`, from the
folder helpers and from the export. The rows are still in the database, and
a second `PUT` with a valid parent brings them back.

Wanted: reject such a `parentId` with `400`, by walking up from the new
parent and refusing when the folder itself is met. The connections of a view
have the same kind of check (`_require_no_connection_cycle` in
`app/routers/views.py`), and `folder_path` in `app/services/folders.py`
already guards its own walk against a loop. Add a test that moves a folder
below its child and below its grandchild.

Older than v2; found in phase 2 of the v2 plan.

### BL-21: Property handlers do not check that the owner belongs to the model in the URL — done

**Done: there was no gap.** Checked on 2026-10-24: every handler of a
property of an element, relationship or view calls `get_or_404(…,
model_id=model_id)` for the owner before it looks the value up by owner and
property id, and has since the first commit; a value of a model-level
property is looked up with its model. A request with another model's id
answers `404` and changes nothing, in either model. 3.5.0 adds the tests
asked for below (`tests/test_v35.py`), so that it stays so. The text below
is the finding as it was written.


The property endpoints name a model and an owner in their path, for example
`PUT /models/{modelId}/elements/{elementId}/properties/{propertyId}`. The
handlers that read, update and delete one property value of an element,
relationship or view look the value up by the owner and the property id
(`_get_propval_or_404` in `app/routers/properties.py`), and do not check
that the owner is part of that model. A request with another model's id in the path therefore succeeds:

* it changes or deletes a property of an element that belongs to a model
  other than the one named;
* it adds one to the revision of the model named, not of the model that
  changed, so the `ETag` of the changed model stays valid although its
  content is different, and a client that caches by revision keeps showing
  the old value.

Today every key may reach every model, so nothing is exposed that the caller
could not reach anyway. That changes with a key that is limited to certain
models (the open part of BL-11): this gap would let such a key change
another model's properties. Fix it before that.

Wanted: check the owner against the model in every property handler, as the
element, relationship and view handlers do with
`get_or_404(…, model_id=model_id)`, and answer `404` otherwise. Add a test
per owner kind that calls each property operation with the id of another
model.

Older than v2; found in phase 2 of the v2 plan.

### BL-22 to BL-30: What the ArchiMate Browser needed beyond 2.0.0 — done

Found when the browser was moved to `/api/v2` (its `PLAN.md`, GAP-1 to
GAP-9). Each was something the browser does today and 2.0.0 could answer
only with a workaround in the client. Released as 2.1.0; `tests/test_v21.py`.

| ID | What | How |
| --- | --- | --- |
| BL-22 | A property condition in the graph helpers | `property: { name, op, value }` in the requests of `neighbourhood`, `subgraph`, `impact` and `expansion-counts` |
| BL-23 | Relationships that end on a relationship, as a list | `onRelationship=true|false` on `GET …/relationships` |
| BL-24 | More ways to name the set of a subgraph, and filters on the set | `layer`, `relationshipType`, `onRelationships`; `elementTypes`, `layers`, `property` as filters |
| BL-25 | Relationships to leave out of a subgraph | `excludeRelationshipIds` |
| BL-26 | Folder contents in the order of the model | `order=model` on `…/organizations/{id}/contents` |
| BL-27 | A view with what it refers to | `include=concepts` on `…/views/{id}/content` |
| BL-28 | Property conditions on views and in the search | `property`, `propertyValue`, `propertyOp` on `GET …/views`; `propertyOp` in the search |
| BL-29 | Relationships with their ends, sorted by them | `include=ends` and `sort=ends` on `GET …/relationships` |
| BL-30 | What the filters of a graph request left out | `filtered` in `include` of `neighbourhood` and `subgraph` |

### BL-31 and BL-32: One request per diagram — done

Found when the browser's diagrams were moved to the graph helpers. Released
as 2.2.0; `tests/test_v22.py`.

| ID | What | How |
| --- | --- | --- |
| BL-31 | A neighbourhood or impact diagram with nested boxes needed a second request, and an impact diagram had to work out itself which relationships to draw | `nesting` in the requests of `neighbourhood` and `impact`; `"include": ["relationships"]` and `fields` in `impact` |
| BL-32 | A stored view can be labelled and coloured by a property, and `include=concepts` returned summaries without properties | `fields=full` with `include=concepts` on `…/views/{id}/content`. Browser gap GAP-10 |

### BL-33: Replacing a model with a new version — done

A model exported again from its source tool, with the same `xmiIdentifier`,
could only be deleted and imported again: two steps, with a time between
them when the model did not exist, and a new model id. Released as 2.3.0;
`tests/test_v23.py`.

| What | How |
| --- | --- |
| Replace in one step, all or nothing | `replace=true` on `POST /api/v2/models/import`: delete and import in one transaction |
| Keep the model's identity | Same model id; revision + 1, so cached answers end |
| Say what changed | `changes`: added and removed XMI identifiers, number kept, for elements, relationships and views |
| Do not overwrite changes unnoticed | `expectedRevision` → `412` |

Not done (option B of the design): keeping the ids of unchanged concepts by
updating them in place. A client that needs stable references should keep
XMI identifiers, as the ArchiMate Browser's baskets already do.

### BL-34: A dry run of an import — done

A replace with the wrong file removes most of a model in one step. Clients
had no way to see what a replace would change before doing it. Released as
2.4.0; `tests/test_v24.py`. `dryRun=true` runs the import and rolls it
back; the answer has the warnings and the changes. With `expectedRevision`
a client replaces exactly the version it showed. The ArchiMate Browser
shows the changes and asks for confirmation.

### BL-35: Look up concepts by XMI identifier — done

**Done in 2.5.0** (`tests/test_v25.py`): `POST …/models/{id}/resolve`, the
second of the two forms below, for elements, relationships, views and
folders. The ArchiMate Browser uses it for its links (its BR-17).
Folders exported by Archi have no XMI identifier, so they cannot be named
this way; BL-40 adds their path of labels.

What was asked:

Since 2.3.0 a replace can give everything in a model new ids. A client that
keeps references across versions should keep XMI identifiers, as the
ArchiMate Browser's baskets do, but the API has no way to turn them back
into ids: the client has to list a whole kind and match. The browser's
diagram links and moved elements still carry ids for this reason (browser
item BR-17).

Wanted: `xmiIdentifier=` (comma-separated, up to 1000, as `ids=`) on
`GET …/elements`, `…/relationships` and `…/views`; or one
`POST …/resolve` with `{"xmiIdentifiers": [...]}` that answers
`{xmiIdentifier: {kind, id}}` for every kind at once, with the ones not
found listed. The second suits links that mix kinds.

Found on 2026-10-14, with BL-33.

## P3 — nice-to-have

### BL-40: Folders by their path of labels — done

Folders exported by Archi have no XMI identifier (none of the 161 of the
real model has one), so BL-35 cannot name them, and their ids change when
the model is replaced. **Done in 2.6.0** (`tests/test_v26.py`):
`folderPaths` in `POST …/resolve`, lists of labels from the top; the answer
gives each folder's id or null. Sibling folders with the same label: the
first in document order. The ArchiMate Browser names folders this way in
its links (its BR-18).

### BL-42: Archi files and linked models — done

Asked for on 2026-10-15. A direct reader and writer of the `.archimate`
format was weighed (no published spec; Archi's Ecore model and nested,
relative coordinates; Archi-only concepts such as profiles, images and
canvases) and set aside: Archi's command line converts both ways, so Archi
does the mapping. **Done in 2.8.0** (`tests/test_v28.py`): `.archimate` in
the import and the export, and linked models: read-only, updated from their
file by hand or every `intervalMinutes`, only from folders of
`LINKED_FILES_DIRS`. Open: a direct reader without Archi, if ever needed on
a server without it.

### BL-41: Lines without ends in the export — done

A diagram connection of type `Line` may lack its `source` or `target`: the
XSD declares both optional on `ConnectionType`, and only
`SourcedConnectionType` (the `Relationship` connections) requires them.
Archi's importer looks up every connection's source and stops with "Source
concept not found for id: null". Found on 2026-10-15 with the synthetic
model. **Done in 2.7.0** (`tests/test_v27.py`): `X-Open-Lines` on the v2
export, `GET …/export/check`, and `omitOpenLines=true`, which also leaves
out the connections that end on an omitted line. The API still accepts
such lines, because the format does.

### BL-43: ETags of a model under a reused id — done

`ETag`s were `"m{model}-r{revision}-{hash of the parameters}"`. On SQLite
`models` has no AUTOINCREMENT, so after the model with the highest id is
deleted the next one gets the same id, and it starts at revision 0: its
`ETag`s equalled the deleted model's. Seen on 2026-10-15 in the
ArchiMate Browser's smoke tests, which keep answers per `ETag`: a model
imported after another test had deleted model 3 showed that model's
statistics. Weighed: AUTOINCREMENT on SQLite (a rebuild of `models`, whose
children go with it by ON DELETE CASCADE, and nothing for a database that
is emptied or restored), and the XMI identifier in the hash (the same file
imported again has the same one). **Done** (`tests/test_etag_instances.py`):
a random `etag_salt` per model, set when the row is inserted and covered by
the hash; migration 0006 adds it with a plain ADD COLUMN, nullable so that
SQLite does not rebuild the table, and fills it for existing models. A
replacing import (BL-33) inserts the model anew and so also gets a new
salt; its revision grows anyway.

### BL-51: The relationships ArchiMate allows — done

Found on 2026-10-24: the API had no table of the relationships ArchiMate
allows between two concepts, so the quality report left out its "type not
allowed" check (HLP-10), the MCP server could not tell an assistant which
relationship fits, and writing models (the MCP server's MCP-15, the
browser's BR-11) could not check what it writes. **Done in 3.7.0**
(`tests/test_v37.py`): `GET /api/v2/metamodel/relationships` and the check
`relationshipsNotAllowed`. The table is Archi's `relationships.xml`
(Appendix B of ArchiMate 3.2), copied unchanged with its MIT licence, so
the API agrees with Archi; both junction types use its `Junction` row, and
`Relationship` stands for a relationship as an end.

**3.8.0** (`tests/test_v38.py`) decides what happens to a relationship
the table does not allow, by the setting `RELATIONSHIP_RULES`, decided with
the user on 2026-10-24: `strict` refuses it everywhere (an import with one
is refused, listing them), `strict-writes`, the default, refuses it on
create and update and keeps it with a warning in an import (files made by
other tools may have them), `lenient` keeps it everywhere with a warning.
A refusal is `422 RELATIONSHIP_NOT_ALLOWED` with the relationships in
`details`; a kept one is in `warnings`, now also in the answer of a create
or update. A new type of an element is checked against its relationships.

Not checked: ArchiMate's rules for relationships across a junction (the
relationships on both sides of a junction are of one type, and the
relationship they make together must be allowed). The table lets anything
connect to a junction. A per-model setting is not built either.

### BL-50: The metamodel the API uses — done

Asked for on 2026-10-23 by the ArchiMate MCP server: the layer of every
element type, and how the impact analysis propagates a change, were fixed
in the API but served nowhere, so every client copied them. **Done in
3.4.0** (`tests/test_v34.py`): `GET /api/v2/metamodel`.

### BL-49: The folder tree without its items — done

Asked for on 2026-10-23 by the ArchiMate MCP server: to list the sub-folders
of a folder it had to load the whole tree, every item of the model included.
**Done in 3.3.0** (`tests/test_v33.py`): `foldersOnly=true` on
`GET …/organizations` leaves the items out; counts still cover them.

### BL-48: Semicolon CSV of the impact analysis — done

Asked for on 2026-10-23: all CSV downloads of the ArchiMate Browser use the
semicolon (Excel with Czech regional settings opens a comma CSV in one
column), and its impact CSV is the API's. **Done in 3.2.0**
(`tests/test_v32.py`): `csvDelimiter` (`,` by default, or `;`) on the
impact request.

### BL-47: Linked exchange files — done

Asked for on 2026-10-20: a model could be linked to an `.archimate` file
only. **Done in 3.1.0** (`tests/test_v31.py`): an `.xml` exchange file can be
linked too and is imported as it is, without Archi; an `.xml` file in
Archi's format goes through Archi, as an `.archimate` file does.

### BL-46: Remove /api/v1 — done

Asked for on 2026-10-17: v1 is no longer needed. **Done in 3.0.0**: the
API serves `/api/v2` only, the four handlers that only v1 used (import,
export, search, the bare list of connections) and the deprecation headers
and `V1_SUNSET` are removed, and `xmi_oas.json` writes every path under
`/api/v2`. The tests that compared the versions or checked v1's own answers
are removed; the others call `/api/v2`. What this file says below about
v1 and v2 side by side is history.

### BL-45: Models that share an XMI identifier — done

Asked for on 2026-10-16: a model is sometimes made by copying the file of
another one, so both have the same identifier, and only one could be
imported (`models.xmi_identifier` was unique). The identifier together with
the name would not do: a model renamed in Archi would no longer be found by
a replacing import, and copies often keep the name too.

**Done in 2.10.0** (`tests/test_v210.py`): migration 0007 makes the
identifier a plain index, and the model's id is its identity.

* A plain import of a file whose model is there is still refused (`409`),
  with the models as `candidates`; `asNew=true` imports a separate model.
* A replacing import takes `modelId`; without it, several models with the
  identifier answer `409` with `candidates`.
* Linked models: the model linked to the file comes first, an update
  replaces the linked model by id, a file is linked to one model at most,
  and `POST /models/linked` takes `asNew`.
* Not done: giving a copy a new identifier on import. Its export would no
  longer match its file, and a replacing import of the copy's file would
  replace the original.

### BL-44: Nesting only inside elements of given types — done

Asked for on 2026-10-16: the ArchiMate Browser offers to nest
Composition and Aggregation only inside a Grouping. **Done in 2.9.0**
(`tests/test_v29.py`): `nesting.containerTypes` on the graph helpers; only
elements of those types become parents, the other nesting relationships
stay lines.

### BL-36: Say more about what a replace changes

`changes` (BL-33, BL-34) lists the XMI identifiers added and removed. A
person deciding whether to replace wants names and types, and to know what
was kept but is different.

Wanted, in `changes` of a replace and its dry run:

* `added` and `removed` as `{xmiIdentifier, type, name}`: names of added
  concepts come from the file, of removed ones from the old version (read
  before the delete);
* `changed`: the kept concepts whose type, name, documentation, properties
  or (for relationships) ends differ, with what differs.

Changing `added`/`removed` from strings to objects would break clients, so
either a new field (`addedItems`) or an `include=names` switch. The browser
would show them in its preview (browser item BR-16).

Found on 2026-10-14, with BL-34.

**Done in 3.10.0** (`tests/test_v310.py`) with new fields, so that clients
of `added`/`removed` keep working: `addedItems`, `removedItems` and
`changed` (`{xmiIdentifier, type, name, fields: {field: {before, after}}}`),
in a replace, its dry run and the update of a linked model.

### BL-37: The 409 of the import names the existing model — done

**Done in 2.10.0** with BL-45: the error body has `candidates`, the models
with the file's identifier (id, name, revision).

An import of a file whose model is already there answers `409` with a
message that contains the XMI identifier. A client that offers to replace
that model (the ArchiMate Browser does) cannot say which model it is
without matching the text or listing the models.

Wanted: `details` (or a field `existingModel`) in the error body with the id
and name of that model.

Found on 2026-10-14, with BL-33.

### BL-38: Replace a model and keep the ids of what did not change

A replace (BL-33) deletes the model's content and imports the file anew, so
ids may change (option A of the design). Option B updates in place instead:
elements, relationships, views and property definitions are matched by XMI
identifier and updated, new ones inserted, missing ones deleted; what lies
below them (properties, view nodes and connections, the folder tree) is
rebuilt. Unchanged concepts keep their ids, so links and references held by
clients keep working, and `changed` (BL-36) comes for free.

Effort: the importer's insert passes become look-up-or-update. With BL-35
done, clients can live without it; build it only if stable ids are needed
by clients that cannot keep XMI identifiers.

Found on 2026-10-14, with BL-33.

### BL-39: createinstallpackage.ps1 fails when run with `powershell -File` — done

**Done 2026-10-14:** `-OutputDir` defaults to empty and is resolved in the
script's body. Tried with `powershell -File` from Git Bash and from a
PowerShell prompt, with and without `-OutputDir`.

The default of `-OutputDir` is `(Join-Path $PSScriptRoot "dist")` in the
`param()` block. Run from a PowerShell prompt (`.\createinstallpackage.ps1`)
it works; run as `powershell -File createinstallpackage.ps1`, for example
from Git Bash or a scheduled task, `$PSScriptRoot` is still empty there and
the script stops with *Cannot bind argument to parameter 'Path' because it
is an empty string*.

Wanted: default `-OutputDir` to `""` and resolve it in the body
(`if (-not $OutputDir) { $OutputDir = Join-Path $PSScriptRoot "dist" }`).
The browser's script of the same name has the same line (browser item EN-9).

Found on 2026-10-14.

### BL-13: Bulk endpoints

No bulk endpoints (e.g. bulk-create elements, bulk-reorder `sort_order`
across siblings) — every mutation is one HTTP round trip. Fine at current
scale; would matter for scripted bulk edits against a large model.

**Done in 3.9.0** (`tests/test_v39.py`), asked for on 2026-10-25 after the
first real use of the MCP server's write tools (27 edits of one clean-up,
one call each): `POST /models/{id}/changes` applies up to 1000 operations
(elements, relationships, properties, filing) in order and in one
transaction; later operations name items made by earlier ones by a `ref`;
the first failure rolls everything back; `expectedRevision` checks that the
model has not changed since it was read. Not covered: views, nodes and
connections, property definitions as such, reordering folder items.

### BL-52: Folders in the changes in one transaction

`POST /models/{id}/changes` (BL-13, 3.9.0) files items in existing folders
(`fileItem`, the `folderId` of a create), but cannot make, rename, move or
delete a folder. A client that builds a piece of a model in a new folder
needs a call to `POST /organizations` first, outside the transaction, and
cannot name the new folder by a `ref`. Found on 2026-10-25, when the MCP
server got its folder tools (MCP-24, 1.5.0) and `apply_changes` could not
follow (MCP-25).

Wanted, as operations of the changes:

* `createFolder`: `label`, `documentation`, the parent (`folderId` or
  `folderRef`; none: the top level), `sortOrder` (default: after the
  others), `ref`;
* `updateFolder`: `label`, `documentation`, a new parent (the cycle check of
  BL-20 applies);
* `deleteFolder`: refused while it holds anything, unless
  `moveContentsTo` names a folder; never deletes elements, relationships or
  views;
* `folderRef` wherever an operation takes a `folderId`.

Open: refuse two folders of one label under one parent (the MCP server does
it on its side; MU-12 of the epic lists it for concurrent creates).

**Done in 3.10.0** (`tests/test_v310.py`) as wanted, with `parent` (an
`{id}` or `{ref}`) instead of `folderId`/`folderRef` on the folder
operations themselves. The changes refuse a second folder of one label in
one place (`409`); the plain `/organizations` endpoints still allow it,
since imported models can have such folders.

### BL-53: Migration 0008 on MariaDB

3.11.0 added the tables `users`, `api_keys` and `change_log` (migration
`0008`, with JSON columns). They were tested on SQLite only: the MariaDB
runs are done by hand, on the user's server.

Wanted, on an empty scratch database:

* `python docs/generate_reference_sql.py --mariadb <url>`: migrates up to
  0008 and back, and writes `docs/create_mariadb.sql`. Until then
  `test_reference_sqlite_script_is_what_the_migrations_produce` fails on its
  MariaDB line (the script still says revision 0007).
* `DB_URL=<url> pytest`: the suite, the 14 MariaDB tests included; checks
  the JSON columns of `change_log` and the users and keys on MariaDB.
* The upgrade and downgrade of 0008 on a MariaDB database with data (O10).

Found on 2026-10-26, with 3.11.0. Postponed by the user.

3.12.0 adds migration `0009` (a unique constraint on `property_definitions
(model_id, name)`, by `batch_alter_table`, a plain `ALTER TABLE` on
MariaDB) and the row lock of the version check (`SELECT … FOR UPDATE`).
3.13.1 adds migration `0010` (the folded copies of the searched texts,
filled by the migration in batches). All want the same MariaDB run, and then the load test against it
(`tests/load/run_load.py`, T8 of `EPIC_STAGE2_DECISIONS.md`) to compare
with SQLite.

**Run on 2026-10-27** (the user's MariaDB, scratch database):

* `generate_reference_sql.py --mariadb`: the downgrade of `0008` failed
  (error 1553: the index of `api_keys.user_id` dropped before its table,
  while the foreign key needs it). Fixed: the table is dropped with its
  index. Then up to `0010` and down to base passed, and
  `docs/create_mariadb.sql` is at revision `0010`.
* `runtests.ps1 -MariaDbUrl …`: lint, the suite on SQLite, the migrations
  up, down and up on MariaDB, and the suite on MariaDB all passed.
* The upgrade with data: the installed API's database (MariaDB) went through
  `0008` to `0010` with each deploy, and `0010` filled the folded columns of
  every row.
* The load test against MariaDB found that writers of one model failed
  when they came at the same time: 716 of 3331 requests (1020 "Record has
  changed since last read", 1213 deadlocks, and requests on the same
  connections without an answer). Fixed in 3.13.2: a writing request locks
  its model's row first. Afterwards 3354 requests (56/s), 0 errors, 0 lost
  writes; see the table in `EPIC_STAGE2_DECISIONS.md`.

**Done on 2026-10-27, in 3.13.2.** Left for later: BL-55 (MariaDB slower
than SQLite under load).

### BL-56: Created views

The Browser and the MCP server will write views: the Browser stores a diagram it laid
out (*Save as view*), the MCP server proposes one and renames or deletes it (MCP-28).
Views from the model's source (import, linked file) and views created here must be told
apart, and an update from the source must keep what was created here: the sync stays
one-way, file to model. The whole design, with decisions V1 to V12, is
[CREATED_VIEWS.md](CREATED_VIEWS.md). Proposed and decided 2026-10-29; **done in 3.15.0**.

### BL-55: MariaDB slower than SQLite under load

Load test, 3.13.2, real model's size, 10 readers and 5 writers: 56
requests/s on MariaDB against 82 on SQLite; search 307 ms against 207 ms
(median). One search alone takes 33 ms, with 8 readers beside it 215 ms:
the time goes into the interpreter, not the database. The API is one
process, and PyMySQL decodes every row in Python. To try: `mysqlclient`
(the C driver; `mysql+mysqldb://`), or several worker processes (uvicorn
`--workers`; the per-model lock of 3.13.2 already works across processes).
Found 2026-10-27.

**Done on 2026-10-30, in 3.18.0.** The same load test, API 3.17.1, MariaDB
11.7: with `mysqlclient` 2.3.0 (`mysql+mysqldb://…?charset=utf8mb4`) **82
requests/s instead of 57**, writes half as long (rename 248 against 479 ms,
median), drawing a view 160 against 265 ms, reading an element about the
same (140 against 127 ms); 0 errors, 0 lost writes; the suite passes on it.
That is SQLite's rate, so worker processes are not needed for a team of
this size; they stay possible (the change events of 3.17.0 read the record
of changes, so they work across processes too). `mysqlclient` is in
`requirements.txt` for Windows, where it comes as a wheel; elsewhere it
needs the MariaDB client library and is installed by hand. PyMySQL stays
for `mysql+pymysql://`.

### BL-54: Search under load

The load test of 3.12.0 on a model of the real one's size (about 1000
elements, 70 views), SQLite, 10 readers and 5 writers: reading an element
takes 20 ms (median), drawing a view 190 ms, but a search 1.9 s (median),
3.4 s (95th percentile). Search ranks in Python over every match and its
properties (`app/routers/v2/search.py`). To look at: the time of one search
without load, then BL-14 (FTS5 / FULLTEXT) or narrower queries. Found
2026-10-26.

**Done in 3.13.1.** One search without load took 20 to 30 ms; with 8
readers and no writer it took 1.1 s. The cause was the interpreter, not the
database: SQLite folds only ASCII letters, so the predicates called Python's
`casefold` from SQL about 14 times per row, and requests run in threads that
take turns at the interpreter. Every such call waited for its turn, by
default up to 5 ms. Two changes:

* **Folded copies of the searched texts** (migration `0010`): `name_folded`
  and `documentation_folded` on elements, relationships and views,
  `value_folded` on property values, kept by the ORM on every write
  (`app/models/folding.py`). The search, the `name` filter of the lists and
  the property filters compare these inside the database.
* **A 1 ms switch interval** of the interpreter (`app/__main__.py`), which
  shortens the wait of every thread that hands over to SQLite for each row.

Load test, real model's size, 10 readers and 5 writers, 60 s: search 1.9 s
→ 207 ms (median), 3.4 s → 379 ms (95th percentile); 61 → 82 requests per
second; no errors, no lost writes.

### BL-14: Full-text search upgrade

The search matches substrings with `LIKE`. Since v2 (API-6) it ranks its
results, pages them, and compares text without regard to case for every
letter; see "Search" in the README. It reads every row of the model for each
request, which is fast enough at the size measured: 27 to 55 ms on a model of
1,057 elements and 1,480 relationships (SQLite, 2026-10-10), against a target
of 200 ms. SQLite FTS5 or MariaDB `FULLTEXT` indexes would be the next step
if models grow by an order of magnitude or more. The parameters of the v2
search were chosen so that they stay valid with such an index.

### BL-15: OpenAPI examples — done

Every endpoint that v2 adds or changes has a response example in
`xmi_oas.json`, and the four graph helpers that take a request body have a
request example. `docs/generate_openapi_examples.py` produces them by calling
the endpoints on the synthetic test model, so an example is always a
response the API really gives; a test fails when an operation loses its
example. The plain CRUD endpoints have no examples; their schemas describe
them. (Until 3.0.0, these were the endpoints v1 and v2 shared.)

## Appendix: deliberate simplifications (not backlog items)

These are already documented in `xmi_basic_db_description.md` §4 and are
**by design**, not bugs — listed here only so anyone skimming this file
doesn't mistake them for oversights. Only turn one into a real backlog item
if a concrete use case actually needs it.

- **Full `<viewpoints>` catalog** (concerns, stakeholders, `viewpointPurpose`,
  `viewpointContent`, `allowedElementType`/`allowedRelationshipType`,
  `modelingNote`) is not modeled. Only the resolved `viewpoint` /
  `viewpointRef` strings on each `<view>` are kept; a full `<viewpoints>`
  block in a source file is dropped with a logged warning.
- **Only the first `<viewRef>`** per node/connection is imported/exported,
  even though the XSD allows `0..unbounded` (multiple drill-down targets).
- **Stereotypes / `<extensions>`** referenced by key/keyref plumbing in
  `archimate3_Model.xsd` are not modeled at all — no `<stereotype>` element
  type is actually defined in any of the four XSD files reviewed, so there's
  nothing concrete to import even if we wanted to.
- **Text position and alignment of node labels** are not stored. Archi has
  them, but the Open Exchange Format has no attribute for them, so no import
  can supply them (API-12 of the v2 specification, option A).
- **Document-wide `xs:ID` uniqueness** is only approximated per-table,
  scoped to `(model_id, xmi_identifier)`, rather than truly enforced across
  every concept/view/node/connection combined in one global namespace.
