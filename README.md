# ArchiMate API

*Formerly ArchiMate XMI API (folder `ArchimateXMIAPI`, launcher
`archimatexmiapi.bat`), renamed on 2026-10-19. `deploy` updates an
installation made under the old name; see [Upgrading](#upgrading).*

A FastAPI REST API for managing ArchiMate 3 models — elements, relationships,
properties, organization folders, model metadata, and diagram views (nodes,
connections, bendpoints) — stored in a relational database (SQLite or
MariaDB), with full import from and export to the ArchiMate 3 Open Exchange
Format (XMI).

For the format itself and the database design rationale, see the vendored
docs:

| Doc | Covers |
| --- | --- |
| [`docs/xmi-basic-description.md`](docs/xmi-basic-description.md) | The XMI exchange format, element/relationship type reference, XSD notes |
| [`docs/xmi_basic_db_description.md`](docs/xmi_basic_db_description.md) | Relational schema design, table-by-table rationale, known simplifications |
| [`docs/create_mariadb.sql`](docs/create_mariadb.sql) / [`docs/create_sqlite.sql`](docs/create_sqlite.sql) | The schema of a deployed database, generated from the Alembic migrations; for reading only |
| [`xmi_oas.json`](xmi_oas.json) | OpenAPI 3.1 specification for this API — **served live** at `/openapi.json`, and therefore also powers `/docs` and `/redoc` (see OpenAPI Specification section below) |
| [`CHANGELOG.md`](CHANGELOG.md) | What changed in each release |
| [`ACCESS_RIGHTS.md`](ACCESS_RIGHTS.md) | Keys, the key file, roles and what each may do, in the API, the Browser and the MCP server: a guide with recipes |
| [`RECIPE_SCRIPTS.md`](RECIPE_SCRIPTS.md) | Recipe scripts: the language that makes the recipes of many diagrams at once (3.24.0), kept scripts and a recipe edited as a script (3.25.0) |

The working documents of the project are in its source folder only, not in
the [install package](#creating-an-install-package):

| Doc | Covers |
| --- | --- |
| [`IMPROVEMENTS.md`](IMPROVEMENTS.md) | Known limitations, validation gaps, and suggested next steps |
| [`API_IMPROVEMENTS.md`](API_IMPROVEMENTS.md) | Specification of API v2 (done in 2.0.0 to 3.6.0; kept as written) |
| [`API_IMPROVEMENTS_2.md`](API_IMPROVEMENTS_2.md) | Supplement to it: two report helpers (HLP-11, HLP-12), done in 3.6.0 |
| [`PLAN.md`](PLAN.md) | Order of work for v2 and the backlog, with the status of every item |
| [`EPIC_MULTIUSER.md`](EPIC_MULTIUSER.md) | The multi-user epic across the three tools; its stages' decisions in [`EPIC_STAGE1_DECISIONS.md`](EPIC_STAGE1_DECISIONS.md), [`EPIC_STAGE2_DECISIONS.md`](EPIC_STAGE2_DECISIONS.md) and [`EPIC_STAGE3_DECISIONS.md`](EPIC_STAGE3_DECISIONS.md) |
| [`CREATED_VIEWS.md`](CREATED_VIEWS.md) | Design of created views (BL-56, 3.15.0), with the Browser's and the MCP server's part |
| [`BROWSER_EDITING.md`](BROWSER_EDITING.md) | Design of editing in the Browser and where a model is mastered (BL-57, BL-58, 3.16.0) |
| [`skills/`](skills/README.md) | Skills for Claude that know this API: [`archimate-db-sql`](skills/archimate-db-sql/SKILL.md) writes SQL queries straight against the database for exports and reports. Kept in step with the schema by `tests/test_sql_skill.py` |

The two clients of the API are projects of their own, in the folders next to
this one: the [ArchiMate Browser](../ArchiMateBrowser/README.md) (a web page
that shows and edits the models) and the [ArchiMate MCP
server](../ArchiMateMCP/README.md) (for AI assistants such as Claude). They
use nothing but `/api/v2`; how keys and roles work across all three is in
[`ACCESS_RIGHTS.md`](ACCESS_RIGHTS.md).

This project is fully self-contained under `ArchiMateAPI/` — nothing
outside this folder is required to install, run, or develop it. See
[Creating an install package](#creating-an-install-package) below for how to
produce a distributable copy.

---

## OpenAPI Specification

`GET /openapi.json` serves [`xmi_oas.json`](xmi_oas.json) — the
hand-maintained spec for this API, not FastAPI's auto-generated schema. It
has richer descriptions/examples than route docstrings alone produce, and is
kept in exact sync with the live routes by hand. Since Swagger UI and ReDoc
both fetch `/openapi.json`, **`/docs` and `/redoc` render this file too** —
there's a single source of truth, and it's live at the app's own URL, not a
static file you have to go find separately.

Every path is written in the file as it is served, under `/api/v2`
(`/api/v2/models/{modelId}`), and `/health`.

If `xmi_oas.json` is ever missing or fails to parse, `app/main.py` falls
back to FastAPI's auto-generated schema (logging a warning) so the app still
starts and `/docs` still works, just with less detail.

The description has an example for every endpoint beyond plain CRUD: import,
search, statistics, the helpers, linked models and the like.
They are not written by hand: `python docs/generate_openapi_examples.py`
calls each endpoint on the synthetic test model and stores what came back.
The same program writes the file in one uniform layout, so run it after a
hand edit as well.

When you add or change an endpoint: update `xmi_oas.json` in the same change.
`tests/test_openapi.py::test_openapi_paths_match_live_routes` compares every
route FastAPI actually serves under `/api/v2` and `/health`
against the served spec (path-parameter *names* may differ, e.g. `{model_id}`
vs `{modelId}`, but the shape and HTTP method must match) — a forgotten
update fails the test suite rather than silently drifting.
`tests/test_release.py` does the same for the query parameters of every
operation, and `tests/test_paging.py` for `limit` and `offset` in particular.

---

## Quick start

```bash
cd ArchiMateAPI
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS/Linux

pip install -r requirements.txt

copy .env.example .env          # Windows — cp on macOS/Linux
# edit .env: set API_KEY to something real before exposing this beyond localhost

alembic upgrade head             # creates archimate.db (SQLite) with the full schema

python -m app                    # normal run
archimateapi.bat run          # development run with auto-reload (Windows)
```

Open **http://127.0.0.1:8000/docs** for interactive Swagger UI, or
**http://127.0.0.1:8000/redoc** for ReDoc.

Every request (except `GET /health`, `/docs`, `/redoc`, `/openapi.json`)
requires an `X-API-Key` header with a configured key (see
[API keys and roles](#api-keys-and-roles), and the guide
[ACCESS_RIGHTS.md](ACCESS_RIGHTS.md)).

```bash
curl -H "X-API-Key: your-key-here" http://127.0.0.1:8000/api/v2/models
```

---

## Command-line script (Windows)

`archimateapi.bat` installs and starts the API and imports and exports
models from the command line. It may sit in the project folder or in the
folder that holds `ArchiMateAPI\`.

| Command | Does |
| --- | --- |
| `archimateapi.bat install` | Creates `.venv`, installs `requirements.txt`, creates `.env` from `.env.example` and opens it in Notepad (an existing `.env` is kept), runs the migrations, then starts the API |
| `archimateapi.bat deploy C:\Apps\ArchiMateAPI [start]` | From an unzipped install package: installs into that folder, or updates the installation there. See [Installing and updating with deploy](#installing-and-updating-with-deploy) |
| `archimateapi.bat migrate` | `alembic upgrade head`, e.g. after installing a new version |
| `archimateapi.bat start` | Normal run: `python -m app` |
| `archimateapi.bat run` | Development run with auto-reload |
| `archimateapi.bat import model.xml` | Imports a model and prints the answer (the new model and the import report) |
| `archimateapi.bat import model.xml new` | Imports a [copy](#models-that-share-an-identifier) of a model that is there already |
| `archimateapi.bat update model.xml [id]` | Replaces the model with the file's `xmiIdentifier` by the file, in one step (see [Replacing a model](#replacing-a-model-with-a-new-version)); imports it when there is none. `id`: which model, when several have the identifier |
| `archimateapi.bat check model.xml [id]` | What `update` would do (a [dry run](#a-dry-run-first)); stores nothing |
| `archimateapi.bat export model.xml [id]` | Exports a model; `id` defaults to 1. Warns when the file has [lines without ends](#lines-without-ends) |
| `archimateapi.bat export model.xml [id] omit-open-lines` | Exports a model without its lines without ends, which Archi refuses |
| `archimateapi.bat models` | Lists the models |
| `archimateapi.bat link model.archimate [minutes]` | Imports an `.archimate` or `.xml` file on the server and [links](#archi-files-and-linked-models) the model to it; updates it every `[minutes]` |
| `archimateapi.bat refresh id [force]` | Updates a linked model from its file now |
| `archimateapi.bat unlink id` | Unlinks a model; it can be changed again |
| `archimateapi.bat keys ...` | Users and their keys in the database (3.11.0): `users`, `add-user`, `add-key`, `rotate`, `revoke`, `disable`, `enable`, `set-role`, `import`; works with the API stopped |

`import`, `update` and `check` also take `.archimate` files, and `export`
writes one when the file name ends with `.archimate`; Archi converts them
on the server (see [Archi files and linked models](#archi-files-and-linked-models)).

`start`, `run` and `migrate` use `.venv` when there is one, else the Python
on the PATH if it has the packages. `HOST` and `PORT` come from the
environment, else from `.env`, else `127.0.0.1:8000`. `import`, `export` and
`models` (and `update`, `check`) call `/api/v2` on a running API, with the key `ARCHI_API_KEY`, else
`API_KEY` of `.env`, at `ARCHI_API_URL`, else `http://HOST:PORT`. They exit
with 1 when the request fails.

## Configuration

Settings are read from environment variables / `.env` (see `app/config.py`):

| Variable | Default | Purpose |
| --- | --- | --- |
| `DB_URL` | `sqlite:///./archimate.db` | SQLAlchemy connection URL. For MariaDB: `mysql+mysqldb://user:password@localhost:3306/archimate?charset=utf8mb4` (the C driver `mysqlclient`, installed with the API on Windows; about 40 % faster under load, 3.18.0), or `mysql+pymysql://…` (pure Python, no client library needed) |
| `API_KEY` | `change-me-before-use` | The admin key (name `default`). The service logs a warning at start-up while it still has the default value |
| `API_KEYS_FILE` | empty | Optional JSON file with further keys and their roles; see [API keys and roles](#api-keys-and-roles) |
| `XSD_DIR` | `./xsd` | Directory containing `archimate3_Diagram.xsd`, `dc.xsd` and `xml.xsd` (bundled in `ArchiMateAPI/xsd/`), used to XSD-validate imports. The schema is built without network access: the W3C `xml.xsd` that the ArchiMate and Dublin Core schemas import from w3.org is read from this folder, and no other remote schema is fetched (if one is missing, validation is disabled with a warning in the log). Set to an empty string to disable validation entirely |
| `HOST` | `127.0.0.1` | Address `python -m app` listens on; see [Host and port](#host-and-port) |
| `PORT` | `8000` | Port for `python -m app` |
| `CORS_ORIGINS` | empty (CORS off) | Comma-separated origins that browsers may call the API from; see [CORS](#cors) |
| `CORS_MAX_AGE` | `600` | Seconds a browser may cache a preflight answer |
| `MAX_PAGE_SIZE` | `1000` | Largest `limit` a list endpoint accepts |
| `MAX_GRAPH_ELEMENTS` | `5000` | Most elements a graph helper returns; see [Graph helpers](#graph-helpers) |
| `RELATIONSHIP_RULES` | `strict-writes` | A relationship ArchiMate does not allow: `strict` refuses it everywhere, `strict-writes` on create and update (an import keeps it, with a warning), `lenient` nowhere (with a warning); see [Allowed relationships](#reports) |
| `ARCHI_PATH` | empty | Archi's executable, which converts `.archimate` files. Empty: `C:\Program Files\Archi\Archi.exe` when it is there; see [Archi files and linked models](#archi-files-and-linked-models) |
| `ARCHI_TIMEOUT` | `300` | Seconds one conversion by Archi may take |
| `LINKED_FILES_DIRS` | empty (linking off) | Folders, separated by `;`, whose `.archimate` and `.xml` files models may be linked to |
| `LINK_SCHEDULER` | `true` | Whether linked models with an interval are updated by the API on their own |
| `LINK_CHECK_SECONDS` | `60` | How often the API looks for a linked model that is due |
| `MAX_VIEW_CONTENT_OBJECTS` | `20000` | Largest view (nodes plus connections) that `GET …/views/{id}/content` returns; see [A view in one request](#a-view-in-one-request) |

### API keys and roles

A key has one of three roles. Each role includes the ones before it.

| Role | May call |
| --- | --- |
| `reader` | Every `GET`, including export and search, and the four graph helpers that use `POST` only to carry a list of ids |
| `editor` | Also `POST`, `PUT` and `DELETE` on the content of a model: elements, relationships, property definitions and values, metadata, organizations, views, nodes, connections |
| `admin` | Also the operations on a model as a whole: `POST /models`, `POST /models/import`, `PUT /models/{id}`, `DELETE /models/{id}`, and linking models to files: `POST /models/linked`, `PUT` and `DELETE /models/{id}/link`. An editor may update a linked model from its file (`POST /models/{id}/link/update`) |

A request without a valid key gets `401`. A request with a valid key whose
role is too low gets `403`, with a message that names the key and the role
needed.

`API_KEY` is always an `admin` key, so a deployment that sets nothing else
behaves as before. To add keys, list them in a JSON file and point
`API_KEYS_FILE` at it:

```json
[
  { "name": "archimate-browser", "role": "reader", "sha256": "9f2c...e1" },
  { "name": "ci-import",        "role": "admin",  "sha256": "41aa...07" }
]
```

The file holds the SHA-256 digest of each key (64 hexadecimal digits), never
the key. Print the digest of a key with:

```bash
python -m app.keys hash          # asks for the key
```

The file is read at start-up; restart the service after changing it. A file
that is missing or malformed stops the start-up with a message that names
the entry at fault. `GET /api/v2/auth/me` tells a client the name, role and
permissions of the key it is using, and whether the API requires a version
with every change (`requireIfMatch`, 3.21.0).

**Users and keys in the database** (3.11.0, MU-1). Next to `API_KEY` and
the key file, the API keeps users (a name, a display name, a role) and their
keys (a label, an optional expiry date, the time last used, a revocation
time) in its database. They are read at every request, so a revoked or
expired key, or the key of a disabled user, is refused at once, with the
reason. Admins manage them with `/api/v2/admin/users` and
`/api/v2/admin/keys`, or on the server:

```bash
archimateapi.bat keys add-user jnovak editor Jana Novak
archimateapi.bat keys add-key jnovak Browser 2027-10-31   # prints the key, once
archimateapi.bat keys users
archimateapi.bat keys rotate jnovak Browser               # a new key; then revoke the old one
archimateapi.bat keys revoke 7
archimateapi.bat keys import                              # API_KEYS_FILE's entries as users
```

See [ACCESS_RIGHTS.md](ACCESS_RIGHTS.md) for the whole picture.

Where the role of an operation is decided: `app/auth.py`. Reading needs
`reader` and changing needs `editor`, by HTTP method; the exceptions are
listed in `_ROLE_OVERRIDES`. `tests/test_roles.py` calls every operation with
every role, so an operation cannot be added without a decision.

### CORS

Off by default. Set `CORS_ORIGINS` to let pages served from other origins
call the API directly, for example
`CORS_ORIGINS=http://127.0.0.1:8090,http://localhost:8090`. Preflight
requests need no API key. Cookies are not used, so `*` is a valid value.
A page may send `If-None-Match` and read the `ETag` of a response (see
[Model revision](#model-revision)).

CORS does not protect a key: any page that knows a key can use it. Give
browser clients a `reader` key, and use `*` only with reader keys.

### Host and port

Use `http://127.0.0.1:8000` rather than `http://localhost:8000` on Windows
unless the service was started with `python -m app`. There, `localhost`
resolves to `::1` (IPv6) first. A server that listens on IPv4 only does not
answer on `::1`, and the client waits about 2 seconds before it falls back,
on every request. Measured on this project: 2.03 s per request through
`localhost` against 0.01 s through `127.0.0.1`.

* `python -m app` listens on both `127.0.0.1` and `::1` when `HOST` is a
  loopback address, so both spellings are fast. With any other `HOST` (for
  example `0.0.0.0`) it binds that address only. If IPv6 is switched off, it
  logs a warning and continues with IPv4.
* `archimateapi.bat run` starts uvicorn with auto-reload on IPv4 only,
  for development. It takes `HOST` and `PORT` from the environment of the
  command prompt, else from `.env`.

---

## Database

Two supported targets, selected via `DB_URL`:

- **SQLite** (default) — zero setup, single file, good for development and
  small deployments. It runs in WAL mode with a busy timeout of 10 s (3.9.0),
  so that readers do not block a writer and two writers wait for each other.
  While the API runs, the database has two companion files
  (`archimate.db-wal`, `archimate.db-shm`); stop the API before copying the
  database by hand (`deploy.ps1` does it for its backup).
- **MariaDB** — verified end-to-end against a real MariaDB 11.7 instance
  (see `IMPROVEMENTS.md` BL-5, and BL-53 for 3.11 to 3.13): the migrations
  apply and roll back cleanly, and the full `pytest` suite passes unmodified
  against it. A request that may write locks its model's row first (3.13.2),
  so the writers of a model take turns, as SQLite's write lock makes them;
  the load test of 10 readers and 5 writers runs without errors on both
  (`EPIC_STAGE2_DECISIONS.md`, *Measured*). `docs/create_mariadb.sql`
  and `docs/create_sqlite.sql` show the resulting schema. They are generated
  from the migrations by `docs/generate_reference_sql.py` and are for reading
  only; the Alembic migration chain below is what creates and changes a
  database.

### Migrations

```bash
alembic upgrade head        # apply all migrations
alembic downgrade -1        # roll back one migration
alembic current             # show the currently-applied revision
```

| Revision | Adds |
| --- | --- |
| `0001` | Initial schema: `models`, `elements`, `relationships`, `property_definitions`, `properties`, `organizations` |
| `0002` | `model_metadata`, `views`, `nodes`, `connections`, `bendpoints`; extends `properties` with `view_id` + `lang`; makes `elements.name` nullable |
| `0003` | `relationships.source_id`/`target_id` (element-only) replaced with nullable `source_element_id`/`source_relationship_id` and `target_element_id`/`target_relationship_id` pairs, so a relationship's source/target can be another relationship |
| `0004` | For API v2. `connections`: `source_connection_id` / `target_connection_id`, so a connection can end on another connection. `organizations`: `ref_view_id` (views in folders), `documentation`, at most one reference per row, and a leaf is deleted with what it references. `models`: `revision` counter |
| `0005` | `model_links`: a model's link to an `.archimate` file (2.8.0; `.xml` files since 3.1.0; see [Archi files and linked models](#archi-files-and-linked-models)) |
| `0006` | `models.etag_salt`: a random value per model, part of its ETags, so a model created under the id of a deleted one does not get that model's ETags (BL-43) |
| `0007` | `models.xmi_identifier` is no longer unique, only indexed: models may share it (BL-45, see [Models that share an identifier](#models-that-share-an-identifier)). The downgrade refuses while they do |
| `0011` | `views.origin` (`source`, `created`), `based_on`, `lost`, `created_by`, `created_at`, `content_revision`: [created views](#created-views) (BL-56, 3.15.0). Every view there is becomes a source view |
| `0012` | `views.recipe`: a created view that is a recipe, the parameters of a Browser link to a generated diagram instead of a drawing ([created views](#created-views), 3.22.0) |
| `0013` | `views.script`, `views.script_key`: a recipe made by a recipe script, and which of its diagrams it is ([recipe scripts](#recipe-scripts), 3.24.0) |
| `0014` | `recipe_scripts`: the text of each recipe script as last run, per model ([recipe scripts](#recipe-scripts), 3.25.0) |
| `0015` | `recipe_scripts.live`: a script kept as a live template ([recipe scripts](#recipe-scripts), 3.26.0) |

**Upgrading an existing database to `0004`:**

* Back the database up first. The migration deletes folder rows that have
  neither a label nor a reference nor children: rows left behind when an
  element or relationship that a folder item referenced was deleted.
* **Import your models again** to get views into their folders and
  connections that end on connections. Until `0004` the import dropped both,
  and a migration cannot bring back what was never stored. A re-imported
  model gets new database ids for every row.

Never hand-edit the SQLite/MariaDB file directly — always go through Alembic
so the migration history stays authoritative.

---

## Architecture

```
ArchiMateAPI/
├── app/
│   ├── main.py              # FastAPI app, exception handlers, CORS, health, router registration
│   ├── __main__.py          # `python -m app`: launcher, listens on 127.0.0.1 and ::1
│   ├── config.py            # Settings (pydantic-settings, reads .env)
│   ├── version.py           # Service version and the API versions served
│   ├── database.py           # SQLAlchemy engine/session, get_db() dependency
│   ├── auth.py               # API keys, roles, the authorize dependency
│   ├── keys.py               # `python -m app.keys hash`: digest of a key for API_KEYS_FILE
│   ├── models/                # SQLAlchemy ORM models (one file per table)
│   ├── schemas/                # Pydantic request/response schemas
│   ├── routers/                 # CRUD route handlers, one file per resource group (all under /api/v2)
│   │   └── v2/                  # What v2 added: import/export, search, statistics, helpers, linked models, /auth/me
│   └── services/
│       ├── xmi_import.py       # XMI file -> DB (single transaction)
│       ├── xmi_export.py       # DB -> XMI file
│       ├── layers.py           # The ArchiMate layer of every element type
│       ├── predicates.py       # Text matching and property filters as SQL conditions
│       ├── graph.py            # Neighbourhood, impact, paths, nesting: the rules of the graph helpers
│       ├── folders.py          # Folder contents, counts and paths; the elements of a view
│       ├── summaries.py        # Elements and relationships as summaries, read in batches
│       ├── archi_cli.py        # .archimate <-> exchange format, by Archi's command line
│       └── model_links.py      # Linked models: link, update from the file, the scheduler
├── alembic/                   # Migration scripts (see Database section above)
├── xsd/                        # Open Group ArchiMate + Dublin Core + W3C xml.xsd, used to
│                                # validate imports (see Configuration: XSD_DIR)
├── docs/                        # Format and DB-design docs (see table above), the generated
│                                # reference SQL, and the scripts that generate it and the
│                                # examples of xmi_oas.json (not in the install package)
├── tests/                      # pytest suite (see Testing section below)
│   └── fixtures/                # Exchange files used by the tests (and the synthetic model as an
│                                # .archimate file), and build_synthetic_model.py, which generates them
├── xmi_oas.json                 # Hand-maintained OpenAPI spec, served at /openapi.json
├── requirements.txt
├── requirements-dev.txt         # + pytest/httpx, for running the test suite
├── .env.example
├── archimateapi.bat          # Windows script: install, migrate, start, run, import, update, check,
│                                # export, models, link, refresh, unlink
├── runtests.ps1                 # Runs the test suite on SQLite and on MariaDB
├── createinstallpackage.ps1     # Builds a distributable install package (see below)
├── README.md, CHANGELOG.md
└── IMPROVEMENTS.md, API_IMPROVEMENTS*.md, PLAN.md  # working documents (not in the install package)
```

### Resource hierarchy

```
Model
 ├─ Elements                 (+ Properties)
 ├─ Relationships            (+ Properties)      source/target reference Elements
 ├─ PropertyDefinitions
 ├─ Properties               (model-level)
 ├─ Organizations            (folder tree, references Elements/Relationships/Views)
 ├─ ModelMetadata            (<metadata> blocks, e.g. Dublin Core)
 ├─ Link                     (optional: the .archimate or .xml file the model is updated from)
 └─ Views                    (+ Properties)
      ├─ Nodes               (tree; Element/Container/Label; references Elements)
      └─ Connections         (+ Bendpoints)      source/target reference Nodes or Connections
```

Every entity that came from an XMI `identifier` attribute keeps that value in
an `xmi_identifier` column (for traceability and re-export), alongside an
auto-increment `id` used for all API paths and foreign keys. See
`docs/xmi_basic_db_description.md` §1 for the full rationale.

---

## API overview

Base path: `/api/v2`, the only version served (3.0.0 removed `/api/v1`; see
[Upgrading](#upgrading)). `GET /health` lists it. Besides the CRUD of every
part of a model, these endpoints:

| Endpoint | What it does |
| --- | --- |
| `POST /models/import` | Imports a file; returns `{ "model", "warnings", "changes", "dryRun" }`. See [XMI import / export](#xmi-import--export) |
| `GET /models/{id}/search` | Ranked, paged per kind, with filters; also views and property values. See [Search](#search) |
| `GET /models/{id}/export` | The exchange file, with `X-Open-Lines`, `omitOpenLines` (see [Lines without ends](#lines-without-ends)) and `format=archimate`; `format=sqlite` (3.13.0): an SQLite database with the API's schema holding this model only, with its ids (no users, keys, record of changes or file links), usable as an API's database too |
| `GET /models/{id}/snapshot` | Everything about the model in one answer, from one state of the database (3.14.0): the model, all elements and relationships complete, the views with their nodes and connections, the folder tree, property definitions, model properties, metadata, statistics, property index and quality report, each as its own endpoint returns it. What the ArchiMate Browser's offline copy is made of; a reader key may take it. With `folder` and/or `view` (repeatable, 3.19.0) a part of the model: what is filed in the folder, the views and what they show, with the ends of the relationships and the relationships among the elements; statistics and property index of the part, `scope` naming it |
| `GET /models/{id}/export/check` | What an export would warn about: the lines without ends |
| `POST /models/{id}/resolve` | Ids of the concepts with the given XMI identifiers or folder paths |
| `POST /models/linked`, `GET /models/links`, `GET /models/link-files`, `GET`/`PUT`/`DELETE /models/{id}/link`, `POST …/link/update` | Models linked to `.archimate` or `.xml` files; see [Archi files and linked models](#archi-files-and-linked-models) |
| `GET /auth/me` | Describes the API key in use |
| `GET /models/{id}/stats` | Counts per type and layer; see [Model statistics](#model-statistics) |
| `GET /models/{id}/views/{id}/content` | A view with its nodes and connections; see [A view in one request](#a-view-in-one-request) |
| `GET /models/{id}/elements/{id}/views`, `GET /models/{id}/relationships/{id}/views` | The views that show an element or a relationship; see [Where something is shown](#where-something-is-shown) |
| `GET /models/{id}/views/{id}/links`, `GET /models/{id}/view-links` | Drill-down links between views; see [Links between views](#links-between-views) |
| `POST /models/{id}/graph/neighbourhood`, `…/subgraph`, `…/impact`, `…/expansion-counts`, `GET …/graph/paths` | See [Graph helpers](#graph-helpers) |
| `POST /models/{id}/recipe-scripts/check`, `…/run` | Recipe scripts: what a script would make (a dry run, role reader), and making it (role editor); see [Recipe scripts](#recipe-scripts) (3.24.0) |
| `GET /models/{id}/recipe-scripts`, `GET`/`DELETE …/recipe-scripts/{scriptId}` | The scripts kept with the model, each as last run (3.25.0) |
| `POST /models/{id}/recipe-scripts`, `GET …/recipe-scripts/{scriptId}/recipes` | A script kept without running it, as a live template, and its diagrams now (3.26.0) |
| `POST /models/{id}/recipe-scripts/delete-recipes` | Deletes all the recipes a script made (role editor, 3.28.0) |
| `GET`/`PUT /models/{id}/views/{viewId}/recipe-script`, `POST …/recipe-script/check` | A recipe as the script of one diagram: read, checked, saved (3.25.0) |
| `POST /models/{id}/graph/matrix`, `…/hierarchy`, `GET /models/{id}/analysis/quality` | See [Reports](#reports) (3.6.0) |
| `GET /models/{id}/organizations/{id}/contents`, `GET …/elements/{id}/folder` and `…/folders` (also for relationships and views), `GET …/views/{id}/elements` | See [Folder and view helpers](#folder-and-view-helpers) |
| `GET /models/{id}/properties/index` | See [Properties in use](#properties-in-use) |
| `GET /events` | The changes of every model, or of some, as they happen (server-sent events, 3.17.0); see [Change events](#change-events) |

v2 is specified in
[`API_IMPROVEMENTS.md`](API_IMPROVEMENTS.md); [`PLAN.md`](PLAN.md) shows what
was built for each item and where the result differs. Full endpoint list is
in `xmi_oas.json` / `/docs`. Route groups:

| Prefix | Covers |
| --- | --- |
| `/models` | Model CRUD, XMI import (`POST /models/import`) and export (`GET /models/{id}/export`), search, statistics, identifiers to ids, links to `.archimate` and `.xml` files |
| `/models/{id}/elements` | Element CRUD, filtering by type/name/ids/property, neighbour traversal; the views and folders of an element |
| `/models/{id}/relationships` | Relationship CRUD, filtering by type/name/source/target/ids/property; the views and folders of a relationship |
| `/models/{id}/changes` | Many changes to the content of a model in one request and one transaction (3.9.0; folders since 3.10.0); see [Changes in one request](#changes-in-one-request) |
| `/models/{id}/property-definitions` | Property type declarations |
| `/models/{id}/properties`, `.../elements/{id}/properties`, `.../relationships/{id}/properties`, `.../views/{id}/properties` | Property *values* — same CRUD shape across all four owner types |
| `/models/{id}/organizations` | Folder tree (nested `children`); a leaf references an element, a relationship or a view. Recursive counts on request; contents of a folder |
| `/models/{id}/graph` | Neighbourhood, subgraph, impact analysis, paths, expansion counts |
| `/models/{id}/metadata` | `<metadata>`/`<schemaInfo>` blocks (e.g. Dublin Core) |
| `/models/{id}/views` | View (diagram) CRUD, filtering by the element or relationship shown and by ids; content and links of a view |
| `/models/{id}/view-links` | Every drill-down link of the model |
| `/models/{id}/views/{id}/nodes` | Node tree CRUD (nested `children`, inline `style`) |
| `/models/{id}/views/{id}/connections` | Connection CRUD (inline `style`, ordered `bendpoints`); an end is a node or another connection of the view |
| `/auth/me` | Name, role and permissions of the API key in use; where the key is, its label and expiry (3.11.0); whether a change must say its version (`requireIfMatch`, 3.21.0) |
| `/admin/users`, `/admin/keys` | Users and their keys (3.11.0); role admin |
| `/models/{id}/history` | The record of changes of a model: who changed what, when (3.11.0); role editor |
| `/events` | The changes as they happen, as server-sent events (3.17.0); see [Change events](#change-events) |
| `/metamodel` | The layers with their element types, the relationship types, the impact analysis's defaults (3.4.0) |
| `/metamodel/relationships` | Which relationship types ArchiMate allows between two concepts: one pair, one side or the whole table (3.7.0) |

### Paging

Every list endpoint takes `limit` (1–1000, default 100) and `offset` (0 or
more, default 0), and returns `{ "items", "total", "limit", "offset" }`. A
value out of range is rejected with `422`, not clamped. Items come in a fixed
order (by `id`, or by `sortOrder` and then `id`), so paging neither skips
nor repeats one. One exception: the search pages each of its result
groups, with a default `limit` of 50.

The element, relationship and view lists take `ids`, a comma-separated list
of at most 1000 ids, and then return only those items; ids that do not exist
are ignored. A client that knows which items it needs (the elements of one
diagram, the children of one folder) can fetch them in one request.

Before version 2.0.0 the default `limit` was 20 and the largest value
differed per endpoint (200, or unlimited). A client that relied on getting
20 items without sending `limit` now gets up to 100.

### Search

`GET /api/v2/models/{id}/search` searches elements, relationships and views.

| Parameter | Default | Meaning |
| --- | --- | --- |
| `q` | empty | Text to find, as a substring. May be empty when a filter is given |
| `kinds` | `elements,relationships` | Which result groups to return: `elements`, `relationships`, `views` |
| `in` | `name,documentation` | Where `q` is looked for: `name`, `documentation`, `properties` (property values) |
| `elementTypes` | all | Element types, comma-separated. Narrows the elements |
| `layers` | all | Layers, comma-separated: `Strategy`, `Business`, `Application`, `Technology`, `Physical`, `Motivation`, `ImplementationMigration`, `Other`. Narrows the elements |
| `relationshipTypes` | all | Relationship types, comma-separated. Narrows the relationships |
| `property` | – | Name of a property. Keeps the items that have it; with `in=properties`, `q` is also matched against this property only |
| `propertyValue` | – | With `property`: keeps the items whose value of that property is exactly this |
| `limit`, `offset` | 50, 0 | Applied to each result group separately |

```json
{
  "query": "kafka",
  "elements": {
    "items": [ { "id": 13, "name": "Kafka", "type": "ApplicationComponent", "…": "…",
                 "match": { "fields": ["name"], "rank": 1 } } ],
    "total": 2, "limit": 50, "offset": 0
  },
  "relationships": { "items": [], "total": 0, "limit": 50, "offset": 0 }
}
```

* **Relationships with their ends.** On `GET …/relationships`,
  `include=ends` adds `ends: { elements, relationships }` to the response:
  a summary of every element and relationship that a listed relationship
  starts or ends on, so that a client can show "ERP → Order API" without
  loading the elements. `sort=ends` orders the list by the name of the
  source, then of the target. `onRelationship=true` keeps the relationships
  whose source or target is another relationship. (This belongs to the
  lists, not to the search; it is noted here because a client usually wants
  it for the same screen.)
* **Rank.** Each item says in which `fields` the text was found and gives the
  best match as `rank`: 1 the name equals the text; 2 the name starts with
  it; 3 a later word of the name starts with it; 4 the name contains it;
  5 a property value contains it; 6 the documentation contains it. Items
  are ordered by rank, then name, then `id`.
* **The text is literal.** `%` and `_` are ordinary characters.
* **Case is ignored for every letter,** not for ASCII letters only: `účt`
  finds `Účtování`. On MariaDB with its default collations, accents are
  ignored too (`uct` finds `Účtování`); on SQLite they are not.
* **Filters** are combined with AND. Without `q`, a group lists everything
  that passes the filters applying to its kind (`rank` 0), and a group to
  which no filter applies is empty: `elementTypes=Goal` returns the goals
  and no relationships.
* An unknown value in `kinds`, `in`, `elementTypes`, `relationshipTypes` or
  `layers` is rejected with `422`.

The `name` filters of the element and relationship lists also take the text
literally (`%` and `_` are no wildcards) and ignore case for every letter.

### Model statistics

`GET /api/v2/models/{id}/stats` returns the sizes of a model without loading
it: elements per type and per layer, relationships per type, the number of
relationships that end on a relationship, views with their nodes,
connections and drill-down links, folders and folder items, property
definitions, and property values per kind of owner. `byType` lists only the
types that occur; `byLayer` always lists all eight layers. Which element
type belongs to which layer is defined in `app/services/layers.py`.

The response carries an `ETag`; see [Model revision](#model-revision).

### A view in one request

`GET /api/v2/models/{id}/views/{id}/content` returns
`{ "view", "nodes", "connections" }`: the view, its node tree exactly as
`GET …/nodes` returns it, and all of its connections exactly as the items
of `GET …/connections`. A client needs one request to draw a view instead
of three or more.

With `include=concepts` the response also has `elements` and
`relationships`: a summary of every element and relationship that a node of
the view shows or names as its concept, or that a connection draws, each
once. A client can then draw the view, with the type and name of everything
on it, from this one response. `fields=full` returns them complete, with
documentation and properties, for a client that labels or colours a view by
a property.

The response is not paged. A view with more nodes and connections than
`MAX_VIEW_CONTENT_OBJECTS` (20000 by default) is answered with `422`; read
such a view from the two separate endpoints.

### Created views

Since 3.15.0 (BL-56) a view is either a **source view** (`origin: source`):
it came from the model's file, by an import, a replace or the update of a
linked model; or a **created view** (`origin: created`): it was made
through the API, by the ArchiMate Browser's *Save as view*, the MCP server
or a script. The design, with its decisions, is
[CREATED_VIEWS.md](CREATED_VIEWS.md).

* **No client changes what a source view shows.** A change to its nodes,
  connections, content or properties answers `409` (*comes from the
  model's source*), on every model. A copy of it is a created view whose
  `basedOn` names it. Since 3.23.0 a source view is **renamed** (`name`,
  `documentation`, `viewpoint`) and **deleted** on a model mastered here;
  on a model linked to a file it is changed in that file (`409`).
* **A created view** answers `origin`, `basedOn`, `createdBy`,
  `createdAt`, `contentRevision` (how often its content was saved) and
  `lost`. `GET …/views?origin=created` lists them; `…/stats` counts them
  (`views.created`).
* `POST …/views` with `content` makes one with its nodes and connections in
  one transaction; `PUT …/views/{id}/content` replaces what it shows (with
  `If-Match`: a view saved by someone else since answers `412`). In
  `content`, nodes have a `ref`, nest by `parentRef` and show an element
  (`elementId`), a note (`Label`) or a group (`Container`); a connection's
  ends are nodes or earlier connections by `sourceRef` and `targetRef`, and
  for a relationship they must show the relationship's own source and
  target. Every element and relationship must be in the model.
* **On a linked model** created views may be made, changed and deleted; the
  rest of the model stays read-only.
* A created view is **not filed** in the folders (`409`), which an update
  rebuilds. It may link to other views (a node's `viewRefId`, `viewId` in
  `content`).
* **An update from the source keeps them.** Each is pointed at the new
  versions of what it shows, by XMI identifier. An element that is gone
  takes its node out (what was nested in it moves up); a relationship that
  is gone, joins other elements now, or lost an end takes its connection
  out; a drill-down link to a view that went is dropped. What went is listed in the view's `lost` until the view is saved
  again, in the update's `changes.createdViews` (also in a dry run) and in
  its `warnings`. A created view that the file now holds itself (the same
  XMI identifier) is **adopted**: the source's version takes its place.
  Nothing goes back to the file.
* **The export** (`xml`, `archimate`) holds the source's views only;
  `include=created` adds the created ones, in a folder *Views created in
  ArchiMate Tools* (inside *Views* when there is one) and with the property
  *ArchiMate Tools origin* = `created`. The snapshot and the `sqlite` copy
  hold both.
* **A recipe** (3.22.0, migration 0012) is a created view without a drawing:
  `recipe` holds the parameters of an ArchiMate Browser link to a generated
  diagram (`d=nb~1~id-erp&f=…`), which the Browser draws again from the model
  whenever it is opened. `POST …/views` with `recipe` (not with `content` or
  `basedOn`) makes one; a whole link is stored as its parameters, without the
  model and the selection. `PUT …/views/{id}` changes it; content written to
  it answers `409`. The export leaves recipes out. See
  [CREATED_VIEWS.md](CREATED_VIEWS.md), *Recipes*.
* **Recipe scripts** (3.24.0) make many recipes at once; see
  [Recipe scripts](#recipe-scripts).

```json
POST /api/v2/models/7/views
{ "name": "Ordering", "basedOn": "id-4b1c…",
  "content": {
    "nodes": [ { "ref": "crm", "elementId": 431, "x": 40, "y": 40, "w": 120, "h": 55 },
               { "ref": "erp", "elementId": 884, "x": 260, "y": 40, "w": 120, "h": 55 } ],
    "connections": [ { "relationshipId": 812, "sourceRef": "crm", "targetRef": "erp" } ] } }
```

### Recipe scripts

A recipe script (3.24.0, migration 0013) makes the recipes of many diagrams at
once, e.g. one for each business service with a property, in a few readable
lines. The language is described in [RECIPE_SCRIPTS.md](RECIPE_SCRIPTS.md).

```
script "Service reviews"
for each BusinessService where @Status = "XY"
  diagram "Service: {name}"
    neighbourhood depth 1
      incoming all
      outgoing Serving, Realization
    layout readable
```

| Endpoint | Does |
| --- | --- |
| `POST …/recipe-scripts/check` | A dry run (role reader): every problem with its line and a suggestion, and the recipes the script would make, each `new`, `changed` or `unchanged` compared with the last run of the script, and the `obsolete` ones that run made |
| `POST …/recipe-scripts/run` | Makes the new recipes and updates the changed ones in one transaction (role editor); `deleteObsolete: true` also deletes the obsolete ones. A script with errors changes nothing (422, code `SCRIPT_ERRORS`, the report in `details`) |

The recipes a script makes carry `script` (its name) and `scriptKey` (which of
its diagrams), by which a later run finds and updates them. Recipes are created
views, so a model linked to a file allows them too. Each recipe is written as
the Browser writes its links (`app/services/recipe_script/links.py` follows
the Browser's encoders).

3.25.0 (migration 0014): every run keeps the script's text with the model, and
any recipe can be edited as the script of one diagram
(`app/services/recipe_script/decompile.py` reads a recipe back into script
lines):

| Endpoint | Does |
| --- | --- |
| `GET …/recipe-scripts` | The model's scripts: name, recipes made, whether the text is kept, who ran it last (role reader) |
| `GET …/recipe-scripts/{scriptId}` | The text as last run (role reader); `DELETE` forgets it, the recipes stay (role editor) |
| `GET …/views/{viewId}/recipe-script` | The recipe as the script of one diagram, what a script cannot say (`gaps`), and for a recipe made by a script that script and the line (`madeBy`) (role reader) |
| `POST …/views/{viewId}/recipe-script/check` | What saving such a script would change: name, documentation, recipe (role reader) |
| `PUT …/views/{viewId}/recipe-script` | Saves it into the recipe (role editor). A recipe made by a script answers 409, code `MADE_BY_SCRIPT`, unless `detach` |

3.26.0 (migration 0015): a script kept without running it, as a **live
template** that makes no views and whose diagrams are worked out whenever they
are asked for:

| Endpoint | Does |
| --- | --- |
| `POST …/recipe-scripts` | Keeps a script, checked first: `live: true` (default) as a live template, `false` to run later (role editor) |
| `GET …/recipe-scripts/{scriptId}/recipes` | The diagrams a kept script makes from the model as it is now (role reader) |

3.28.0: `POST …/recipe-scripts/delete-recipes` with `{"script": "<name>"}`
deletes every recipe the script made, e.g. after a wrong run; `forget: true`
also forgets its text (role editor).

### Where something is shown

* `GET /api/v2/models/{id}/elements/{id}/views` lists the views that show an
  element. Each item has a short description of the view, the `nodeIds`
  that draw the element there, and the `labelNodeIds` of labels that refer
  to it.
* `GET /api/v2/models/{id}/relationships/{id}/views` does the same for a
  relationship, with `connectionIds` and `labelNodeIds`.
* `GET /models/{id}/views?elementId=…` and `?relationshipId=…` return the
  same views as ordinary view objects.

### Links between views

A node or a connection can link to another view (a drill-down link).

* `GET /api/v2/models/{id}/views/{id}/links` returns the links of one view:
  `outgoing` (from this view) and `incoming` (to this view), each with the
  other view's id and name, the node or connection that carries the link,
  and its label.
* `GET /api/v2/models/{id}/view-links` returns every link of the model,
  paged, as `{ fromViewId, toViewId, viaNodeId, viaConnectionId, label }`.

A node or connection links to at most one view: where an exchange file
gives several `viewRef`s, only the first is stored.

### Graph helpers

Five read-only endpoints under `/api/v2/models/{id}/graph/` answer questions
that a client would otherwise answer by loading every element and
relationship of the model.

| Endpoint | Answers |
| --- | --- |
| `POST …/graph/neighbourhood` | Which elements lie within `depth` hops of the `seeds`, and which relationships connect them |
| `POST …/graph/subgraph` | Which relationships connect a set of elements; optionally, which elements to draw inside which |
| `POST …/graph/impact` | What a change of the `start` elements affects, or what they depend on; as JSON or, with `Accept: text/csv`, as a CSV file |
| `GET …/graph/paths?from=…&to=…` | The `k` shortest paths between two elements |
| `POST …/graph/expansion-counts` | For each element, how many neighbours are not among the `visibleIds`: the "+N" of an explorer |

```bash
curl -X POST http://127.0.0.1:8000/api/v2/models/1/graph/neighbourhood \
     -H "X-API-Key: …" -H "Content-Type: application/json" \
     -d '{ "seeds": [459], "depth": 2, "direction": "both" }'
```

```json
{
  "seeds": [459],
  "elements": [ { "id": 459, "xmiIdentifier": "id-…", "type": "ApplicationComponent", "name": "ERP", "distance": 0 },
                { "id": 884, "xmiIdentifier": "id-…", "type": "ApplicationComponent", "name": "Kafka", "distance": 1 } ],
  "relationships": [ { "id": 812, "type": "Flow", "sourceElementId": 884, "targetElementId": 459, "…": "…" } ],
  "truncated": false
}
```

The rules are the same for all five:

* **A hop** follows one relationship from an element to the element at its
  other end. `direction` is `out` (source to target), `in` (target to
  source) or `both`.
* **Junctions are passed through** within a hop: `A → (And) → B` is one hop,
  and the junction is part of the result. The path search is the exception:
  a path names every junction it passes.
* **A relationship that ends on a relationship** leads to the elements at the
  ends of that relationship.
* **Filters** (`relationshipTypes`, `elementTypes`, `layers`): an element
  that a filter leaves out is neither returned nor passed through. Start
  elements are always returned.
* **Relationship types per direction** (neighbourhood, 3.24.0):
  `incomingTypes` and `outgoingTypes` are the types followed from target to
  source and from source to target, at every step (`null`: every type, `[]`:
  none). `{"seeds": [459], "outgoingTypes": ["Serving", "Realization"]}`
  follows every incoming relationship but outgoing only Serving and
  Realization. They narrow the walk, not the relationships returned among
  the elements reached. Each needs a `direction` that walks its way (422
  otherwise).
* **Hide rules** (`hideRelationships`, 3.13.0; neighbourhood, subgraph,
  expansion counts): relationships left out by their type and the types of
  their ends, e.g. `[{"type": "Flow", "sourceType": "Node", "targetType":
  "Node"}, {"sourceType": "ApplicationService"}]`. A field not given
  matches any; `Relationship` as an end type matches an end that is a
  relationship. A relationship that ends on a hidden one goes with it.
* **The relationships returned** for a set of elements are those between two
  elements of the set, plus those whose end is a relationship that is itself
  returned.
* **Summaries by default.** Elements come as `{ id, xmiIdentifier, type,
  name }` and relationships with their ends and type; `"fields": "full"`
  returns the complete objects with documentation and properties.
  `"include": ["degree"]` adds the number of relationships of each element.
* **Size limit.** A result of more than `MAX_GRAPH_ELEMENTS` elements (5000
  by default) is cut there and marked `"truncated": true`. That is not an
  error.
* **Unknown ids** in `seeds`, `start`, `elementIds`, `from` or `to` give
  `404`, with a message that lists them.
* **Caching.** Each response carries an `ETag`; see
  [Model revision](#model-revision).

Four of the five use `POST`, because their input can be a list of a thousand
ids. They change nothing, and a `reader` key may call them.

These rules are the ones the ArchiMate Browser applies today. They are tested
against that browser's own results; see
[Results of the ArchiMate Browser](#results-of-the-archimate-browser).

**The set of a subgraph** is named by exactly one of:

| Property | The set |
| --- | --- |
| `elementIds` | these elements |
| `folderId` | every element filed in the folder or below it |
| `elementType` | every element of the type |
| `layer` | every element of the layer |
| `viewId` | the elements the view shows |
| `relationshipType` | the elements at the ends of every relationship of the type; only relationships of that type are returned |
| `onRelationships: true` | the elements at the ends of every relationship that starts or ends on a relationship; only those relationships, and the ones they are attached to, are returned |
| `allElements: true` | every element of the model (3.20.0): a diagram of the whole model |

`excludeRelationshipIds` leaves single relationships out: they are not
returned and not used for nesting, and a relationship attached to one of
them goes with it.

**Filters.** `relationshipTypes` says which relationships are followed and
returned. `elementTypes`, `layers` and `property` say which elements are
reached (neighbourhood, impact, expansion counts) or kept in the set
(subgraph); given together, an element must pass all of them. `property`
is a condition on a property of the element:

```json
{ "seeds": [13], "depth": 2, "property": { "name": "Owner", "op": "eq", "value": "Finance" } }
```

`op` is one of the operations of the [lists](#properties-in-use); without
it, `exists` when no `value` is given and `eq` otherwise. An element that a
filter leaves out is not passed through either: what lies behind it is
reached only by another way. Start elements are always kept.

**Drawing the result.** `neighbourhood` and `subgraph` return the
relationships to draw; `impact` does with `"include": ["relationships"]`.
All three take `nesting` and then say which elements to draw inside which
(see *Nesting* below), so a diagram needs one request.

With `"include": ["filtered"]`, `neighbourhood` and `subgraph` add
`"filtered": { "elements": n, "relationships": m }`: `n` is how many more
elements the same request returns without any filter, and `m` how many
relationships among the returned elements are not returned.

**Expansion counts.** Each element gets `total`, `out` and `in`, and, unless
`"byType": false`, the counts per relationship type and direction.
`direction` in the request chooses what `total` counts: with `both`, the
default, every hidden neighbour; with `out` or `in`, only those in that
direction. `out` and `in` are always given. They can add up to more than a
`total` for `both`, because an element related both ways is one element.

**Paths.** `from` and `to` must be two different elements; the same id for
both is rejected with `422`, since such a request is almost always a
mistake and an empty result would look like "not connected". Two elements
with no path between them give `"paths": []`. `truncated` is true only when
a limit of the server ended the search early (`MAX_GRAPH_ELEMENTS`, or the
work limit of the search); it does not say that more than `k` paths exist.
To see whether there are more, ask for a larger `k`, up to 10.

**Impact analysis.** A change propagates from source to target along
Serving, Realization, Assignment, Flow, Triggering and Influence (the target
depends on the source); from target to source along Composition,
Aggregation, Access and Specialization; and both ways along Association.
`propagation` overrides this per type, for example `{ "Access": "both" }`.
Without `relationshipTypes`, eight types are followed: Serving, Realization,
Assignment, Composition, Aggregation, Access, Flow and Triggering.
`truncated` is true when elements exist beyond `maxDepth`.

**Nesting.** `"nesting": { "types": ["Composition", "Aggregation"] }` in a
subgraph request adds `nesting.parentOf` (child id → parent id),
`nestedRelationshipIds` (shown by nesting, not as lines) and
`hiddenRelationshipIds` (between an element and one of its ancestors; they
cannot be drawn). An element has at most one parent: the first by the order
of `types`, then by relationship id. `"containerTypes": ["Grouping"]` (since
2.9.0) lets only elements of those types contain others; the other nesting
relationships stay lines.

### Reports

Three read-only reports (3.6.0) answer the common architecture questions
from the database, without a client loading the model.

**Quality report**, `GET /api/v2/models/{id}/analysis/quality`: the items
that are probably unfinished or wrong, one paged list per check:

| Check | Lists |
| --- | --- |
| `elementsInNoView` | Elements that no view shows |
| `elementsWithoutRelationships` | Elements that are neither source nor target of a relationship |
| `unfiledElements`, `unfiledRelationships`, `unfiledViews` | Items filed in no folder |
| `duplicateNames` | Groups of elements of one type with the same name, without regard to case and to spaces at the ends |
| `emptyViews` | Views without nodes |
| `emptyLabels` | Labels with no text, no concept and no view to open: what a drill-down link becomes when its view is deleted |
| `relationshipsNotAllowed` | Relationships whose type ArchiMate does not allow between the types of their ends (3.7.0); each names both types, `Relationship` for an end that is a relationship |

`checks=` picks some; `limit` and `offset` apply to each list.

**Allowed relationships**, `GET /api/v2/metamodel/relationships`: the table
of Appendix B of the ArchiMate 3.2 specification, which relationship types
may go from one concept to another. `?source=ApplicationComponent&target=DataObject`
answers `{ "source": …, "target": …, "allowed": ["Access", "Association"] }`;
with only `source` (or only `target`) every concept on the other side with
what it allows; with neither the whole table (about 230 KB). A concept is
an element type, or `Relationship` for a relationship that is the end of
another one; both junction types follow the junction's rules. The table is
Archi's (`app/data/relationships.xml`, MIT licence in
`app/data/LICENSE-relationships.txt`), so the API judges a model as Archi
does. The quality report lists the relationships of a model that the
table does not allow.

What happens to such a relationship when it is written is the setting
**`RELATIONSHIP_RULES`** (3.8.0):

| Value | Create or update of a relationship, new type of an element | Import, dry run, replace, linked file |
| --- | --- | --- |
| `strict` | Refused | Refused, listing every such relationship |
| `strict-writes` (default) | Refused | Kept, one warning each |
| `lenient` | Kept, with `warnings` in the answer | Kept, one warning each |

A refusal is `422` with the code `RELATIONSHIP_NOT_ALLOWED`; `details`
names each relationship with what would be allowed, e.g. *Relationship
'r-bad': Composition from Goal to BusinessActor is not allowed by ArchiMate
(allowed: Association).* The update of a relationship is checked even when
it changes only its name; a new type of an element is checked against its
relationships, counting those the change makes not allowed. Relationships
that are already stored stay when the setting is made stricter.

**Relationship matrix**, `POST …/graph/matrix`: which elements of one set
(rows) connect to which of another (columns), directly or along a path
pattern of up to three steps, e.g. components that *realize* a service that
*serves* a process:

```json
{ "rows": { "elementType": "ApplicationComponent" },
  "columns": { "layer": "Business" },
  "via": { "path": [ { "types": ["Realization"], "direction": "out" },
                     { "types": ["Serving"], "direction": "out" } ],
           "intermediateTypes": [["ApplicationService"]] } }
```

The answer lists the rows, the columns and the connected cells with their
count and paths. With `Accept: text/csv` it is the grid of counts (or one
row per cell, `csvLayout: list`) for Excel: UTF-8 with a byte order mark,
`csvDelimiter` `,` or `;`, labels by name, name and type, or XMI identifier.

**Hierarchy**, `POST …/graph/hierarchy`: the elements below root elements
along nesting relationships, for landscape maps such as a capability map
with the applications that realize each capability:

```json
{ "roots": { "elementType": "Capability" },
  "nesting": [ { "type": "Composition", "direction": "out" },
               { "type": "Realization", "direction": "in" } ],
  "properties": ["Lifecycle"], "maxDepth": 4 }
```

Every element is placed once, under its preferred parent (the order of
`nesting`, then the relationship id); every other parent link is listed in
`otherParents`. Each node carries the requested property values, and
`propertyValues` lists the values found, for one legend.

The matrix and the hierarchy take **element sets**: one of `elementIds`,
`elementType`, `layer`, `folderId` (with the folders below) or `viewId`,
narrowed by `elementTypes` and `property`. They follow the graph helpers'
rules: junctions are passed through, a relationship that ends on a
relationship leads to its ends. On the real model of about 1,000 elements
each answers in 40 to 150 ms. `MAX_MATRIX_PATHS` (default 100,000) caps the
paths a matrix enumerates.

### Folder and view helpers

* `GET …/organizations?counts=true` adds `counts: { elements, relationships,
  views, folders }` to every folder of the tree: what it holds at any depth.
* `GET …/organizations?foldersOnly=true` (3.3.0) gives the tree of the
  folders only, without the items that reference elements, relationships
  and views; with `counts=true` the counts still cover the items.
* `GET /api/v2/models/{id}/organizations/{id}/contents` lists what is filed
  in a folder and, unless `recursive=false`, in the folders below it: one
  paged group each for `elements`, `relationships` and `views`, as
  summaries, ordered by name. `order=model` gives the order of the folder's
  items instead, which is the order of the imported file; ask with
  `recursive=false` for the order of one folder.
* `GET /api/v2/models/{id}/elements/{id}/folder` (and the same under
  `relationships` and `views`) returns the folders from the root down to
  the one the item is filed in, as `[{ id, label }]`; an empty list when it
  is filed nowhere.
* `GET …/elements/{id}/folders` (and the same under `relationships` and
  `views`) returns every such path, as a list of paths. The exchange format
  lets an item be filed more than once: in two folders, or once in each of
  several `<organizations>` blocks, which the import merges into one tree.
  `…/folder` returns the first of these paths.
* `GET /api/v2/models/{id}/views/{id}/elements` lists the elements a view
  shows, each once. `positions=true` adds the box of the first node that
  shows it.
* A subgraph request can name its set by `folderId` or `viewId` and so use
  these directly.

### Properties in use

`GET /api/v2/models/{id}/properties/index?owner=element` returns one entry
per property that has values: how many, how many different ones, the most
frequent values with their counts (`maxValues`, 50 by default), and the
languages used. `owner` is `element`, `relationship`, `view` or `model`.

The element, relationship and view lists can filter by a property, and so
can the [search](#search), which then returns all three kinds at once
(`kinds=elements,relationships,views`):

| Parameters | Keeps the items |
| --- | --- |
| `property=Owner` | that have the property |
| `property=Owner&propertyValue=finance` | whose value equals `finance`, without regard to case |
| `…&propertyOp=ne` | whose value does not equal `finance`, and those without the property |
| `…&propertyOp=contains` | whose value contains the text |
| `property=Owner&propertyOp=missing` | that do not have the property |
| `property=Cost&propertyValue=100&propertyOp=gt` (or `lt`) | whose value is greater (or less) |

An item can have several values of one property (one per language). `eq`,
`contains`, `gt` and `lt` then hold when one of them matches; `ne` holds when
none equals.

`gt` and `lt` compare numbers for a property of type `number` or `currency`;
a value that is not a number, such as `n/a`, then matches neither. For every
other type they compare text, which orders ISO dates correctly.

**Several conditions, with AND and OR** (3.20.0): the search takes
`properties`, a JSON list of groups, each a list of conditions `{"name",
"op", "value"}` (`op` and `value` as `propertyOp` and `propertyValue`). An
item passes when it meets every condition of at least one group:

```
GET /api/v2/models/7/search?kinds=elements&properties=[[{"name":"Owner","op":"eq","value":"Sales"},{"name":"Cost"}],[{"name":"Status","op":"missing"}]]
```

finds the elements whose Owner is Sales and that have a Cost, and those
without a Status. At most 10 groups of 10 conditions; `property` and
`properties` do not go together. (URL-encode the JSON.)

**A selection** (3.30.0): `select` takes the selections of recipe scripts
([RECIPE_SCRIPTS.md](RECIPE_SCRIPTS.md#selections)) instead of `q`: element
types, `in folder`, `in layer` and `where` with conditions on properties,
name and type, joined by `and`, `or`, `not` and brackets:

```
GET /api/v2/models/7/search?select=ApplicationComponent where @Owner = "Finance"
```

It may also start with `where`, `in` or a condition. Only the elements group
is filled, in the order of the names. A selection that cannot be read answers
422 with the column of the problem.

`include=degree` on the element list, on a single element and on the v2
search adds `degree: { outgoing, incoming }` to every element: the number of
relationships it is the source and the target of.

### Changes in one request

`POST /api/v2/models/{id}/changes` (3.9.0, BL-13) applies up to 1000
operations on the content of a model in order and **in one transaction**:
all of them, or none.

```json
{ "expectedRevision": 17,
  "operations": [
    { "op": "createElement", "ref": "crm", "type": "ApplicationComponent", "name": "CRM", "folderId": 12,
      "properties": { "Owner": "Sales" } },
    { "op": "createRelationship", "type": "Serving", "source": { "elementRef": "crm" }, "target": { "elementId": 431 } },
    { "op": "updateRelationship", "relationship": { "id": 977 }, "name": "feeds" },
    { "op": "setProperty", "owner": { "kind": "element", "id": 431 }, "name": "lifecycle", "value": "current" },
    { "op": "fileItem", "item": { "kind": "element", "ref": "crm" }, "folderId": 13 }
  ] }
```

| Operation | Does |
| --- | --- |
| `createElement` | A new element (`type`, `name`, `documentation`, `properties`), filed in `folderId` when given |
| `updateElement` | Changes the fields given; a new `type` is checked against the element's relationships |
| `deleteElement` | Deletes an element; one with relationships or shown in views only with `"cascade": true` (else 409) |
| `createRelationship` | A new relationship; `source` and `target` are each one of `elementId`, `elementRef`, `relationshipId`, `relationshipRef` |
| `updateRelationship` | Changes the fields given, the ends too |
| `deleteRelationship` | Deletes a relationship, with the relationships attached to it |
| `setProperty`, `removeProperty` | A property value of an element, relationship or view (`owner`), per language; a new name makes a property definition |
| `fileItem` | Files an item in a folder (`folderId`, or `folderRef` for one made earlier); it leaves the folders it was in |
| `createFolder` | A folder (`label`, `documentation`) below `parent` (`id` or `ref`) or at the top level (3.10.0). The same label twice in one place is refused |
| `updateFolder` | Renames, documents or moves a folder with its content; `"parent": null` moves it to the top level |
| `deleteFolder` | Deletes an empty folder, or one whose entries go to `moveContentsTo` first. Never deletes what is filed |
| `createView` | A [created view](#created-views) (`name`, `documentation`, `viewpoint`, `basedOn`, `content`, `properties`) (3.15.0) |
| `updateView`, `deleteView` | Changes or deletes a created view; a source view is refused (`409`). A linked model takes only these and the properties of created views |

* **Items** are named by `id`, or, when an earlier operation of the same
  request made them, by the `ref` that operation gave them. A new item
  gets an XMI identifier like Archi's unless the operation gives one.
* **The first operation that fails** rolls back the whole request; nothing
  is changed, and the error's message begins with the operation:
  *Operation 3 (createRelationship): No earlier operation made an item with
  ref 'nobody'.*
* **`expectedRevision`** (optional) applies the changes only if the model
  is still at that revision, else `412`: a check that nobody changed the
  model since it was read. **`expectedVersion`** on an operation (3.12.0)
  checks only the item it changes; see [Safe concurrent writes](#safe-concurrent-writes).
* **The rules of the single endpoints apply**: ArchiMate's relationship
  rules (`RELATIONSHIP_RULES`; what `lenient` keeps is in `warnings`), the
  uniqueness of XMI identifiers, linked models being read-only.
* The answer lists one result per operation (`index`, `op`, `kind`, `id`,
  and for example `before` for an update), the model's new `revision` (one
  more than before, for the whole request) and `warnings`.

### Who changed what

Since 3.11.0 (MU-16) every change to a model's content is recorded: one
entry per item changed, with the fields before and after, the user, the
key's label, the client and the request's id, written in the transaction of
the change. An import or replace is one entry, with its counts; deleting a
model is one entry.

```
GET /api/v2/models/7/history?kind=element&itemId=431
{ "items": [ { "time": "2026-10-26T10:05:41Z", "user": "jnovak", "keyLabel": "MCP on laptop",
               "client": "ArchiMate MCP 1.7.0", "requestId": "3f9a1c0e7b2d4e61", "revision": 57,
               "op": "update", "kind": "element", "itemId": 431, "name": "Order Handling",
               "before": { "name": "Order handling" }, "after": { "name": "Order Handling" } } ],
  "total": 1, "limit": 100, "offset": 0 }
```

* Filters: `kind`, `itemId`, `xmiIdentifier`, `user`, `op`, `since`,
  `until`; newest first, paged. Role `editor`. A deleted model's record
  stays readable under its id.
* Clients name themselves in the header `X-Client` (the Browser and the MCP
  server do); a request may bring its own `X-Request-Id`.
* `CHANGE_LOG_DAYS` deletes entries older than that many days, once a day
  (default 0: kept for ever).
* Every answer has `X-Request-Id`; error bodies have `requestId`; the log
  has one line per request with the user (`REQUEST_LOG`).

### Change events

Since 3.17.0 (MU-14) a client can learn of a change when it happens, instead
of asking for the revision again and again: `GET /api/v2/events` is a stream
of server-sent events that stays open.

```
GET /api/v2/events?model=7
X-API-Key: …

retry: 3000

id: 41
event: ready
data: {"lastId":41}

id: 44
event: change
data: {"modelId":7,"modelName":"Shop","revision":12,"time":"2026-10-30T09:12:03.120000Z","op":"create",
       "kind":"element","itemId":431,"name":"Order Handling","count":3,"changes":[…],
       "user":"jnovak","client":"ArchiMate MCP 1.10.0","requestId":"5f2c0a9e1b7d4c3a"}

: keep-alive
```

* One `change` event per transaction: the first change, `count`, and with
  several changes the first 20 as `changes`. An import is one event.
  Before and after are not given: `…/history` has them.
* `user`, `client` and `requestId` for the role `editor`, as `…/history`;
  a reader gets what changed, not who changed it.
* `model` (repeatable) limits the stream to those models; a change of a
  model as a whole (created, renamed, imported, replaced, unlinked,
  deleted) reaches every stream.
* The event id is the id of the transaction's last entry in the record of
  changes. A client that reconnects with `Last-Event-ID` (or `?after=`)
  gets what came since; when that cannot be told (more than 500 entries,
  or the record trimmed by `CHANGE_LOG_DAYS`), one `reset` event: load
  again.
* The API reads the record of changes about once a second while anyone
  listens (`EVENTS_POLL_SECONDS`), so it sees every writer: the MCP server,
  the Browser, scripts, the updates of linked models, another process on
  the same database. Nobody listening costs nothing.
* A comment every `EVENTS_KEEPALIVE_SECONDS` (25) keeps proxies from
  closing a quiet stream. At most `EVENT_STREAMS_PER_KEY` (20) streams per
  key and `EVENT_STREAMS_MAX` (200) in all; beyond, `503` with
  `Retry-After`. `EVENTS=false` turns the endpoint off (`404`).
* Browsers: `EventSource` cannot send `X-API-Key`, so read the stream with
  `fetch` (the ArchiMate Browser does).
* Unlinking a model is now recorded too (op `unlink`).

### Safe concurrent writes

Since 3.12.0 (MU-7) a change cannot overwrite someone else's change
unnoticed. Every item (element, relationship, view, node, connection,
folder, property value, property definition, metadata block) answers its
`version`, a hash of its JSON, and the same value as the answer's `ETag`.
A client that sends it back with a change gets the change refused when the
item changed in the meantime:

```
PUT /api/v2/models/7/elements/431
If-Match: "3f2a9c1e0b7d4a55"
{ "documentation": "Handles orders from all channels." }

412 { "code": "PRECONDITION_FAILED",
      "message": "The element 431 changed since it was read: …",
      "current": { "id": 431, "name": "Order handling process", "version": "9b04e2d17c3a6f10", … },
      "lastChange": { "user": "jnovak", "client": "ArchiMate MCP 1.8.0", "op": "update",
                      "before": { "name": "Order Handling" }, "after": { "name": "Order handling process" }, … } }
```

* Every `PUT` and `DELETE` of an item takes `If-Match`; `*` accepts any
  version. The model itself is checked by its revision: `If-Match: "12"`
  (`GET /models/{id}` answers it as its `ETag`).
* An element's, relationship's and view's version covers its property
  values: a property set by someone else is a change of the item.
* The changes endpoint takes `expectedVersion` on each operation that
  changes an existing item (for properties and filing: the owner's
  version), compared before the first operation runs.
* Optional: a write without a version goes ahead as before.
  `REQUIRE_IF_MATCH=true` refuses it with `428` once every client sends
  versions. The Browser 2.29.0 sends the version of what it shows with every
  change; the MCP server 1.12.0 sends the one the assistant gives
  (`expected_version`) or else the one it reads just before the write. Older
  versions of both missed some (folders, filing, the model's properties).
  `GET /auth/me` says whether it is on (`requireIfMatch`, 3.21.0).
* Two writers making a property definition of one name at the same moment
  cannot both succeed: the names are unique per model in the database.

### Model revision

Every model has a `revision` number that grows by one with each change made
to it or its content through the API. It is part of the model object and of
the statistics. It is not part of the exchange format: an imported model
starts at 0.

A client can keep what it derived from a model until the number changes.
The statistics, the graph helpers, the folder and view helpers and the
property index support this directly:

* the response carries `ETag: "m{model}-r{revision}-{hash}"` and
  `Cache-Control: no-cache`. The hash also covers a random value the model
  gets when it is created, so a model created under the id of a deleted
  one (SQLite gives out the highest id again) never matches the deleted
  model's `ETag`s;
* a request that sends that value back in `If-None-Match` gets `304` with no
  body while the model is unchanged. This also holds for the helpers that
  use `POST`: the `ETag` covers the request body.

### Ids by XMI identifier

`POST /api/v2/models/{id}/resolve` (since 2.5.0) turns XMI identifiers into
ids, for elements, relationships, views and folders at once:

```json
{ "xmiIdentifiers": ["app-erp", "r-flow-kafka-erp", "v-order", "id-gone"] }
```

```json
{ "items": { "app-erp": { "kind": "element", "id": 10 },
             "r-flow-kafka-erp": { "kind": "relationship", "id": 2 },
             "v-order": { "kind": "view", "id": 2 } },
  "notFound": ["id-gone"] }
```

At most 1000 identifiers per request. Elements are looked up first, then
relationships, views and folders; the first match wins.

Folders exported by Archi have no identifier. `folderPaths` (since 2.6.0)
names them by their path of labels from the top, and the answer's
`folderPaths` gives the id of each, or `null`, in the same order:

```json
{ "folderPaths": [["Application", "ERP domain"], ["Application", "Gone"]] }
```

```json
{ "folderPaths": [9, null] }
```

Where sibling folders share a label, the first in document order is taken.
A request may give both lists; it then gets `items`, `notFound` and
`folderPaths`. Ids may change when
a model is [replaced](#replacing-a-model-with-a-new-version); XMI
identifiers do not, so a client that keeps references, in links for
example, keeps those (and folder paths) and resolves them when it needs ids.
The ArchiMate Browser does this with its diagram links. Reader role; the answer carries
an `ETag` like the graph helpers.

### camelCase JSON

All request/response bodies use camelCase field names (`xmiIdentifier`, not
`xmi_identifier`) via a Pydantic `alias_generator`. Internally, ORM/Python
code stays snake_case.

### Nested tree endpoints

`GET .../organizations` and `GET .../views/{id}/nodes` return the **full**
nested tree in one call (root items with a `children` array). The
corresponding `GET .../organizations/{id}` and `GET .../nodes/{id}` return a
single item with only its **direct** children (one level, not the full
subtree) — useful for lazy-loading a large tree client-side.

### Node/connection `style`

The XSD's flat `<style><lineColor r g b a/><fillColor .../><font name size style><color .../></font></style>`
is stored as 16 flat nullable DB columns per node/connection (see
`docs/xmi_basic_db_description.md` §4 for why), but the API presents it as a
nested JSON object for ergonomics:

```json
{
  "style": {
    "lineColor": { "r": 45, "g": 45, "b": 45, "a": null },
    "fillColor": { "r": 123, "g": 123, "b": 223, "a": null },
    "font": { "name": "Arial", "size": 12.0, "style": "italic", "color": null },
    "lineWidth": null
  }
}
```

Omit `style` entirely, or set a sub-object to `null`, to clear those columns.

What a client sends is held to the XSD's ranges (3.5.0): `r`, `g`, `b`
0–255, `a` 0–100, `lineWidth` 1 or more, font `size` 1 or more in steps of
0.5, font `style` words of `plain`, `bold`, `italic`, `underline`; node `x`
and `y` (and those of bendpoints and attachment points) 0 or more, `w` and
`h` 1 or more. Anything else is answered `422`. Values stored before are
still returned as they are.

---

## Upgrading

[`CHANGELOG.md`](CHANGELOG.md) has the complete list of changes.

### To 3.0.0: `/api/v1` is gone

The project is now called **ArchiMate API**: its folder is `ArchiMateAPI`,
its packages `ArchiMateAPI_<timestamp>`, and its launcher `archimateapi.bat`
(was `archimatexmiapi.bat`; `deploy` replaces it in an installation).

3.0.0 serves `/api/v2` only. A client that still uses `/api/v1` gets `404`
for every request; move it to v2 first (below). The responses no longer
carry the headers `Deprecation`, `Link` and `Sunset`, and the setting
`V1_SUNSET` is no longer read: remove it from `.env`. There is no migration
in 3.0.0.

### Moving a client from v1 to v2

Change the base path to `/api/v2` and adapt to three responses:

| Endpoint | In v2 |
| --- | --- |
| `GET …/views/{id}/connections` | Returns `{ items, total, limit, offset }`; read the connections from `items` |
| `GET …/search` | Returns one paged group per kind, `elements.items`, `relationships.items`, and has no overall `total`; see [Search](#search) |
| `POST /models/import` | Returns `{ model, warnings, changes, dryRun }`; the model is under `model` |

A list returns up to 100 items by default (send `limit` to choose; 1 to
1000), and the search and the `name` filters take `%` and `_` as ordinary
characters. Everything else answers as it did in v1. After that, the
v2 endpoints can replace work the client does itself: one request for a
whole view, the views that show an element, statistics, the graph helpers.

### From 1.x: upgrading an installation

1. **Back up the database.** Migration `0004` deletes folder items whose
   element or relationship no longer exists, and changes two foreign keys.
2. Install the new version and run `alembic upgrade head`.
3. **Import your models again** if they have views filed in folders, or
   connections that end on other connections. Earlier versions dropped both
   on import, and a migration cannot bring back what was never stored. The
   import now reports everything it leaves out (see
   [XMI import / export](#xmi-import--export)); for a file that validates,
   that list is normally empty.
4. Start the service with `python -m app` (or `archimateapi.bat start`).
5. Optional: give browser clients a key of their own with the role `reader`
   ([API keys and roles](#api-keys-and-roles)) and allow their origin
   ([CORS](#cors)).

Nothing has to change in `.env`: `API_KEY` remains a key that may do
everything.

---

## XMI import / export

```bash
curl -H "X-API-Key: your-key" -F "file=@MyModel.xml" http://127.0.0.1:8000/api/v2/models/import
curl -H "X-API-Key: your-key" http://127.0.0.1:8000/api/v2/models/1/export -o exported.xml
```

- **Import** parses the file with `lxml`, optionally validates it against a
  combined ArchiMate + Dublin Core XSD schema (see `XSD_DIR` above), then
  inserts every entity — model, metadata, elements, relationships,
  properties, organizations, views, nodes, connections, bendpoints — in a
  **single database transaction**. A file whose model is already there
  returns `409` (to replace the model instead, see
  [below](#replacing-a-model-with-a-new-version); to import a copy, see
  [Models that share an identifier](#models-that-share-an-identifier)); a
  malformed/invalid file returns `422`.
- **Export** walks the model back out to a well-formed XMI document,
  regenerating `<views>`/`<node>`/`<connection>` recursively and
  re-grouping multi-value/multi-language `<property>` entries. The
  exchange files in `tests/fixtures/` all round-trip through
  import → export → re-import with identical entity counts — this is
  asserted by the automated test suite (see Testing section below), not just
  checked manually.

### Lines without ends

The XSD lets a diagram connection of type `Line` leave out its `source` and
`target` (only `Relationship` connections must have both), and the API
accepts and stores such lines. Archi, however, refuses to import a file
that has one: *Source concept not found for id: null*. Since 2.7.0 the
export says so and can leave them out:

* `X-Open-Lines` on the answer of `GET /api/v2/models/{id}/export` gives
  the number of lines without ends in the model's views.
* `GET /api/v2/models/{id}/export/check` lists them (view, identifier,
  which end is missing) and says how many connections the export would
  leave out.
* `omitOpenLines=true` leaves them out of the file, together with the
  connections that end on one of them, which would otherwise point at
  nothing. The model itself is not changed.

```bash
curl -H "X-API-Key: your-key" "http://127.0.0.1:8000/api/v2/models/1/export?omitOpenLines=true" -o for_archi.xml
```

`archimateapi.bat export` prints a warning when the file has such lines;
with `omit-open-lines` it leaves them out. The ArchiMate Browser asks
before it exports such a model.

**What an import leaves out.** A file is checked against the XSD first; a
reference to the wrong kind of thing (a node's `elementRef` naming a view,
for example) fails that check and the import is refused with `422`. What the
XSD cannot express does not fail the import. The item is skipped and the
import continues:

* connections of a view that end on each other in a circle;
* a folder item that references something that is not an element,
  relationship or view;
* any unresolvable reference, when XSD validation is switched off
  (`XSD_DIR` empty).

`POST /api/v2/models/import` returns these as `warnings`, next to the model:

```json
{ "model": { "id": 7, "xmiIdentifier": "id-…", "name": "…", "revision": 0 },
  "warnings": [ "Connection 'c-loop1': source 'n-a' or target 'c-loop2' not found among the nodes and connections of its view, or the connections form a cycle — skipped." ] }
```

An empty list means nothing was left out. The messages are also written to
the server log.

An imported model starts at [revision](#model-revision) 0.

### Replacing a model with a new version

When the source tool exports a new version of a model, with the same
`xmiIdentifier`, import it with `replace=true`:

```bash
curl -H "X-API-Key: your-key" -F "file=@MyModel.xml" "http://127.0.0.1:8000/api/v2/models/import?replace=true"
```

* The model with the file's `xmiIdentifier` is **replaced in one
  transaction**: its content is deleted and the file's content imported. A
  file that fails (`422`, `400`) leaves the old version as it was, and
  other clients see the old or the new version, never a model in between.
* The model **keeps its id** and takes the file's name, version and
  documentation. Its [revision](#model-revision) grows by one, so every
  `ETag` given out for it before no longer matches.
* Everything inside is imported anew and **its ids may change**. A client
  that keeps ids across versions (a bookmark, a saved selection) should
  keep XMI identifiers instead, and turn them into ids with
  [`resolve`](#ids-by-xmi-identifier).
* [Created views](#created-views) are kept, pointed at the new ids
  (`changes.createdViews`); `changes.views` counts the source's views.
* **Changes made through the API since the last import are not
  overwritten unasked** (3.16.0, BL-57): a model that is not linked and was
  changed since its last import (or since it was made, for a model created
  through the API) is mastered here. Its replace is refused with `409` and
  `undoes`: how many changes, by whom, with which clients, and the newest
  ones. Send `overwriteChanges=true` to replace it anyway; the answer's
  `changes.undoes` then says what it undid, and so does a dry run.
  Changes of created views do not count, since a replace keeps them.
  Linking such a model to a file (`POST …/linked`, `PUT …/link`) asks the
  same; the updates of a linked model do not, since it takes no changes.
  The count comes from the record of changes: what `CHANGE_LOG_DAYS` has
  dropped is not counted. See [BROWSER_EDITING.md](BROWSER_EDITING.md).
* Besides, `expectedRevision=<n>`, the revision you last read, refuses the
  replace (`412`) if the model has another revision, or does not exist.
* The answer is `200`, with what changed, by XMI identifier:

```json
{ "model": { "id": 7, "xmiIdentifier": "id-…", "name": "…", "revision": 4 },
  "warnings": [],
  "changes": {
    "elements":      { "added": ["id-new"], "removed": ["id-gone"], "kept": 41 },
    "relationships": { "added": [], "removed": ["id-r1", "id-r2"], "kept": 52 },
    "views":         { "added": [], "removed": [], "kept": 6 } } }
```

* Since 3.10.0 (BL-36) each kind also has `addedItems` and `removedItems`
  (`{xmiIdentifier, type, name}`) and `changed`, the kept concepts that
  differ:

```json
"changed": [ { "xmiIdentifier": "id-crm", "type": "ApplicationComponent", "name": "CRM 2",
               "fields": { "name": { "before": "CRM", "after": "CRM 2" },
                           "properties": { "before": { "Owner": "Sales" }, "after": { "Owner": "Finance" } } } } ]
```

  The fields compared are `type`, `name`, `documentation`, `properties`
  (only the names that differ; a value in a language as `"Owner (en)"`)
  and, for relationships, `source` and `target` by XMI identifier.

* Without a model with that `xmiIdentifier`, the file is imported as a new
  model (`201`, `changes` is `null`). Without `replace`, a second copy is
  refused with `409`, unless `asNew=true` (see below).

The operation needs the role `admin`, like import and delete. On Windows:
`archimateapi.bat update MyModel.xml`.

### Models that share an identifier

A model copied by copying its file (`.xml`, `.archimate`) keeps the file's
`xmiIdentifier`. Since 2.10.0 several models may have it; the model's **id**
tells them apart.

* A plain import of a file whose model is already there is refused with
  `409`, and the error lists the models with that identifier; `sameName`
  marks those with the name of the file's model:

```json
{ "code": "CONFLICT",
  "message": "A model with xmiIdentifier 'id-…' already exists: model 7 'Shop' (revision 4). Replace it (replace=true) or import the file as a separate model (asNew=true).",
  "candidates": [ { "id": 7, "name": "Shop", "revision": 4, "sameName": true } ] }
```

* `asNew=true` imports the file as a **separate model** anyway (`201`). It
  keeps the file's identifier, so its export matches its file. Not with
  `replace`.
* With one model of that identifier, `replace=true` replaces it, as before.
  With several, say which one with **`modelId`**:
  `…/import?replace=true&modelId=9`; without it the answer is `409` with the
  `candidates`. The model must have the file's identifier.
* `POST /models` and `PUT /models/{id}` still refuse an identifier that
  another model has: only an import makes a copy.
* [Linked models](#archi-files-and-linked-models) are found by their file
  and id, never by the identifier alone.

On Windows: `archimateapi.bat import Copy.xml new`,
`archimateapi.bat update Copy.xml 9`.

### A dry run first

`dryRun=true` (since 2.4.0) runs the import, with or without `replace`,
with all its checks, and then rolls it back. Nothing is stored. The answer
is `200` with `"dryRun": true` and says what the import would do:

* `warnings`: what it would leave out;
* with `replace`, for an existing model: `changes`, and `model` as it would
  be, with its id and the revision it would get;
* for a file that would become a new model: `model.id` and `changes` are
  `null`;
* a file the import would refuse gets the same error (`409`, `412`, `422`,
  `400`).

To replace exactly the version you looked at, send the replace with
`expectedRevision` set to `model.revision - 1` of the dry run: if the model
was changed in between, the answer is `412` and nothing changes. The
ArchiMate Browser's import dialog works this way. On Windows:
`archimateapi.bat check MyModel.xml`.

A dry run takes as long as the import (a few seconds for a model of a
thousand elements) and, on MariaDB, uses up the auto-increment numbers it
inserted; nothing else is left behind.

Known import/export simplifications (full `<viewpoints>` catalogs, multiple
`<viewRef>` per node, non–Dublin-Core metadata vocabularies, text position
of node labels) are listed in the appendix of
[`IMPROVEMENTS.md`](IMPROVEMENTS.md).

---

## Archi files and linked models

Since 2.8.0 the API works with Archi's own `.archimate` files too, where
[Archi](https://www.archimatetool.com) is installed on the server. Archi
does the conversion, with its command line, so the mapping is Archi's own:

```
Archi -application com.archimatetool.commandline.app -consoleLog -nosplash
      --loadModel model.archimate --xmlexchange.export model.xml --xmlexchange.exportFolders
```

A conversion takes several seconds (Archi starts each time), and one runs at
a time. Without Archi (see `ARCHI_PATH`) the operations below answer `503`.

* **Import:** `POST /api/v2/models/import` also takes an `.archimate` file,
  with `replace` and `dryRun` as for an exchange file. A file Archi cannot
  read gets `422` with Archi's reason.
* **Export:** `GET /api/v2/models/{id}/export?format=archimate`. Lines without
  ends are left out, since Archi refuses them.

**Linked models.** A model can be linked to a file that the API reads itself,
on the server: an `.archimate` file, which Archi converts, or (since 3.1.0)
an exchange file, `.xml`, which is imported as it is and needs no Archi. An
`.xml` file that holds Archi's own format goes through Archi too. Either
way, the model is then updated from that file, by hand or
every so many minutes, and is **read-only**: every other change to it is
refused with `409`, because the next update would undo it. Since 3.16.0
(BL-58) the model says so: `master: "file"`; every other model answers
`master: "api"` (mastered here) and `editedSinceImport`, the changes made
through the API since its last import, which a replace would undo (BL-57).
Unlinking raises the model's revision, since its master changes. Unlinking makes it
editable again; deleting it is still possible. Since 3.15.0 [created
views](#created-views) are the exception: they may be made and changed on a
linked model, and its updates keep them.

* Only files below the folders of `LINKED_FILES_DIRS` can be linked, given
  as absolute paths; with nothing set, linking is off (`503`). Only the
  `admin` role links, changes and removes links.
* `POST /api/v2/models/linked` `{"path": "D:\\Models\\Shop.archimate", "intervalMinutes": 60}`
  imports the file and links the model: a new model, or the model already
  linked to the file, else the model with the file's XMI identifier, whose
  content is replaced. When several models have the identifier, the answer
  is `409` with them as `candidates`: link one with `PUT …/{id}/link`, or
  import the file as a separate model with `asNew=true`. A file is linked to
  one model at most.
* `PUT /api/v2/models/{id}/link` links an existing model to its file (the
  file must hold that model) or changes the interval; `DELETE` unlinks it.
* `POST /api/v2/models/{id}/link/update` updates the model now (`editor`).
  The file's SHA-256 is compared with the one of the last update first: an
  unchanged file is not read again (`status: unchanged`) unless
  `force=true`. An update replaces the model's content in one transaction,
  as a [replacing import](#replacing-a-model-with-a-new-version) does: the
  model keeps its id, its revision grows, and `changes` says what changed.
* `GET /api/v2/models/link-files` (3.20.0, `admin`) is for a picker of the
  file: without parameters the allowed folders, with `?folder=<absolute
  path>` that folder's sub-folders and `.archimate` and `.xml` files (size,
  modification time, `linkedTo`: the model linked to it), and `parent` while
  that is still allowed. Hidden entries are left out, at most 1000 entries.
* `GET /api/v2/models/{id}/link` shows the link and how the last check went
  (`lastStatus`: `updated`, `unchanged` or `failed`, with `lastMessage`), and
  when the next one is due; `GET /api/v2/models/links` lists all links.
* With `intervalMinutes`, a background thread of the API checks the file when
  it is due (`LINK_SCHEDULER`, `LINK_CHECK_SECONDS`). A failure is recorded in
  the link and tried again at the next interval.

The file must keep the model's identifier: a file that now holds another
model is refused. The command-line script has `link`, `refresh` and
`unlink`; the ArchiMate Browser has *Linked file…* and *Update from file*
in its model menu.

## Testing

```bash
pip install -r requirements-dev.txt
pytest                           # SQLite
```

```powershell
.\runtests.ps1 -MariaDbUrl mysql+pymysql://user:password@host:3306/some_scratch_db -WithClients
.\runtests.ps1 -SqliteOnly -WithClients          # without a MariaDB at hand
```

`runtests.ps1` is the check before a release, in place of a CI service (the
projects have no remote). It runs, and fails if any step fails:

1. **Lint:** `ruff check .` with `ruff.toml` (errors only: undefined,
   unused and redefined names, syntax).
2. **The suite on SQLite.**
3. **The migrations on MariaDB:** upgrade to head, down to base, and again,
   on the scratch database, which must be empty.
4. **The suite on MariaDB**, in the same scratch database; every table in
   it is dropped when the run ends.
5. **With `-WithClients`:** the suites of the ArchiMate Browser and the
   ArchiMate MCP server (`..\ArchiMateBrowser\runtests.ps1`,
   `..\ArchiMateMCP\runtests.ps1`). Both start the API from this folder, so
   a change here is tested against both clients.

It ends with a table of the steps, their result and time. An item of
[`PLAN.md`](PLAN.md) counts as done only when all of it passes. The MariaDB
URL can also come from the environment variable `TEST_MARIADB_URL`; the
real model's tests run when `REAL_MODEL_XML` is set or
`..\test_data\model.xml` exists. The whole run takes about 12 minutes,
most of it the API's suite.

**Load test** (3.12.0, `tests/load/run_load.py`, not part of the suite):
readers and writers on one model at the same time, against a running API.
It imports a file as a copy, then readers search, read elements and draw
views while writers rename with `If-Match`, set properties in the changes
endpoint, and make and delete elements. It reports per kind of request the
count, the median and 95th percentile answer times, `412` / `409`
refusals, errors and "database is locked", and reads every saved write back
(a value that is not there is a lost write). The copy is deleted at the end.

```powershell
python tests\load\run_load.py --url http://127.0.0.1:8000 --key <admin key>
python tests\load\run_load.py --url … --key … --file ..\test_data\model.xml --readers 10 --writers 5 --seconds 120
```

Run it on SQLite and on MariaDB with the same file to compare them.

The suite (`tests/`) runs against a throwaway SQLite file created fresh for
the session; every HTTP request goes through the real `app.database.get_db`
dependency (no mocking), and all tables are truncated between tests for
isolation. Coverage includes CRUD + validation-rule + cascade-delete checks
for every resource, all four `properties` owner scopes, and — using the
exchange files in `tests/fixtures/` (see Test models below) —
full import → export → re-import round-trips asserting exact entity-count
and tree-shape equality (elements, relationships, organizations, metadata,
views/nodes/connections/bendpoints, multi-value/multi-lang properties).

**A note on session-per-request**: earlier drafts of this suite tried to
share one SQLAlchemy `Session` (or several sessions bound to one shared
`Connection`, for transactional-rollback isolation) across every request in
a test. That surfaced a spurious `"Instance has been deleted"` error from
the organizations/nodes export code specifically because of the *shared
connection*, not because of a real application bug — two fully independent,
separately-committed sessions (i.e. real production behaviour) never
reproduced it. The fixture now gives every request its own real session via
the unmodified `get_db`, with cleanup by truncation instead — simpler, and
actually more faithful to how the app behaves in production.

### Running against MariaDB

`tests/conftest.py` honors a pre-set `DB_URL` (via `os.environ.setdefault`),
so the identical suite can run against MariaDB instead of the SQLite default:

```bash
DB_URL=mysql+pymysql://user:password@host:3306/some_scratch_db pytest
```

Point this at a scratch/throwaway database — the session-scoped fixture
calls `Base.metadata.drop_all()` at teardown, discarding every table. This
is how BL-5 (`IMPROVEMENTS.md`) was verified: the whole suite passes
unmodified against a real MariaDB 11.7 instance.

### Test models

* **`tests/fixtures/Synthetic_Model.xml`** is an invented model (a web shop,
  its ERP and a message broker; 30 elements, 31 relationships, 4 views) with
  one case for each rule the API relies on: junction chains, a relationship
  that ends on a relationship, a connection that ends on a connection, views
  in folders, drill-down links, non-ASCII names, and so on.
  `tests/fixtures/build_synthetic_model.py` generates it and lists the cases.
  To change the model, edit the script, run it, and commit both files; a
  test fails when they disagree.
* **A real model** can be used in addition, without committing it. Set
  `REAL_MODEL_XML` to the path of an exchange file; tests marked `real_model`
  then run, and are skipped otherwise.

  ```powershell
  $env:REAL_MODEL_XML = "C:\path\to\model.xml"; pytest -m real_model
  ```

### Results of the ArchiMate Browser

`tests/fixtures/parity/synthetic_parity.json` holds what the ArchiMate
Browser computes for the synthetic model: neighbourhoods, impact analyses,
expansion counts, nesting, folder contents and the property index. The graph
helpers of v2 are tested against it, case by case, so that they return what
the browser shows today (`tests/test_graph_parity.py` for the rules,
`tests/test_graph_helpers.py` and `tests/test_query_helpers.py` for the
endpoints).

The file is committed; the suite needs neither the browser nor Node.js. To
regenerate it, after a change to the synthetic model or to the browser's
rules:

```bash
python tests/fixtures/parity/build_parity.py --browser ../ArchiMateBrowser
```

This runs the browser's own JavaScript under Node.js on a temporary copy;
the browser's folder is only read.

Three sections are not regenerated: the folders, the folder of each element
and the property index. The browser asks the API for those since it became a
v2 client, so it has no rule of its own left to compare with; the file keeps
what the browser computed before. A checksum of the parts of the model they
depend on (folders, property definitions, the elements' properties) is
stored with them. When those parts of the synthetic model change, the
program stops, and the sections have to be updated by hand
(`tests/test_parity_fixture.py` checks the checksum).

### Tests that read the route table

Three test modules find their cases by reading the application's routes, so
a new endpoint is covered without anyone adding it to a list:

* `tests/test_roles.py` calls every operation with every role, and without
  a key.
* `tests/test_paging.py` checks the `limit`/`offset` bounds on every list
  endpoint, and that no handler declares its own.
* `tests/test_openapi.py` compares the routes with `xmi_oas.json`.

**Response times.** The tests marked `real_model` also check the time
limits of the v2 specification (200 ms for the statistics and for a search)
on the real model, on whichever database the run uses.

---

## Creating an install package

`createinstallpackage.ps1` builds a self-contained, deployable copy of the
application — source, migrations, vendored XSDs/docs, the skills for Claude
(`skills/`, 3.23.0), the OpenAPI spec, `deploy.ps1`, `README.md` and
`CHANGELOG.md`, and `MANIFEST.txt`, the list
of its files — with dev-only material (`tests/`,
`requirements-dev.txt`, the generator scripts of `docs/`, the working
documents `IMPROVEMENTS.md`, `API_IMPROVEMENTS*.md` and `PLAN.md`, caches,
`.env`, databases, git metadata) left out.

The Markdown files in the package (README, CHANGELOG, ...) link to files the
package leaves out, such as the working documents and the other projects'
files. The script rewrites those links to the same file in the project's
public repository on GitHub (`https://github.com/rnovicky/<project>`), so
that they work in an installation; links to files in the package stay
relative.

```powershell
.\createinstallpackage.ps1
```

This creates, under `dist/` by default, `ArchiMateAPI_<timestamp>.zip`:
the package, ready to copy to a target machine and unzip there. The folder
it is put together in is deleted afterwards (`-KeepFolder` keeps it).

The package of version 2.0.0 was built and tried in an empty folder on
2026-10-11, following the steps below: install, migrate, start, import a
model and read it back through `/api/v2`.

`<timestamp>` is `yyyyMMdd-HHmmss`. Useful parameters:

| Parameter | Default | Purpose |
| --- | --- | --- |
| `-OutputDir` | `dist` (under the project root) | Where the timestamped zip (and folder) are created |
| `-NoZip` | off | Skip zipping; only produce the folder |
| `-KeepFolder` | off | Keep the uncompressed folder next to the `.zip` |

### Installing and updating with deploy

Keep the API in one fixed folder, e.g. `C:\Apps\ArchiMateAPI`, and let
`deploy.ps1` (in every package since 3.0.0) install and update it there.
Unzip the new package anywhere, stop the API, and run from the unzipped
folder:

```bat
archimateapi.bat deploy C:\Apps\ArchiMateAPI
archimateapi.bat deploy C:\Apps\ArchiMateAPI start
```

or `.\deploy.ps1 -Target C:\Apps\ArchiMateAPI [-Package <the .zip>] [-Start]`.
An empty or missing folder gets a new installation (with `.env` from
`.env.example`: edit it before you start). An existing installation is
updated in place:

1. **Not while running:** the script stops when something answers on
   `HOST:PORT` of the installation's `.env`, or when a program started
   from the installation (its `.venv`'s Python) still runs.
2. **Backup:** the installation is copied to
   `C:\Apps\ArchiMateAPI.backup-<timestamp>`, without `.venv`. An SQLite
   database in the folder goes with it; one elsewhere is copied in. For
   MariaDB it only warns: back the database up yourself.
3. **Files:** the package's files replace the old ones. Your own files stay:
   `.env`, `api_keys.json`, databases, `.venv`, and anything you added.
   Files the old version installed and the new one lacks are deleted:
   `MANIFEST.txt` in the package lists its files. (An installation from a
   package without `MANIFEST.txt` is cleaned in `app/`, `alembic/`, `xsd/`
   and `docs/` only.)
4. **Settings:** `.env` is kept. Settings it has that `.env.example` does
   not name are commented out, with a note: the API refuses to start with a
   setting it does not know (e.g. `V1_SUNSET` after 3.0.0). Settings new in
   `.env.example` are listed.
5. **Python packages:** `requirements.txt` is installed into `.venv`.
6. **Database:** `alembic upgrade head`. If it fails, the message says how
   to go back to the backup.
7. **Skills for Claude** (3.23.0): the package's skills (the SQL skill
   archimate-db-sql) are copied to `%USERPROFILE%\.claude\skills`, replacing
   the copies there; `deploy.ps1 -NoSkills` leaves them.
   `archimateapi.bat skills` does it on its own, at any time.
8. **Done:** the old and new version, the CHANGELOG entries in between, and
   the backup's folder (delete it once the new version works). With `start`,
   the API is started in a window of its own.

A package older than the installation is refused (`-Force` installs it
anyway).

### Installing by hand

On the target machine, on Windows: unzip the package and run
`archimateapi.bat install`, which does the steps below and starts the
API in the package's own folder. By hand:

```bash
# unzip ArchiMateAPI_<timestamp>.zip, then:
cd ArchiMateAPI_<timestamp>
python -m venv .venv
.venv\Scripts\activate           # Windows — source .venv/bin/activate on macOS/Linux

pip install -r requirements.txt

copy .env.example .env           # Windows — cp on macOS/Linux
# edit .env: set DB_URL (SQLite or MariaDB) and a real API_KEY

alembic upgrade head             # creates/migrates the schema
python -m app                    # listens on HOST:PORT from .env
```

No files outside the package are required — `xsd/` (XSD validation) and
`docs/` (format/DB-design reference) are bundled in, and `xmi_oas.json` is
served directly by the app. See Quick start above for the equivalent
development setup, and Configuration for `.env` details.

---

## Development notes

- **Adding a table**: create the ORM model in `app/models/`, register it in
  `app/models/__init__.py`, write an Alembic migration
  (`alembic revision -m "..."`, then hand-edit — this project writes
  migrations by hand rather than via `--autogenerate`, to keep full control
  over constraint names and `ondelete` behavior), add Pydantic schemas in
  `app/schemas/`, and a router in `app/routers/` registered in `app/main.py`.
  `tests/test_migrations.py` fails if the migration and the ORM model
  disagree.
- **camelCase**: all schemas extend `AppBaseModel` (`app/schemas/common.py`),
  which sets `alias_generator=to_camel` + `from_attributes=True` +
  `populate_by_name=True`. Routers return `JSONResponse(content=schema.model_dump(by_alias=True, mode="json"))`
  via the `make_response()` helper in `app/routers/_utils.py` — FastAPI's
  default `response_model=` serialization does **not** honor aliases, hence
  the explicit `JSONResponse` construction throughout.
- **Cascade deletes**: ORM relationships use `passive_deletes=True` +
  `ondelete="CASCADE"`/`"SET NULL"` at the FK level, so deletes cascade in the
  database, not in Python. When adding a new owned collection, mirror this
  pattern rather than deleting children in application code.
- **Adding an endpoint**: four things apply to every new endpoint, and a test
  fails for each one that is forgotten.
  - *Description*: add it to `xmi_oas.json`, with its full path
    (`/api/v2/...`).
  - *Role*: reading needs `reader` and changing needs `editor`, decided by
    the HTTP method. An exception goes into `_ROLE_OVERRIDES` in
    `app/auth.py`, and into `expected_role` in `tests/test_roles.py`. A
    read-only endpoint that uses `POST` is such an exception; the graph
    helpers are listed there.
  - *Paging*: a list endpoint takes `p: Paging = Depends(paging)` from
    `app/routers/_utils.py`, never its own `limit`/`offset`, and orders its
    query by `id` (or `sort_order`, then `id`).
  - *Revision*: a handler that changes a model or its content calls
    `bump_revision(db, model_id)` before it commits.
- **Where a handler goes**: the CRUD of a part of a model into its module in
  `app/routers/`, everything else (helpers, import and export, search) into
  `app/routers/v2/`. `app/main.py` includes both under `/api/v2`.
- **Adding a migration**: write it by hand, then
  - run `python docs/generate_reference_sql.py --mariadb <url of an empty
    scratch database>` and commit the two regenerated SQL scripts;
  - run the migration on MariaDB as well, in both directions. The automated
    migration tests (`tests/test_migrations.py`) use SQLite only;
  - update the SQL skill, `skills/archimate-db-sql/`: its column reference
    (`references/schema.md`), the recipes the change touches, and the
    revision on its *Schema* line; then reinstall it (`skills\install.ps1`;
    an installation gets it with `deploy`, or `archimateapi.bat skills`).
    `tests/test_sql_skill.py` fails until the skill names the new head
    revision and lists the new columns, and runs its queries on SQLite and
    MariaDB.

  Three rules come from migrations that failed on one of the two databases:
  create CHECK constraints with `batch_op.create_check_constraint`, not
  `table_args`; drop a foreign key before the index and column it depends on;
  in a batch block, drop an index explicitly before dropping its column. Add
  columns with plain `op.add_column` and use at most one batch block per
  table. `0004_v2.py` shows all of them.
- **Tests**: run `.\runtests.ps1` (see Testing section above) before
  committing any change to `app/`. Add new test cases alongside new
  endpoints/behaviour rather than relying on manual smoke-testing.

## License

MIT, see [LICENSE](LICENSE). Third-party code keeps its own licence (the ArchiMate exchange-format XSDs in `xsd/` are The Open Group's).
