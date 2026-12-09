# Implementation plan: ArchiMate API v2

This plan covers every open item from two sources and is the place where
progress is tracked:

* [API_IMPROVEMENTS.md](API_IMPROVEMENTS.md): the v2 specification
  (API-1 – API-12, HLP-0 – HLP-10, and its cross-cutting section 0).
* [IMPROVEMENTS.md](IMPROVEMENTS.md): the existing backlog (BL-1 – BL-18).

Those two files stay the source of truth for *what* each item requires. This
file says *in which order* the items are built, what they depend on, and how
far each one is. Item IDs are never renumbered. The cross-cutting conventions
of the spec have no ID of their own, so they are tracked by section number
(§0.1 – §0.6).

* **Baseline:** API 1.0.0, migrations `0001`–`0003`, 122 tests, 69 routes
  under `/api/v1`, commit `b93cb0b`.
* **Status as of 2026-12-09:** 3.30.0 (`select` in the search, live template diagram counts); 3.29.0 (`only where` with and / or, `incoming none`, `properties` in the graph helpers); 3.28.0 (deleting a script's recipes); 3.27.0 (`{id}` and `{xmi}` in templates). Since 3.21.0: recipes (3.22.0), renaming and deleting
  source views (3.23.0), recipe scripts (3.24.0, [RECIPE_SCRIPTS.md](RECIPE_SCRIPTS.md)), a recipe
  edited as a script and kept scripts (3.25.0), live templates (3.26.0). What is open is listed in
  [Open ideas and tasks](#open-ideas-and-tasks-as-of-2026-11-28).
* **Status as of 2026-11-09:** 3.21.0. Since 3.19.0: the link-files picker, the whole-model
  subgraph and AND/OR property searches (3.20.0); `requireIfMatch` in `GET /auth/me`, and the
  tests independent of a `.env` with `REQUIRE_IF_MATCH=true` (3.21.0), for clients that now
  send a version with every change.
* **Status as of 2026-10-30:** 3.19.0. Since 3.13.1: MariaDB checked again (3.13.2), the
  model's snapshot for offline copies (3.14.0, of a part in 3.19.0), created views (3.15.0,
  [CREATED_VIEWS.md](CREATED_VIEWS.md)), editing in the Browser (3.16.0,
  [BROWSER_EDITING.md](BROWSER_EDITING.md)), change events, stage 3 of the multi-user epic
  (3.17.0), the C driver for MariaDB (3.18.0).
* **Status as of 2026-10-26:** 3.13.1. Since 3.6.0: the relationships
  ArchiMate allows (3.7.0, 3.8.0), changes in one transaction (3.9.0,
  3.10.0), stages 1 and 2 of the multi-user epic (3.11.0, 3.12.0; see
  [EPIC_MULTIUSER.md](EPIC_MULTIUSER.md)), hide rules and the export as an
  SQLite database (3.13.0), search under load (3.13.1). What is next is in
  [IMPROVEMENTS.md](IMPROVEMENTS.md) and the epic; the details of each
  release in [CHANGELOG.md](CHANGELOG.md).
* **Status as of 2026-10-17:** releases 2.0.0 (phases 1 to 5), 2.1.0 to 2.10.0
  3.0.0 and 3.1.0 to 3.6.0 are finished. 2.1.0 and 2.2.0 added what the ArchiMate Browser needed
  beyond 2.0.0 (BL-22 to BL-32); 2.3.0 replaces a model with a new
  version of its file (BL-33), 2.4.0 adds a dry run of an import
  (BL-34), 2.5.0 turns XMI identifiers into ids (BL-35), 2.6.0
  folder paths (BL-40), 2.7.0 warns about lines without ends in the
  export (BL-41), 2.8.0 reads and writes Archi's files and links models
  to them (BL-42), 2.9.0 tells models apart in ETags (BL-43) and nests
  only inside given element types (BL-44), 2.10.0 lets models share an
  XMI identifier (BL-45), 3.0.0 removes `/api/v1` (BL-46), 3.1.0 links
  exchange files too (BL-47), 3.2.0 writes the impact CSV with a
  semicolon on request (BL-48), 3.3.0 gives the folder tree without its
  items (BL-49) and 3.4.0 the metamodel (BL-50), both for the ArchiMate MCP
  server; 3.5.0 holds what clients send to the XSD's ranges (BL-2) and
  stops folder loops (BL-20), the first two steps of phase 6; 3.6.0 adds
  the reports (HLP-10 to HLP-12), 3.7.0 the relationships ArchiMate allows
  (BL-51) and with them the quality check 3.6.0 left out, 3.8.0 the
  setting `RELATIONSHIP_RULES` that refuses or warns about the others.
  Phase 6
  holds what was planned for later. What this plan says about v1 next to
  v2 is history.
  The suite has 1,361 tests (2026-10-24); 14 of them need the real model.

## Open ideas and tasks (as of 2026-11-28)

Everything known to be unfinished or undecided, across the three projects; the
Browser's and the MCP server's PLAN.md list their own in the same section and
point here for the shared ones. Remove an entry when it is done or dropped.
The tracker items still `todo` or `doing` above (BL-7, BL-10, BL-11, BL-12,
BL-14) and the open points (O1 to O30) stay where they are.

**Waiting for your decision**

| # | Idea | Where it stands |
| --- | --- | --- |
| X1 | **Reporting tool** (a 4th project?) | Discussed 2026-11-21. Recommended: not a separate analytical server for now; dashboards through stable SQL reporting views and a BI tool (Metabase), recurring report documents through a small report generator that is a client of the API, ArchiMate-specific reports in the API. Waiting for your answers on audience, outputs and history. `recipe_images` (MCP 1.17.0) is a first piece of it |
| X2 | **PostgreSQL** as a third database | Estimated 2026-11-21 at 1.5 to 2.5 days, API only: a test database, the full suite on it, `as_number` with `~`, a reference schema, the SQL skill's third dialect. Needs a PostgreSQL server here and the goal (a third engine, or moving the live data) |
| X3 | **Multi-user epic, stage 4 and the rest** ([EPIC_MULTIUSER.md](EPIC_MULTIUSER.md)) | Not built: sign-in with an identity provider and OAuth for Claude Desktop's remote connectors (MU-3), keys or roles per model (MU-5, with O1 and BL-11), read-only models (MU-6), imports while others work (MU-11), undo (MU-18), the MCP server on a shared machine (MU-20 to MU-22), services and updates (MU-23, MU-25, MU-26), relationship rules per model (MU-29). Only needed if others will use the tools |
| X4 | **MCP-16, MCP-29** (the MCP server's PLAN.md) | Parked since 2026-10-25: model tools (import, export, refresh), `delete_model`, metadata blocks, the Browser's helper endpoints |

**Recipe scripts: left open on purpose**

| # | Item | Notes |
| --- | --- | --- |
| R1 | Words for the Layout panel's layering and placement | A recipe that uses them loses them when saved as a script (the dialog says so) |
| R2 | A script line for the relationships on relationships (`rt~@rel`) and for explore diagrams | Explore diagrams are drawing (elements added by hand), not rules; probably never |
| R3 | Change events for kept scripts and live templates | Keeping or deleting one is not a change of the model's content (no revision, no event): another open Browser sees it after *Refresh* |
| R4 | Forgetting a kept script's text from the Browser | 3.28.0: `delete-recipes` with `forget` (MCP `delete_script_recipes`, also for a script without recipes); the Browser forgets a text only together with its diagrams, or a live template |
| R5 | Live templates in offline copies | The snapshot holds no scripts; a copy shows no live templates |
| R6 | Caching the diagrams of a live template | Each opening compiles the script again (milliseconds on the models here); an ETag if models grow |
| R7 | Images of a script in the Browser (a zip of PNG/SVG) | The MCP server's `recipe_images` does it for reports |
| R8 | The editor: completion of element names and folder paths, hover help, the error's column marked in the text | Needs element names from the API while typing |

## How to track progress

* Change the **Status** column in the tracker below: `todo`, `doing`, `done`,
  `dropped`, or `blocked` (with the reason in the Notes column).
* An item is `done` only when all of these hold:
  1. its acceptance criteria from the spec are automated tests;
  2. the suite passes on SQLite and on MariaDB;
  3. `xmi_oas.json` describes it;
  4. README and `docs/` are updated where the item changes behaviour.
* Reference the ID in the commit subject, as before
  (`Fix BL-18: …`, `Add API-4: …`).

## Tracker

Priority and effort are copied from the source documents. "Phase" refers to
the phases below.

### v2 specification items

| ID | Title | Pri | Effort | Phase | Depends on | Status | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| §0.1 | `/api/v2` routing, v1 kept, deprecation headers | – | M | 1, 5 | – | done | v1 responses carry `Deprecation` and `Link`; `Sunset` once `V1_SUNSET` is set (decision D7) |
| §0.2 | Paging convention | – | – | 1 | – | done | Delivered by API-1; every paged query now has a fixed order |
| §0.3 | Error conventions (403, 400, 422) | – | S | 1 | – | done | |
| §0.4 | `/health` with `apiVersions` | – | S | 1 | – | done | |
| §0.5 | OpenAPI 2.0.0 | – | M | every phase, 5 | – | done | Version 2.0.0, v1 operations marked deprecated, an example for every v2 endpoint (BL-15) |
| §0.6 | Tests on SQLite and MariaDB; synthetic test model | – | M | 1, every phase | – | done | Every item was closed with the suite passing on both databases |
| API-1 | Consistent paging limits | P1 | S | 1 | – | done | Real model checked 2026-10-10: 480 items, total 1,480 |
| API-2 | Connections envelope, view `content` | P1 | S | 3 | API-1, API-9 | done | Breaking in v2 only. Real model checked 2026-10-10: `content` equals the separate responses for all 72 views; largest view (53 nodes, 60 connections) in 27 ms |
| API-3 | CORS | P1 | S | 1 | – | done | |
| API-4 | Views containing an element or relationship | P1 | S | 3 | API-1 | done | Real model checked 2026-10-10: equals a scan of all views for all 1,057 elements and 1,480 relationships |
| API-5 | Model statistics | P2 | S | 3 | API-11, HLP-0 | done | Real model checked 2026-10-10: totals as in the spec (1,057 / 1,480 / 72 / 161 folders); 19 ms on SQLite, target 200 ms |
| API-6 | Search v2 | P1 | M | 3 | API-1 | done | Escaping and case folding also applied to v1. Real model checked 2026-10-10: 27–55 ms on SQLite, target 200 ms. `accents=ignore` (optional) not built: O13 |
| API-7 | Fast local access on Windows | P2 | S | 1 | – | done | Measured 2026-10-10: `localhost` 0.007 s with the launcher, 2.03 s without |
| API-8 | API keys with roles | P1 | M | 1 | §0.3 | done | The optional per-key model scope (requirement 7) is not built |
| API-9 | Connections attached to connections | P2 | M | 2 | BL-4 | done | Real model checked 2026-10-10: all 11 kept. Acceptance fixture: see O9 |
| API-10 | View link index | P2 | S | 3 | API-1 | done | Real model checked 2026-10-10: 76 links, one per `<viewRef>` tag; the spec quotes 75 (see the result of phase 3) |
| API-11 | Views in folders | P2 | S | 2 | BL-4 | done | Real model checked 2026-10-10: all 72 views filed. Models must be re-imported |
| API-12 | Text position and alignment | P3 | M | 2 | – | done | Option A (decision D2): not implemented, documented as a deliberate simplification |
| HLP-0 | Model revision and `ETag` | P2 | S | 2 | – | done | `ETag` and `304` on the statistics and on every helper, also on those that use `POST` |
| HLP-1 | Multi-hop neighbourhood | P1 | M | 4 | graph module | done | Equal to the browser in all 300 exported cases. Real model checked 2026-10-10: "ERP Core" gives 51 / 75 at one hop and 109 / 158 at two, as the spec says; 21 and 30 ms, target 150 ms |
| HLP-2 | Subgraph of a set, optional nesting | P1 | M | 4 | graph module, HLP-7 | done | Equal to the browser's `relationshipsForDiagram` and `computeNesting` in the exported cases |
| HLP-3 | Impact and dependency analysis | P2 | M | 4 | graph module | done | Equal to the browser's `analyse()` in all 194 exported cases, including the relationship followed and the origin of every element. CSV: see O22 |
| HLP-4 | Paths between two elements | P3 | M | 4 | graph module | done | New; the browser has nothing to compare with. Cases worked out by hand |
| HLP-5 | Expansion counts | P1 | S | 4 | graph module | done | Equal to the browser's `hiddenNeighbours` and `hiddenByType` for every element |
| HLP-6 | Degree on element lists | P2 | S | 4 | – | done | On the element list, a single element, the search, and the neighbourhood and subgraph helpers. Not on the other helpers: O21 |
| HLP-7 | Folder and view helpers | P1 | S | 4 | API-11 | done | Counts, contents and paths equal to the browser's, apart from finding F12. Beyond the spec: `…/folders` returns every path of an item filed more than once (finding F15) |
| HLP-8 | Batch fetch by ids | P2 | S | 3 | API-1 | done | The `fields` parameter of the spec's example is not part of it: O15 |
| HLP-9 | Property index and property filters | P2 | M | 4 | API-6 | done | Index equal to the browser's. Beyond the spec: `propertyOp` also takes `ne` and `missing`, the two operations of the browser's filter that the spec left out (added 2026-10-11) |
| HLP-10 | Model quality report | P3 | M | 6 | API-4, HLP-7 | done | 3.6.0. "Type not allowed" followed in 3.7.0 (BL-51) |
| HLP-11 | Relationship matrix | P3 | M | 6 | HLP-2, HLP-4 | done | 3.6.0. No parity fixtures: the browser has no matrix yet |
| HLP-12 | Hierarchy for landscape maps | P3 | M | 6 | HLP-2, HLP-7, HLP-9 | done | 3.6.0. No parity fixtures, as HLP-11 |

### Backlog items

| ID | Title | Pri | Effort | Phase | Depends on | Status | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| BL-1 | Automated test suite | P0 | L | – | – | done | |
| BL-2 | Enforce XSD value ranges | P1 | M | 6 | BL-4 | done | 3.5.0, on writes; no database constraints (see `IMPROVEMENTS.md`) |
| BL-3 | `conceptRef`/`xpathPart` only on Label nodes | P1 | S | 2 | – | done | |
| BL-4 | Import warnings in the response | P1 | S | 2 | – | done | v2 only; v1 keeps its response |
| BL-5 | Verify MariaDB end to end | P1 | M | – | – | done | |
| BL-6 | Real database health check | P1 | S | 1 | – | done | |
| BL-7 | XSD extension registry | P2 | M | 6 | – | todo | Moves to phase 2 only if D2 = option B |
| BL-8 | SQL DDL against Alembic drift | P2 | S | 2 | 0004 | done | Scripts are generated; decision D9 |
| BL-9 | Several `<organizations>` blocks | P2 | S | 2 | – | done | All blocks imported; exported as one |
| BL-10 | Large models, upload limits | P2 | M | 6 | – | todo | Size caps of API-2 and HLP arrive earlier |
| BL-11 | Auth hardening | P2 | M | 1, 6 | – | doing | Roles and several keys done by API-8. Rate limiting and per-model scope stay for phase 6 |
| BL-12 | Logging, observability, CI | P2 | M | 6 | – | doing | `runtests.ps1` runs lint, both databases, the MariaDB migrations and the clients (2026-10-24). A CI service, `mypy` and logging stay for phase 6 |
| BL-13 | Bulk endpoints | P3 | M | 6, 3.9.0 | – | done | `POST /models/{id}/changes`: many operations in one transaction, refs between them, `expectedRevision`. For the MCP server's batch tool and the multi-user epic (MU-9) |
| BL-14 | Full-text search indexes | P3 | M | 6 | API-6 | todo | Only if API-6 misses its 200 ms target. It does not on the real model (55 ms at most, 2026-10-10) |
| BL-15 | OpenAPI examples | P3 | S | 5 | §0.5 | done | For the endpoints v2 adds or changes. Generated from live responses, not copied from the spec: see the result of phase 5 |
| BL-16 | API versioning strategy | P3 | S | 1 | – | done | Closed by §0.1 |
| BL-17 | 500 on duplicate `xmiIdentifier` | P1 | S | – | – | done | |
| BL-18 | Relationship ends on a relationship | P0 | M | – | – | done | |
| BL-19 | Folder `<documentation>` was not imported | P1 | S | 2 | 0004 | done | New in phase 2; fixed in migration `0004` |
| BL-20 | A folder can be moved below one of its own descendants | P2 | S | 6 | – | done | 3.5.0. Was open point O8 |
| BL-21 | Property handlers do not check that the owner belongs to the model in the URL | P2 | S | 6 | – | done | There was no gap; 3.5.0 adds the tests. Was open point O11 |
| BL-22 | A property condition in the graph helpers | P1 | S | 2.1.0 | – | done | `property: { name, op, value }` in the requests of `neighbourhood`, `subgraph`, `impact` and `expansion-counts`. Browser gap GAP-1 |
| BL-23 | Relationships that end on a relationship, as a list | P1 | S | 2.1.0 | – | done | `onRelationship=true|false` on `GET …/relationships`. Browser gap GAP-2 |
| BL-24 | More ways to name the set of a subgraph, and filters on the set | P1 | S | 2.1.0 | – | done | `layer`, `relationshipType`, `onRelationships`; `elementTypes`, `layers`, `property` as filters. Browser gap GAP-3 |
| BL-25 | Relationships to leave out of a subgraph | P1 | S | 2.1.0 | – | done | `excludeRelationshipIds`. Browser gap GAP-4 |
| BL-26 | Folder contents in the order of the model | P1 | S | 2.1.0 | – | done | `order=model` on `…/organizations/{id}/contents`. Browser gap GAP-5 |
| BL-27 | A view with what it refers to | P1 | S | 2.1.0 | – | done | `include=concepts` on `…/views/{id}/content`. Browser gap GAP-6 |
| BL-28 | Property conditions on views and in the search | P1 | S | 2.1.0 | – | done | `property`, `propertyValue`, `propertyOp` on `GET …/views`; `propertyOp` in the search. Browser gap GAP-7 |
| BL-29 | Relationships with their ends, sorted by them | P1 | S | 2.1.0 | – | done | `include=ends` and `sort=ends` on `GET …/relationships`. Browser gap GAP-8 |
| BL-30 | What the filters of a graph request left out | P1 | S | 2.1.0 | – | done | `filtered` in `include` of `neighbourhood` and `subgraph`. Browser gap GAP-9 |
| BL-31 | Nesting from `neighbourhood` and `impact`; the relationships to draw from `impact` | P1 | S | 2.2.0 | – | done | Found in the browser's phase 3 |
| BL-32 | Complete concepts of a view: `fields=full` with `include=concepts` | P1 | S | 2.2.0 | – | done | Browser gap GAP-10 |
| BL-33 | Replace a model with a new version of its file in one step: `replace=true` on the import, `expectedRevision`, `changes` | P1 | S | 2.3.0 | – | done | Asked for by the user |
| BL-34 | A dry run of an import: `dryRun=true`, rolled back, with warnings and changes | P1 | S | 2.4.0 | BL-33 | done | For the browser's preview before a replace |
| BL-35 | Ids by XMI identifier: `POST …/resolve` for elements, relationships, views and folders | P2 | S | 2.5.0 | BL-33 | done | For the browser's links (its BR-17) |
| BL-40 | Folders by their path of labels in `POST …/resolve` (`folderPaths`) | P2 | S | 2.6.0 | BL-35 | done | Archi's folders have no identifier; the browser's BR-18 |
| BL-41 | Lines without ends in the export: `X-Open-Lines`, `…/export/check`, `omitOpenLines` | P2 | S | 2.7.0 | – | done | Archi refuses them, the XSD allows them |
| BL-42 | `.archimate` import and export, linked models (read-only, updated by hand or on a schedule) | P1 | M | 2.8.0 | BL-33 | done | Asked for by the user; Archi converts |
| BL-43 | ETags of a model under a reused id: `etag_salt` (migration 0006) | P1 | S | 2.9.0 | – | done | Seen in the browser's tests |
| BL-44 | Nesting only inside elements of given types: `nesting.containerTypes` | P2 | S | 2.9.0 | BL-31 | done | The browser's "only inside a Grouping" |
| BL-45 | Models that share an XMI identifier: migration 0007, `asNew`, `modelId`, `candidates` (also BL-37) | P1 | S | 2.10.0 | BL-33, BL-42 | done | Asked for by the user: models copied by copying the file |
| BL-46 | Remove `/api/v1`: v2 only, no deprecation headers, `xmi_oas.json` under `/api/v2` | P2 | S | 3.0.0 | – | done | Asked for by the user |
| BL-47 | Linked exchange files: `.xml` without Archi | P2 | S | 3.1.0 | BL-42 | done | Asked for by the user |
| BL-48 | Semicolon CSV of the impact analysis: `csvDelimiter` | P3 | S | 3.2.0 | HLP-3 | done | The browser's CSV downloads |
| BL-49 | The folder tree without its items: `foldersOnly` | P3 | S | 3.3.0 | – | done | The ArchiMate MCP server's folder browsing |
| BL-50 | The metamodel the API uses: `GET /metamodel` | P3 | S | 3.4.0 | – | done | The ArchiMate MCP server's type catalogue |
| BL-51 | The relationships ArchiMate allows: `GET /metamodel/relationships`, quality check `relationshipsNotAllowed`; `RELATIONSHIP_RULES` | P2 | S | 3.7.0, 3.8.0 | BL-50, HLP-10 | done | Archi's table; for the quality report, the MCP server and writing models. Not checked: relationships across a junction |

## Findings from checking the spec against the code

The spec was compared with the code at the baseline. Its descriptions of the
current behaviour are correct (paging limits, bare connections array, search,
single key, import order, `SET NULL` on organization references). Four points
affect the plan:

* **F1: the sample model is available, but it is not public.**
  `../test_data/model.xml` (a large real model, checked 2026-10-10) matches the
  spec: 1,057 elements, 1,480 relationships, 72 views, 161 folders. Its
  content must not be committed, and it lies outside `ArchiMateAPI/`. The
  tests therefore use two models; see "Test models" below.
* **F2: API-9 loses real data today.** The sample has 11 connections whose
  end is another connection. The import drops all of them. The spec rates
  API-9 as P2; this plan treats it as P1 and builds it in phase 2.
* **F3: the import also drops all 72 folder items that reference views**
  (API-11). The sample has 7 relationships that end on a relationship, so it
  exercises BL-18 as well. It contains 76 `<viewRef>` tags where the spec
  counts 75 drill-down links. Checked in phase 3: all 76 are real links; see
  the result of phase 3.
* **F4: the route test covered `/api/v1` only.** Fixed in phase 1:
  `tests/test_openapi.py::test_openapi_paths_match_live_routes` now compares
  every route under `/api/` and `/health` with the served description.
* **F5: `xmi_oas.json` disagreed with the code about paging** (found in
  phase 1). It listed `limit`/`offset` on search, which has neither, and
  left them out on the five property lists. Corrected, and
  `tests/test_paging.py` now compares the two.

* **F6: folder documentation was lost on import** (found in phase 2). The
  `organizations` table had no column for it. Tracked as BL-19 and fixed in
  migration `0004`.
* **F7: the migrations and the ORM had drifted** (found in phase 2). The ORM
  declared two indexes on `organizations` that no migration created. The
  test suite builds its tables from the ORM, a deployed database is built by
  the migrations, and nothing compared them. `0004` adds the indexes, and
  `tests/test_migrations.py` now compares the two schemas.
* **F8: with XSD validation on, most unresolvable references never become
  import warnings** (found in phase 2). The schema's key references reject
  them first, with `422`. BL-4 therefore matters for what the XSD cannot
  express (connection cycles, a connection attached to the wrong connection,
  a folder item that references a node) and for imports with validation
  switched off.
* **F9: `xmi_oas.json` described two filters that did not exist** (found in
  phase 3): `q` on the elements list and `name` on the relationships list.
  A client that sent them got an unfiltered list and no error. `q` is removed
  from the description, since the search does that job; `name` on
  relationships is now implemented, with the same rule as on elements. The
  route test compares paths and methods only, not query parameters, which is
  why this was not caught; see O16.
* **F10: the test of the generated SQLite reference script failed about one
  run in five** (found in phase 3; the test is from phase 2). Alembic's batch
  mode rebuilds a table with its constraints in an order that differs from
  run to run, so the generated text differed while the schema did not. The
  generator now lists the named constraints of a table by name. Checked with
  25 runs in a row.
* **F11: the `name` filters and the v1 search treated `%` and `_` as
  wildcards, and on SQLite compared only ASCII letters without regard to
  case** (known for the search from the spec; the two list filters had the
  same defect). All of them now use the predicates of
  `app/services/predicates.py`.
* **F12: the browser copy of 2026-10-10 does not know view items in folders**
  (found while making the parity export). It takes a folder item that
  references a view for a folder: in the synthetic model it counts 6
  sub-folders below "Views" where there are 3, and it lists three folders
  without a label. HLP-7 follows the spec here, not the browser, so its
  folder counts are compared with the export only after leaving those items
  out. The handful of other results checked by hand agree with the rules as
  the spec states them.
* **F13: the browser names the layers differently from the spec** (same
  occasion): lower case, and `implementation` where appendix A says
  `ImplementationMigration`. The API uses the keys of the spec.
* **F14: there is a second specification file, `API_IMPROVEMENTS_2.md`,**
  with two more helpers: HLP-11 (relationship matrix) and HLP-12 (hierarchy
  for landscape maps), both P3. It was found in the browser's folder and is
  now copied into this repository. Both items are in the tracker, for after
  2.0.0 (decision D10).
* **F15: an item can be filed in more than one folder** (found in phase 4).
  The exchange format allows it: only an item's own identifier must be
  unique, and a file may hold several `<organizations>` blocks, which the
  import merges into one tree. The browser remembers the last folder item
  it meets; `…/folder` returns the path of the first, by id. Settled on
  2026-10-11 by `GET …/{elements|relationships|views}/{id}/folders`, which
  returns every path. It is not in the spec.
* **F16: a third parameter was described and not implemented** (found in
  phase 5): `direction` on `GET …/elements/{id}/neighbours`. It is now
  implemented. It was found by the new test that compares the query
  parameters of every operation with `xmi_oas.json`, which closes the gap
  that finding F9 pointed at.

## Open points

Things that are known to be unfinished or unverified, and are not a tracker
item of their own. Remove an entry when it is settled.

| # | Open point | Since | Settled by |
| --- | --- | --- | --- |
| O1 | API-8, requirement 7: a key cannot be limited to certain models. The spec marks it optional. | Phase 1 | The multi-user epic (`EPIC_MULTIUSER.md`, MU-5), with the rest of BL-11 |
| O6 | An error that reaches the catch-all handler (500) is answered outside the CORS middleware, so a browser on another origin cannot read its body. | Phase 1 | Not planned; note only |
| O9 | API-9 asks for a fixture file `Connection_To_Connection.xml`. It was not created: the synthetic model contains the same case (`c-ov-req-flow`, declared before the connection it ends on, and a chain of two), and the acceptance tests use that. | Phase 2 | Settled unless a separate file is wanted |
| O10 | The automated migration tests run on SQLite only. On MariaDB, migration `0004` was verified once by hand on 2026-10-10 (upgrade, downgrade and the full chain, with data). Since 2026-10-24 `runtests.ps1` runs the chain (up, down, up, down) on the MariaDB scratch database each time it is given one; data is not part of that. | Phase 2 | Partly: `runtests.ps1` step 3 |
| O12 | `docs/create_mariadb.sql` is regenerated only when someone runs the generator with a MariaDB URL. The test checks that it names the newest migration, not that its content is current. | Phase 2 | Phase 6, with O10 |
| O13 | The search ignores accents on MariaDB (its default collations do) and not on SQLite: `uct` finds `Účtování` on one and not on the other. Names with non-ASCII letters can also sort differently within one rank. The spec's optional `accents=ignore` parameter, which would make this a choice, is not built. | Phase 3 | Not planned; documented in the README and the OpenAPI description |
| O14 | **Moot since 3.0.0, which removed `/api/v1`.** Was: the list handlers are shared, so what v2 added to them also works under `/api/v1`, although §0.1 says v1 gets no new features: the filters `ids`, `elementId`, `relationshipId`, `name` on relationships, `property` / `propertyValue` / `propertyOp`, `direction` on neighbours, and `include=degree`, `counts=true`. They change no v1 response unless a client asks for them, and hiding them would need a second set of handlers. The changelog lists them. | Phase 3 | Settled |
| O15 | The element, relationship and view lists return complete objects and take no `fields` parameter, although HLP-8's example shows `fields=full`. Summaries by default are a rule of the helpers only. | Phase 3 | Not planned: the lists would change their default shape |
| O17 | `GET …/views/{id}/content` answers a view above the size limit with `422` and the code `UNPROCESSABLE_ENTITY`, not `VALIDATION_ERROR`: the request itself is valid. The spec does not name the code. | Phase 3 | Settled unless the code should be `VALIDATION_ERROR` |
| O21 | `include=degree` is not offered on the helpers that return elements other than the neighbourhood and the subgraph (folder contents, elements of a view, impact). HLP-6 says "the helper responses". | Phase 4 | Not planned; add where a client needs it |
| O22 | The impact CSV orders the rows of one level by name without regard to case. The browser uses the language-aware comparison of JavaScript, so names with non-ASCII letters can come in another order. The rows themselves are equal. | Phase 4 | Not planned |
| O25 | The property index counts in Python and reads every property value of the chosen owner kind (9 ms on the real model). A `GROUP BY` would be cheaper but merges values that differ only in case on MariaDB. | Phase 4 | BL-10, if models with far more values appear |
| O26 | `visibleIds` of the expansion counts has no upper limit; the other id lists stop at 1000. | Phase 4 | BL-10 |
| O27 | **Moot since 3.0.0:** no response carries a `Deprecation` header any more (it marked `/api/v1`, which is gone). | Phase 5 | Settled |
| O28 | The examples in `xmi_oas.json` are regenerated by hand (`docs/generate_openapi_examples.py`). A test checks that every v2 operation has one and compares three of them with live responses; it does not regenerate them all. | Phase 5 | Not planned |
| O29 | No git tag marks the release, and nothing was pushed. | Phase 5 | When you publish it |
| O30 | `sort=ends` orders by name with the database's rules. On MariaDB the collation decides where letters with accents go; on SQLite they come after the ASCII letters. The tests use names where both agree. | 2.1.0 | When a client needs one order on both |
| O20 | The parity export is regenerated by hand, and only where the browser's source and Node.js are present. A change of the browser's rules is not noticed here; the checksums in the file show which version it came from. | Before phase 4 | Not planned |

## Test models

Two models are used, for different purposes.

* **Synthetic model: committed, used by the normal test suite.**
  * Produced by a script, `tests/fixtures/build_synthetic_model.py`, which
    writes `tests/fixtures/Synthetic_Model.xml`. The output is deterministic
    (fixed identifiers, no random values), and the generated file is
    committed, so the suite does not depend on running the script.
  * Small: a few dozen elements. Expected results can be checked by hand.
  * It contains one case for each rule the v2 items rely on:
    * a chain through an `AndJunction` and an `OrJunction`;
    * a relationship that ends on a relationship, and a chain of two;
    * a connection that ends on a connection, declared before its target;
    * views filed in nested folders, and an element filed in no folder;
    * drill-down links from a node and from a connection;
    * an element shown in several views, and one shown in none;
    * elements of every layer of appendix A;
    * names with non-ASCII letters, and names containing `%` and `_`;
    * properties with several values and languages;
    * composition and aggregation for the nesting rules of HLP-2.
  * The expected numbers for each acceptance test are written next to the
    test, with a comment that derives them from the model.
  * The generator is extended when a later item needs a new case. A test
    asserts that the committed XML equals the generator's output.
* **Real model: local only, never committed.**
  * Its path comes from the environment variable `REAL_MODEL_XML`. Tests
    marked `real_model` are skipped when it is not set.
  * It covers what a small model cannot: the response-time targets, and the
    acceptance criteria of the spec that quote its numbers (for example
    API-1, API-10 and HLP-1).
  * Those criteria are therefore verified only on a machine that has the
    file. The tracker notes record the date of the last such run per item.

**Parity with the browser.** The helpers HLP-1 to HLP-7 must return what the
browser computes today. `tests/fixtures/parity/synthetic_parity.json` holds
those results for the synthetic model:

* It is produced by `tests/fixtures/parity/build_parity.py --browser
  <folder>`, which runs the browser's own JavaScript, unchanged, under
  Node.js on a temporary copy. No rule is re-implemented for it.
* It contains a neighbourhood for every element at 1, 2 and 3 hops in each
  direction, with the relationships to draw; an impact analysis for every
  element in both directions at three depths, with its CSV; the expansion
  counts for every element; nesting; folder contents and paths; and cases
  with several seeds and with filters.
* It records the checksums of the browser files it came from and of the
  model. A test fails when the model has changed since.
* The file is committed, so the suite needs neither the browser nor
  Node.js. Nothing confidential is involved. The same export on the real
  model would stay local; it has not been made.

## Order of work, and where it differs from the spec

The spec proposes: endpoints without schema changes, then graph helpers, then
migration `0004`, then the release. This plan moves **migration `0004` to
phase 2**, before the read endpoints and the helpers. The reasons:

* API-5 reports `ref_view_id` items and `revision`. HLP-7 and HLP-2 need views
  in folders. Every helper returns an `ETag` built from `revision`. Built in
  the spec's order, these would be written once without the columns and then
  changed.
* `GET …/views/{id}/content` (API-2) returns `ConnectionRead`. API-9 adds two
  fields to it. Building API-9 first means the new endpoint has its final
  shape from the start.
* The migration and the import changes carry the most risk (two databases,
  data that must be re-imported). Doing them early leaves the rest of the
  work to find their defects.

Phase 1 stays first because every later endpoint uses its paging dependency,
its role check and the `/api/v2` router.

## Phase 1: foundations

No schema change. v1 response shapes do not change.

1. **§0.6: synthetic test model.**
   * The generator and its first version of the model, as described under
     "Test models", with the cases that phases 1–3 need.
   * The `real_model` marker and the `REAL_MODEL_XML` setting in
     `tests/conftest.py` and `pytest.ini`.
   * A request to the browser side for the parity exports, so that they
     exist when phase 4 starts.
2. **§0.1, BL-16: v2 routing.**
   * Mount the existing routers under both `/api/v1` and `/api/v2`.
   * Add `app/routers/v2/` for the endpoints that differ or are new.
   * The two endpoints that differ (connections list, search) keep their v1
     handlers and get separate v2 handlers.
   * Extend the route test to both prefixes (F4).
3. **API-1, §0.2: paging.**
   * `Paging` dependency and `MAX_PAGE_SIZE` in `app/config.py`.
   * Replace the 11 hand-written `limit`/`offset` parameters in
     `app/routers/`.
   * One parametrised test runs the three boundary cases against every list
     route, found by introspection of `app.routes`, so a new list endpoint is
     covered automatically.
4. **API-8, §0.3, BL-11 (part): roles.**
   * `require_role`, `API_KEYS_FILE`, `python -m app.keys hash`,
     `GET /api/v2/auth/me`, constant-time comparison.
   * One test table of route × role, generated from `app.routes`, so a route
     without a role decision fails the suite.
   * Built before the new endpoints so that none of them is added with the
     old dependency.
5. **API-3: CORS.** Settings, middleware, `.env.example`, README security
   note.
6. **API-7: host, port and launcher.** `HOST`/`PORT` settings, `run.bat`,
   `app/__main__.py` with dual-stack loopback. Add `app/__main__.py` and
   `app/keys.py` to the package (`createinstallpackage.ps1` already copies
   `app/`).
7. **§0.4, BL-6: health.** `SELECT 1`, `503` on failure, `apiVersions`.
8. **Test script for both databases** (first part of BL-12): one command
   that runs the suite on SQLite and then on MariaDB.

**Exit:** all v1 tests still pass unchanged apart from the paging default
(decision D3); every route is reachable under both prefixes; the role table
test is complete.

**Result (2026-10-10):** exit reached. All 122 earlier tests pass unchanged;
none of them depended on the old default of 20. Passed on SQLite and on
MariaDB 11.7, including the two tests on the real model.

What phase 1 did beyond its list:

* Every paged query got a fixed order. Four had none, two ordered by
  `sort_order` alone.
* `xmi_oas.json` is kept version-neutral: one description per shared
  endpoint, repeated per version when served. A second copy of every path
  would have had to be maintained by hand.
* The start-up logs a warning while `API_KEY` has its default value.

Left for later phases:

* A read-only operation that uses `POST` (the graph helpers of phase 4) must
  be entered in `_ROLE_OVERRIDES` in `app/auth.py` with the role `reader`.
  `tests/test_roles.py` fails until that is done, because it expects
  `editor` for every `POST`; its `expected_role` needs the same entry.

## Phase 2: migration 0004, import and export

1. **BL-4: import warnings.**
   * The import collects its warnings and returns them.
   * v2 `POST /models/import` returns `{ "model": …, "warnings": […] }`.
   * v1 keeps returning the model alone; the warnings stay in the log there.
     Changing the v1 body would break v1 clients.
   * Done first because API-9 and API-11 add new skip cases.
2. **Migration `0004_v2.py`,** written once, with the rules learned in BL-5
   and BL-18 (explicit CHECK constraints, foreign keys dropped before indexes
   and columns, explicit index drops in SQLite batch mode):
   * `connections.source_connection_id`, `target_connection_id`, new
     `chk_connections_endpoints` (API-9);
   * `organizations.ref_view_id`, the at-most-one CHECK, `CASCADE` on the two
     existing references, orphan leaves deleted first (API-11);
   * `models.revision` (HLP-0);
   * `nodes.text_position`, `text_alignment` only if D2 = option B (API-12).
   * Verified `upgrade → downgrade → upgrade` and `downgrade base` on both
     databases.
3. **API-11, BL-9: views in folders.**
   * ORM, schemas, validation.
   * Organizations are inserted after views pass 1.
   * Export writes view leaves.
   * A fixture with two `<organizations>` blocks settles BL-9 in the same
     change.
4. **API-9, BL-3: connections on connections.**
   * ORM, schemas, validation (self-reference, cycles, same view).
   * Import in passes, export from the connection id map.
   * Fixture `Connection_To_Connection.xml`, with the attaching connection
     declared first.
   * BL-3 is added in the same validation code in `views.py`.
5. **HLP-0: revision.**
   * `bump_revision(db, model_id)` called from every mutating handler, in the
     same transaction.
   * `revision` in `ModelRead`.
   * A test walks all mutating routes and asserts the revision grew.
   * The `ETag` helper is written here; phases 3 and 4 use it.
6. **API-12.** Option A: one row in `docs/xmi_basic_db_description.md` §4 and
   the appendix of `IMPROVEMENTS.md`. Option B: see decision D2.
7. **BL-8, documentation.** Reference SQL scripts and
   `docs/xmi_basic_db_description.md` updated for `0004` (decision D9).

**Exit:** the real model imports with no connection and no view folder item
dropped (11 and 72 today); the round trip is identical for the new fixtures;
migrations verified on both databases.

**Result (2026-10-10):** exit reached.

* The real model imports with no warning at all: its 11 connections that end
  on a connection and its 72 folder items that reference a view are kept.
* The suite passes on SQLite and on MariaDB 11.7.
* Migration `0004` was run on both databases, with data: upgrade, downgrade,
  upgrade again, and the full chain down to an empty database and back.

What phase 2 did beyond its list:

* BL-19, folder documentation (finding F6).
* A test that compares the migrated schema with the ORM's (finding F7).
* Two references that the import used to drop without a trace now give a
  warning: a `conceptRef` and a `viewRef` that resolve to nothing.
* A connection attached to a connection that draws the wrong relationship is
  kept and reported as a warning (API-9, requirement 5).

Where the result differs from the plan:

* BL-8: `alembic upgrade head --sql`, as decision D9 recommended, cannot be
  used. Alembic's SQLite batch mode has no offline form, and two migrations
  read data. The scripts are generated from a migrated database instead,
  which is also closer to what a deployment has.
* API-12 took option A, so nothing was built for it.
* The `ETag` helpers exist and are tested, but no response sends an `ETag`
  yet; the endpoints that the spec names for it come in phases 3 and 4.

## Phase 3: read endpoints

All under `/api/v2`, all `reader` role, all on the shared paging dependency.

1. **API-2:** `ConnectionList` envelope in v2; `GET …/views/{id}/content` with
   two queries and the safety cap `MAX_VIEW_CONTENT_OBJECTS`.
2. **API-4:** `…/elements/{id}/views`, `…/relationships/{id}/views`, and the
   `elementId`/`relationshipId` filters on the views list.
3. **API-10:** `…/views/{id}/links` and `…/view-links`.
4. **HLP-8:** `ids` filter on elements, relationships and views.
5. **API-5:** `…/stats`, with the layer mapping of appendix A in a new module
   `app/services/layers.py` and the test that every `ElementType` maps to
   exactly one layer. API-6 and the helpers reuse the module.
6. **API-6: search v2.**
   * `casefold` function registered on SQLite connections.
   * Escaped `LIKE`, rank by `CASE`, per-kind paging, property predicates
     with `EXISTS`.
   * The property predicates go into a shared module, because HLP-9 uses the
     same ones.
   * The escaping and case-folding fixes are also applied to the v1 handler.

**Exit:** acceptance tests of API-2, API-4, API-5, API-6, API-10 on the
synthetic model; the spec's numbers and response-time targets confirmed on
the real model locally and recorded in the tracker notes.

**Result (2026-10-10):** exit reached.

* Every acceptance criterion of the five items has a test on the synthetic
  model, with the expected values derived by hand next to it.
* The suite passes on SQLite and on MariaDB 11.7, including the eight tests
  on the real model.
* Response times on the real model, SQLite, best of several requests:
  statistics 19 ms, search 27 ms (`q=kafka`) to 55 ms (all fields and all
  kinds), view links 16 ms, the largest view's content 27 ms, the views of an
  element 11 ms. The targets of the spec are 200 ms.

One acceptance number of the spec is not met, and the spec is the one that
is off:

* API-10 expects 75 links on the real model. The file has 76 `<viewRef>`
  tags, on 76 different label nodes, each pointing to an existing view, and
  the API returns 76. No link is lost to the "first `viewRef` only" rule.
  The 75 was probably counted on an earlier export. This settles the open
  point O5.

Where the spec left room, and what was chosen:

* **Search without `q`.** A result group lists the items that pass the
  filters applying to its kind. A group to which no given filter applies is
  empty, so `elementTypes=Goal` does not return every relationship of the
  model.
* **`property` is always a filter.** An item must have the property. With
  `in=properties`, `q` is in addition matched against that property's values
  only. `propertyValue` without `property` is rejected with `422`.
* **`match` without `q`** is `{ "fields": [], "rank": 0 }`.
* **`q` is trimmed** before matching; the response repeats it as sent.
* **The `ETag` of the statistics** is built from the model's revision, as
  HLP-0 describes, not from a hash of the response as API-5 suggests. It is
  cheaper, and the `304` is answered without counting anything.
* **Order of links.** Where a node and a connection would compare equal,
  nodes come first.
* **Views that show a relationship** are found through connections and
  through labels, which needs two queries where the spec's example for
  elements needs one.

What phase 3 did beyond its list:

* `name` filter on the relationships list (finding F9), and the same
  corrections for the `name` filter on elements as for the search (F11).
* The v1 list of a view's connections loads the bendpoints in one query
  instead of one per connection.
* CORS: a page on an allowed origin may send `If-None-Match` and read
  `ETag`.
* The flaky reference-script test of phase 2 is fixed (finding F10).
* `ImportedModel` in `tests/conftest.py`: a fixture that imports a model and
  maps XMI identifiers to ids, for the synthetic and for the real model.

Left for later phases: see the open points O13 to O18.

## Phase 4: graph and query helpers

1. **Graph module `app/services/graph.py`.**
   * The seven shared rules: hops, relationship ends resolved recursively,
     junction pass-through, filters, relationships of a set, chunked `IN`
     lists, breadth-first search in batches.
   * Unit tests on small hand-made fixtures first. Each rule gets a fixture
     that isolates it.
   * Breadth-first search in Python, not `WITH RECURSIVE`: rules 2 and 3 are
     easier to keep identical to the browser that way, and the spec allows
     it.
2. **HLP-1, HLP-5, HLP-7, HLP-2**, in this order. HLP-2 comes after HLP-7
   because its `folderId` and `viewId` inputs use it.
3. **HLP-3, HLP-6, HLP-9.** HLP-3 includes the CSV output.
4. **HLP-4** last.
5. `ETag` and `If-None-Match` on every helper and on API-5.

**Exit:** parity tests against the browser's exports for the synthetic model
(decision D1); on the real model, the numbers of the spec and the 150 ms
target of HLP-1 confirmed locally.

**Result (2026-10-10):** exit reached.

* **Parity.** The graph module gives the browser's result in every exported
  case: 300 neighbourhoods with their relationships, 194 impact analyses
  with level, relationship followed and origin of each element, the
  expansion counts of every element, nesting, folder contents, counts and
  paths, and the property index. Each graph case is checked twice, on the module
  (`tests/test_graph_parity.py`) and through the endpoints.
* **Acceptance on the real model.** The spec's numbers for HLP-1 hold: its
  example element gives 51 elements and 75 relationships at one hop, 109
  and 158 at two.
* **Response times on the real model,** SQLite, best of several requests:
  neighbourhood 21 ms at one hop, 30 ms at two (target 150 ms), 68 ms at
  five (439 elements); impact 33 ms; expansion counts for 109 elements 28
  ms; subgraph of 109 elements with nesting 23 ms; property index 9 ms;
  folder tree with counts 80 ms; 1,000 elements with degree 64 ms.
* The suite passes on SQLite and on MariaDB 11.7, including the ten tests
  on the real model.

How it is built:

* `app/services/graph.py` holds the rules. A `GraphReader` reads the
  relationships of a batch of elements with a fixed number of queries and
  keeps them, so a breadth-first level costs a few queries, not one per
  element; the whole model is never loaded. A test counts the queries.
* Breadth-first search in Python, not `WITH RECURSIVE`, as planned.
* The four helpers that use `POST` are listed as `reader` operations in
  `app/auth.py`, and the role table of `tests/test_roles.py` covers them.

Where the spec left room, and what was chosen:

* **Expansion counts.** `direction` chooses what `total` counts; `out` and
  `in` are always given. Accepted on 2026-10-11.
* **Paths.** `truncated` means that a limit of the server ended the search,
  not that more than `k` paths exist. `from` equal to `to` is rejected with
  `422`. Both accepted on 2026-10-11.
* **Unknown ids** in `seeds`, `start`, `elementIds`, `from` and `to` give
  `404` with the missing ids, as the spec says for seeds. `visibleIds` may
  name anything.
* **Subgraph.** More ids than `MAX_GRAPH_ELEMENTS` in the request are
  rejected with `422`; a set that the server resolves (folder, type, view)
  is cut at the limit and marked `truncated`.
* **Paths.** A step follows the same rule as a hop, except that junctions
  are not passed through: a path names them. Where a relationship ends on a
  relationship, a step leads from its element end to the elements of that
  relationship, not back.
* **Folder contents** are paged per kind, like the search, and an item filed
  twice below a folder is listed once. Asking for the contents of an item
  that is not a folder gives `400`.
* **Elements of a view** are returned in the paged envelope, ordered by
  name.
* **Property filters.** `property` without `propertyValue` means "has the
  property", as in the search. `gt` and `lt` on a text property compare
  text.

What phase 4 did beyond its list:

* `API_IMPROVEMENTS_2.md` copied into the repository, HLP-11 and HLP-12
  entered in the tracker.
* The parity export gained the property index.

Left for later: the open points O21 to O26. O23 (three readings of the spec) was
accepted on 2026-10-11; the README now states them. O24 (the property operations `ne` and
`missing`) was settled on 2026-10-11.

## Phase 5: release 2.0.0

1. **§0.5:** `xmi_oas.json` at `info.version` 2.0.0, v1 paths marked
   `deprecated`, `servers` entry. BL-15: the examples of the spec are copied
   into the OAS.
2. **§0.1:** `Deprecation` and `Link` headers on v1 responses; `Sunset` when
   decision D7 gives a date.
3. README: "Upgrading to v2", the re-import note for API-11, the roles and
   CORS settings, the `localhost` note. A changelog with the two breaking
   differences (API-2, API-6).
4. `IMPROVEMENTS.md` and `API_IMPROVEMENTS.md`: items marked done; the
   install package rebuilt and tested from a clean folder.

**Result (2026-10-11):** release 2.0.0 is complete.

* **Version** 2.0.0 in the service, `/health` and the OpenAPI description.
* **v1 is deprecated, not removed.** Every v1 response, errors included,
  carries `Deprecation: true` and a `Link` to the same resource in v2. The
  OpenAPI description marks the 69 operations of v1 as deprecated and none
  of v2. No `Sunset` date is announced; setting `V1_SUNSET` adds the header
  (decision D7).
* **Examples** (BL-15): 25 operations, every one that v2 adds or changes,
  have a response example, and the four graph helpers with a request body
  have a request example.
* **Documentation:** `CHANGELOG.md`; "Upgrading to v2" in the README, for
  an installation and for a client; status notes at the top of the two
  specification files; BL-15 closed in `IMPROVEMENTS.md`.
* **Install package:** built with `createinstallpackage.ps1` and tried in an
  empty folder exactly as the README describes: virtual environment,
  `pip install`, `alembic upgrade head` on a new SQLite database (all four
  migrations), `python -m app`. Over HTTP it then answered `/health`,
  imported the synthetic model without warnings, served statistics with an
  `ETag` and `304`, search, a neighbourhood, export, `/docs`, a v1 request
  with its deprecation headers, and refused a request without a key.
* The suite passes on SQLite and on MariaDB 11.7, including the ten tests
  on the real model.

Where the result differs from the plan:

* **The examples are generated, not copied from the spec.** The examples in
  the spec are illustrations with invented ids and shortened objects.
  `docs/generate_openapi_examples.py` calls each endpoint on the synthetic
  model and stores the real response.
* **`xmi_oas.json` was rewritten in one uniform layout** by the same
  program. Its content is unchanged apart from the examples (checked by
  comparing the parsed documents), but the diff of the file is large.
* **Three breaking differences, not two.** The changelog also lists the
  import response (`{ model, warnings }`, BL-4), which the spec does not
  count because BL-4 comes from the backlog.
* **The spec files are not marked item by item.** Each has a status note at
  its top that points to this plan, where every item has its status and
  notes. The text of the specification is left as it was written.

What phase 5 did beyond its list:

* A test that compares the query parameters of every operation with the
  description; it found finding F16.
* `direction` on the neighbours of an element (F16).
* O14 settled: the list filters that v2 added stay available in v1.

## Release 2.1.0: what the browser needed

**Scope:** BL-22 to BL-30. The ArchiMate Browser is developed next to the API
since 2026-10-11, and the rule for both is that the API helps the browser
wherever it can: the browser uses the API and keeps workarounds to a
minimum. Its upgrade plan (`../ArchiMateBrowser/PLAN.md`) listed nine gaps;
each became one backlog item here.

**Result (2026-10-11):** done. Additions only: a request that uses none of
them gets the answer of 2.0.0, which the unchanged suite of 2.0.0 confirms.

* **BL-22.** The reader of the graph module evaluates an SQL condition on
  the element together with its type, in the same query, so a property
  filter costs no extra round trip per level.
* **BL-24, BL-25, BL-30.** In one place, the subgraph handler: the set, the
  filters on it, the relationships left out, and the counts of what was
  left out.
* **BL-23, BL-29.** On the shared relationship list. `ends` is a side table
  of summaries, not a field of every item, so the items stay what they were.
* **BL-26, BL-27, BL-28.** One parameter each on existing endpoints.

Where it differs from what the browser's plan asked for:

* **GAP-3 asked for `elementTypes` and `layers` as ways to name the set.**
  They are filters here, as in the other helpers, and the set is named by
  one `layer` (or one `elementType`, as before). A request for several
  layers at once has no use in the browser.
* **A subgraph of a relationship type was not on the list.** It was found
  when the browser's diagram kinds were compared with the request: the
  diagrams "all relationships of a type" and "connected to relationships"
  had no counterpart. `relationshipType` and `onRelationships` are those.
* **With several values of a property, the browser compared one value,** the
  one in the preferred language; the API compares all of them, as its lists
  do: `eq` holds when one value equals. The browser adopts the API's rule.
* **`filtered.relationships` counts every relationship among the returned
  elements that is not returned,** also those that `excludeRelationshipIds`
  or the naming of the set left out, because that is the number the browser
  shows.

Left open: O30 below.

## Release 2.2.0: one request per diagram

**Scope:** BL-31 and BL-32. **Result (2026-10-11):** done; additions only.

* **BL-31.** The browser draws a neighbourhood or an impact analysis with
  nested boxes when the user asks for it. `nesting` existed in the subgraph
  request only, so those two diagrams needed a second request, and for an
  impact the browser also had to work out which of the relationships walked
  along have both ends in the result. Now all three helpers answer what to
  draw and what to nest. The nesting of a neighbourhood is, by a test, the
  nesting a subgraph request gives for the same elements.
* **BL-32.** One more parameter on the content of a view.

## Release 2.3.0: replacing a model

**Scope:** BL-33. **Result (2026-10-14):** done; additions only.

* **Design.** Of the options considered, the simplest: delete the model's
  content and import the file in one transaction (option A), not an update
  in place that keeps the ids of unchanged concepts (option B). The model
  row is deleted and inserted again under its id, so the existing
  `ON DELETE CASCADE` does the deleting, as for `DELETE /models/{id}`. The
  model is looked up by the file's `xmiIdentifier` with `SELECT … FOR
  UPDATE`, so two replaces of one model run one after the other on MariaDB.
* **All or nothing.** The file is parsed and validated before anything is
  deleted; a failure after the delete rolls the transaction back. A test
  breaks the import after the delete on purpose and checks that the old
  version is still there, with its ids.
* **Ids.** The model keeps its id. Everything inside is inserted anew: on
  MariaDB it gets new ids, on SQLite the same numbers may come back. The
  documentation says ids *may* change.
* **Revision.** The old revision + 1, never 0 again, so that an `ETag` of
  the old version cannot match the new one.
* **Script.** `archimateapi.bat update model.xml`.
* On the real model, replacing it with the same file takes
  a few seconds and reports nothing added or removed.

## Release 2.4.0: a dry run of an import

**Scope:** BL-34. **Result (2026-10-14):** done; additions only.

* The import runs as it would, then the transaction is rolled back instead
  of committed. The answer is built before the rollback, from a model
  object that is not in the session: the id of the model it would replace
  (null for a new one) and the revision it would get.
* `ImportResult.model` became `ImportedModel`: the `Model`, with an `id`
  that may be null, in a dry run only. Every import answer has `dryRun`.
* With `expectedRevision = model.revision - 1` of the dry run, the replace
  that follows replaces exactly the version shown; a test checks that the
  replace then answers what the dry run said.
* `archimateapi.bat check model.xml`.

## Release 2.5.0: ids by XMI identifier

**Scope:** BL-35. **Result (2026-10-14):** done; additions only.

* `POST …/models/{id}/resolve`: one request for identifiers of every kind,
  since a link of the browser mixes elements, relationships, views and
  folders. Looked up per kind in chunks of 500, elements first; the first
  match wins. Reader role, `ETag` like the graph helpers.
* Folders exported by Archi have no XMI identifier (none of the 161 of the
  real model has one), so they resolve only when they were given one.
* A test replaces the synthetic model and checks that the identifiers give
  the new ids.

## Release 2.6.0: folders by path

**Scope:** BL-40. **Result (2026-10-14):** done; additions only.

* `folderPaths` in the request of `resolve`: one query reads the model's
  folders (id, parent, label, in document order); each path is walked from
  the top. Sibling folders with the same label: the first.
* `xmiIdentifiers` became optional; a request needs one of the two lists.
  `folderPaths` appears in the answer only when it was asked for, so the
  answers of 2.5.0 requests are unchanged.
* On the real model every folder path gives its folder.

## Release 2.7.0: lines without ends

**Scope:** BL-41. **Result (2026-10-15):** done; additions only.

* A v2 handler replaces the shared export handler: the same file, plus
  `X-Open-Lines` and `omitOpenLines`. Omitting a line also omits, repeatedly,
  the connections that end on an omitted connection, so no reference
  dangles. `GET …/export/check` reads the model's connections in one query.
* Checked with Archi 5.9's command line: the default export of a model with
  a free line fails to import, the one with `omitOpenLines=true` imports.

## Release 2.8.0: Archi files and linked models

**Scope:** BL-42. **Result (2026-10-15):** done; additions only, and one
migration (`0005`, table `model_links`).

* `app/services/archi_cli.py` runs Archi's command line, one conversion at a
  time; `app/services/model_links.py` links, updates and schedules.
* An update is a replacing import (BL-33) of the converted file. The import
  carries the link across the delete and insert of the model row, and
  refuses a replacing upload of a linked model.
* Read-only is enforced in `authorize`: a change under `/models/{model_id}`
  to a linked model is refused, except deleting it and the link operations.
* The scheduler is a daemon thread started with the app; it claims a due
  link by its last check time, so two processes do not update one model at
  once.
* Tests use a stand-in for Archi; three run the real one when it is
  installed. Checked by hand: a 1-minute interval was picked up by the
  thread, the CLI's `link`, `refresh`, `export x.archimate`.

## Release 3.0.0: /api/v1 removed

**Scope:** BL-46. **Result (2026-10-17):** done; no migration. A major
version, because a v1 client stops working.

* `app/main.py` includes every router under `/api/v2` only; the v1 import,
  export, search and list of connections, which v2 had replaced, are
  deleted, and so are the deprecation middleware, `V1_SUNSET` and
  `app/openapi.py`.
* Tests: the URLs moved to `/api/v2`; the tests of v1's own answers and of
  the two versions side by side are deleted (`tests/test_search.py`, the
  deprecation tests, and single tests in nine other modules).

## Release 2.10.0: models that share an XMI identifier

**Scope:** BL-45 (and BL-37). **Result (2026-10-16):** done; one migration
(`0007`: the unique constraint on `models.xmi_identifier` becomes an index)
and three optional parameters (`asNew`, `modelId` on the import, `asNew` on
`POST /models/linked`).

* The MariaDB reference script was edited by hand for 0007 (no scratch
  database could be created); the migration itself was run on SQLite only.

## Release 2.9.0: ETags per model, nesting inside given types

**Scope:** BL-43, BL-44. **Result (2026-10-16):** done; one migration
(`0006`, `models.etag_salt`) and one optional request field.

* BL-43: see `IMPROVEMENTS.md`.
* BL-44: `graph.nesting` takes `container_types`; a nesting relationship is
  a candidate only when its source has one of those types.

## Phase 6: after 2.0.0

Not needed for the release. In suggested order:

0. **BL-20, BL-21 (done, 3.5.0):** BL-20 fixed; BL-21 turned out to need
   no change, and has tests now.
1. **BL-2 (done, 3.5.0):** value ranges in the create and update schemas.
   The CHECK constraints were left out (`IMPROVEMENTS.md`, BL-2).
2. **BL-10:** upload size limit, load test of the tree endpoints.
3. **BL-12:** structured logging, request ids, a CI service. `runtests.ps1`
   is the local stand-in since 2026-10-24: lint, both databases, the
   MariaDB migrations, the clients' suites.
4. **BL-11 (rest):** rate limiting; per-key model scope if wanted.
5. **BL-14:** only if search misses its target on larger models.
6. **HLP-10, HLP-11, HLP-12 (done, 3.6.0), BL-13, BL-7.** The reports run
   in 40 to 150 ms on the real model; reading the graph a step at a time for
   all start elements together (not one element at a time) took them from
   up to 1.9 s to that.

## Decisions needed before or during the work

| # | Question | Recommendation | Needed by |
| --- | --- | --- | --- |
| D1 | **Decided 2026-10-10:** tests use a committed synthetic model plus the real model kept local (see "Test models"). The browser's results for the synthetic model are exported by running its code under Node.js (`build_parity.py`). | – | Phase 4 |
| D2 | **Decided 2026-10-10, as recommended:** API-12 takes option A, not implemented. | Documented in `docs/xmi_basic_db_description.md` §4 and the appendix of `IMPROVEMENTS.md`. | Phase 2 |
| D3 | **Decided 2026-10-10, as recommended:** the default `limit` is 100 in v1 as well. | A v1 client that relies on 20 items per page without sending `limit` sees larger pages; the README says so. | Phase 1 |
| D4 | **Decided 2026-10-10, as recommended:** migration `0004` was built in phase 2. | – | Phase 2 |
| D5 | **Decided 2026-10-10, as recommended:** the search takes its paging from a second dependency built by the same factory, with a default of 50. | The maximum still comes from `MAX_PAGE_SIZE`; `tests/test_paging.py` covers the route like every other list. | Phase 3 |
| D6 | **Decided 2026-10-10, as recommended:** the role is derived from the HTTP method, with the exceptions listed in `_ROLE_OVERRIDES`. | One place, and a new route cannot be added without a role. | Phase 1 |
| D7 | **Taken as recommended before phase 5 and not objected to (2026-10-11):** no end date for v1 is announced with 2.0.0. `Deprecation` and `Link` are sent; `Sunset` is sent once `V1_SUNSET` is set. | The date is yours to choose; nothing else changes when you set it. | Phase 5 |
| D8 | Never decided explicitly. HLP-10 stayed in phase 6, as recommended, and 2.0.0 was released without it. | – | Phase 4 |
| D9 | **Decided 2026-10-10:** the reference SQL scripts are generated, by `docs/generate_reference_sql.py` from a migrated database. | The recommended `alembic upgrade head --sql` does not work for SQLite; see the result of phase 2. | Phase 2 |
| D10 | **Decided 2026-10-10:** HLP-11 and HLP-12 come after 2.0.0. `API_IMPROVEMENTS_2.md` is copied into this repository. | – | Phase 4 |

## Risks

* **Parity with the browser.** The export covers the synthetic model. A rule
  that shows only in a case the model does not contain is not tested; the
  generator of the model is extended when such a case is found.
* **Two test models.** The acceptance numbers of the spec are checked only
  where the real model is present. A defect that shows only at that size or
  in that data is not caught by the committed suite.
* **Migration `0004` on existing databases.** It deletes orphan organization
  leaves and changes two foreign keys to `CASCADE`. A database backup before
  the upgrade belongs in the release notes.
* **Re-import (API-11).** View folders of models already imported cannot be
  recovered by the migration. Ids of all rows change on re-import; clients
  that store database ids must be told.
* **SQLite `casefold` function (API-6).** It is registered per connection. A
  connection opened outside `app/database.py`, such as a script, does not
  have it, and a query using it then fails.
* **Size of the change.** About 30 open items. The phases are ordered so that
  the work can stop after any of them with a consistent, releasable state;
  phases 1 and 2 alone already fix the data loss of F2.
