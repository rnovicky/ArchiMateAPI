# Changelog

## 3.30.0 (2026-12-09)

For the ArchiMate Browser 2.38.0.

* **The search takes a selection** in the language of recipe scripts:
  `GET /models/{id}/search?select=…` with what follows `for each`, e.g.
  `BusinessService, ApplicationService in layer Business where @Owner =
  "Sales" and not @Retired`. It may also start with `where`, `in` or a
  condition (`@Owner and type = Node`), which select among all elements. It
  fills the elements group, by name, paged as usual; `elementTypes` and
  `layers` narrow it further. It does not go with `q`, `property` or
  `properties`; a selection that cannot be read answers 422 with the column
  and the problem, a misspelt type or property suggesting the right one.
* **The list of recipe scripts counts a live template's diagrams:**
  `diagrams` (how many it makes from the model now) and `ok` (false when the
  model no longer fits it).

## 3.29.0 (2026-11-30)

For the ArchiMate Browser 2.37.0 and the MCP server 1.18.1.

* **`only where` with and / or** in recipe scripts: `only where @Owner =
  "Finance" and @Cost or not @Owner`. AND binds tighter than OR; there are no
  brackets. The recipe link writes the conditions after the first as `fa:`
  (and) and `fo:` (or) after `f:` in `p=`; reading a recipe as a script gives
  them back.
* **`incoming none` / `outgoing none`** under a neighbourhood: that side is
  not walked (both none is an error).
* **`properties` in the graph helpers** (neighbourhood, subgraph, impact,
  expansion counts, and the element sets of the reports): groups of property
  conditions, an element meeting every condition of at least one group, as
  the search's `properties`. With `property` as well, both must hold.

## 3.28.0 (2026-11-28)

For the ArchiMate Browser 2.36.0 and the MCP server 1.18.0.

* **Deleting all the recipes a script made:** `POST
  /models/{id}/recipe-scripts/delete-recipes` with the script's name, e.g.
  after running a wrong script. It deletes the views whose `script` is that
  name (a recipe detached from the script stays) through the changes service,
  so the revision goes up and the record of changes has them. `forget: true`
  also forgets the kept text; `expectedRevision` refuses a changed model (409,
  `REVISION_MISMATCH`). Role editor; allowed on a model linked to a file too.
* `xmi_oas.json` is written in the layout of
  `docs/generate_openapi_examples.py` again (3.25.0 had expanded it).

## 3.27.0 (2026-11-28)

* **Two more placeholders in recipe scripts:** `{id}`, the element's id in
  the API, and `{xmi}`, its XMI identifier (also written `{xmi identifier}`,
  `{xmiIdentifier}` or `{identifier}`), next to `{name}` and `{type}`. Case
  does not matter: `{Id}` works too. For example `diagram "{name} ({xmi})"`.

## 3.26.0 (2026-11-28)

For the ArchiMate Browser 2.35.0 and the MCP server 1.17.0.

* **Live templates:** `POST …/recipe-scripts` keeps a recipe script without
  running it (checked first; a script with errors answers 422,
  `SCRIPT_ERRORS`). With `live: true`, the default, it is a live template:
  it makes no views, and its diagrams are worked out from the model as it is
  whenever they are asked for. New elements that match appear without a run.
  * `GET …/recipe-scripts/{id}/recipes` gives a kept script's diagrams now.
    When the model no longer fits it (an element it names was renamed), the
    answer is `ok: false` with its errors.
  * `live: false` keeps a script to run later (before, only a run kept it).
  * A live template may not share its name with a script that made recipes
    (409, `SCRIPT_HAS_RECIPES`). Running a kept script makes its recipes and
    ends it being live.
  * `GET …/recipe-scripts` says which scripts are live (`live`), migration
    0015. Keeping a script is not a change of the model's content: its
    revision stays.

## 3.25.0 (2026-11-27)

For the ArchiMate Browser 2.34.0 and the MCP server 1.16.0.

* **A recipe edited as a script:** `GET …/views/{id}/recipe-script` writes a
  recipe back as the script of one diagram: a `diagram` block with what it
  shows and its options. Compiling it gives the same recipe (`sameRecipe`).
  * Elements are named by name where the name is unique, else by type and
    name, else by identifier.
  * What a script cannot say is listed in `gaps`: positions moved by hand
    (`m=`), notes, the Layout panel's layering and placement. An explore
    diagram cannot be written as a script at all (`script` is null). A
    documentation of several lines stays out of the script and is kept
    (`documentationInScript` false).
  * `POST …/views/{id}/recipe-script/check` (role reader) says what saving it
    would change: name, documentation, recipe. `PUT …/views/{id}/recipe-script`
    (role editor) saves it into the view, which keeps its id and links.
    `expectedVersion` refuses a recipe changed since it was read (412).
  * A recipe made by a recipe script answers 409, code `MADE_BY_SCRIPT`, since
    the script's next run would set it back; `detach: true` saves it and takes
    it from the script. `madeBy` in the GET names the script, its kept text
    and the line of the diagram.
  * The script of one recipe is a diagram block alone: `script` and `for each`
    are refused there.
* **Kept recipe scripts:** every run of a recipe script keeps its text with
  the model (`recipe_scripts`, migration 0014), also a run that changes no
  recipe; the run's answer gives `storedScriptId`.
  * `GET …/recipe-scripts` lists a model's scripts: the kept ones, and the
    ones whose recipes are there without a kept text (last run before 3.25.0).
  * `GET …/recipe-scripts/{id}` gives the text. `DELETE` forgets it; the
    recipes stay, and the next run keeps the text again. Allowed on a model
    linked to a file too.
  * The texts go with their model: deleted with it, and part of its export as
    an SQLite database.
* **`folder #<id>`** in a script names a folder without an identifier by its
  id, as the Browser's links do.

## 3.24.0 (2026-11-27)

For the ArchiMate Browser 2.33.0.

* **A neighbourhood with relationship types per direction:** `POST
  …/graph/neighbourhood` takes `incomingTypes` and `outgoingTypes`, the
  relationship types followed from target to source and from source to
  target, at every step. For example, every incoming relationship but
  outgoing only Serving and Realization: `{"seeds": [459], "outgoingTypes":
  ["Serving", "Realization"]}`.
  * `null` (the default) follows every type; `[]` follows none in that
    direction.
  * They narrow the walk only: the relationships returned among the elements
    reached are not narrowed (`relationshipTypes` still does that), and
    neither are the `filtered` counts.
  * `incomingTypes` with `direction: "out"`, or `outgoingTypes` with
    `direction: "in"`, is refused with 422.
* **Recipe scripts:** a small language that makes the recipes of many
  diagrams at once, e.g. *a diagram for each business service with Status XY,
  with every incoming relationship and outgoing Serving and Realization*. It
  is described in [RECIPE_SCRIPTS.md](RECIPE_SCRIPTS.md), which is new in the
  install package.
  * `POST …/recipe-scripts/check` is a dry run (role reader). It reports every
    problem with its line and a suggestion ("did you mean BusinessService?"),
    and the recipes the script would make: new, changed or unchanged, and the
    obsolete ones an earlier run made.
  * `POST …/recipe-scripts/run` makes and updates them in one transaction
    (role editor). `deleteObsolete` also deletes the obsolete ones. A script
    with errors changes nothing: 422, code `SCRIPT_ERRORS`, the report in
    `details`.
  * Running a script again updates its own recipes instead of making them
    twice: views have `script` and `scriptKey` (migration 0013), which a
    replace of the model keeps.
  * A run sends the model's revision with its changes (`expectedRevision`),
    so that an API with `REQUIRE_IF_MATCH` takes its updates and deletes.
  * A `for each` stops at 50 elements unless it says `max`; a script makes at
    most 1000 recipes.
* **The changes service** takes a hook called before the commit
  (`changes.apply(…, before_commit=…)`), which the scripts use to tag the
  views they make in the same transaction.
* **The SQL skill** describes revision 0013.

## 3.23.1 (2026-11-27)

No change to the API itself.

* **Install package:** links in its Markdown files (README, CHANGELOG,
  ACCESS_RIGHTS) to files it leaves out, such as `CREATED_VIEWS.md`,
  `PLAN.md`, the multi-user epic's documents and the Browser's and MCP
  server's READMEs, now point to the same file on GitHub
  (`createinstallpackage.ps1`). Links to files in the package stay relative.

## 3.23.0 (2026-11-20)

No migration. For the ArchiMate Browser 2.31.0 and the ArchiMate MCP server
1.14.0.

* **Views of the model's source are renamed and deleted** on a model
  mastered here (not linked to a file), like any item: `PUT …/views/{id}`
  changes their `name`, `documentation` and `viewpoint` (another field
  answers `409`), `DELETE …/views/{id}` deletes them with their folder
  entries, and drill-down links to them are cleared. The changes endpoint's
  `updateView` and `deleteView` do the same. What a source view shows (its
  nodes, connections, content, properties) is still never changed. On a
  model linked to a file a source view comes from that file and is changed
  there (`409`, as before). A replace of the model from a file that has the
  view brings it back.
* **The install package holds the skills** (`skills/`, the SQL skill
  archimate-db-sql). `deploy.ps1` installs them into
  `%USERPROFILE%\.claude\skills` after an install or update (`-NoSkills`
  leaves them), and `archimateapi.bat skills` installs or updates them at any
  time. `deploy.ps1` is the same in all three packages: the step runs for a
  package that has `skills\install.ps1`.

## 3.22.0 (2026-11-20)

Migration **0012**. For the ArchiMate Browser 2.30.0 and the ArchiMate MCP
server 1.13.0.

* **Recipes:** a created view may hold the *recipe* of a generated diagram
  instead of a drawing: `views.recipe`, the parameters of an ArchiMate
  Browser link (`d=`, and `f=`, `p=`, `n=`, `lo=`, `m=` when given). Items
  are named in it by XMI identifier, so it survives a replace of the model.
  The Browser draws the diagram again from the model whenever the recipe is
  opened. See [CREATED_VIEWS.md](CREATED_VIEWS.md), *Recipes*.
  * `POST …/views` and the changes endpoint's `createView` take `recipe`
    (not with `content` or `basedOn`). A whole link is stored as its
    parameters, without `model=`, the selection and `vn=`. A recipe must
    draw a generated diagram (`d=`, not a stored view `d=v~…`), names each
    parameter once and is at most 8000 characters; otherwise `422`.
  * `PUT …/views/{id}` and `updateView` change a recipe's `recipe`; a view
    that is not a recipe answers `409`. Content written to a recipe (`PUT
    …/views/{id}/content`) answers `409`.
  * Views answer `recipe` (null for every other view). Recipes are renamed,
    deleted, versioned, recorded in the history and kept by an update from
    the source like every created view.
  * **The export** leaves recipes out, also with `include=created`: the
    exchange format has no place for them. The snapshot and the SQLite copy
    hold them.
* **Docs:** the reference SQL scripts, the database description and the SQL
  skill (`skills/archimate-db-sql`, revision 0012) name the new column.

## 3.21.0 (2026-11-09)

No migration. For the ArchiMate Browser 2.29.0 and the ArchiMate MCP server
1.12.0, which now send a version with every change of an existing item.

* **Whether a version is required:** `GET /auth/me` answers
  `requireIfMatch`, true when the API runs with `REQUIRE_IF_MATCH=true` and
  so refuses (`428`) a `PUT` or `DELETE` of an item without `If-Match`, and
  an operation of the changes endpoint on an existing item without
  `expectedVersion` (or `expectedRevision` for the request). The MCP
  server's `api_status` shows it.
* **Tests:** the suite and `docs/generate_openapi_examples.py` set
  `REQUIRE_IF_MATCH=false` themselves, so that the `.env` of a working copy
  with it on no longer makes writes of the tests fail; the tests that need it
  on set it.

## 3.20.0 (2026-11-06)

No migration. For the ArchiMate Browser 2.28.0.

* **The files that can be linked, one folder at a time:** `GET
  /models/link-files` lists the folders `LINKED_FILES_DIRS` allows; with
  `?folder=<absolute path>` a folder's sub-folders and its `.archimate` and
  `.xml` files, each with its size, modification time and `linkedTo` (the
  model linked to it), and `parent` while that is still allowed. Hidden
  entries are left out; at most 1000 entries (`truncated`). Outside the
  allowed folders `403`, no such folder `404`, linking off `503`. Role
  `admin`, as linking is. The Browser's link dialog picks the file with it.
* **A diagram of the whole model:** `POST …/graph/subgraph` takes
  `allElements: true`, every element of the model, narrowed by the usual
  filters.
* **Property searches with AND and OR:** `GET …/search?properties=<JSON>`
  takes several property conditions, a list of groups each of conditions
  `{name, op, value}`: an item passes when it meets every condition of one
  group, e.g. (Owner = Sales AND Cost is set) OR Status is not set. At most
  10 groups of 10 conditions; not together with `property`.

## 3.19.0 (2026-10-30)

No migration. For the ArchiMate Browser's offline copy of a part of a model
(its BR-24).

* **The snapshot of a part of a model:** `GET …/snapshot?folder=<id>` and/or
  `&view=<id>` (repeatable). It holds what is filed in the folder and below
  it, the views and the elements and relationships they show, the ends of
  every kept relationship, and the relationships among the kept elements;
  the folder tree keeps the folders on the way to what is kept. `stats` and
  `propertyIndex` are counted over the part; `quality` is the model's
  report restricted to the part. `scope` (`folderId`, `viewIds`) names it.
  A folder or view of another model is `404`. Without the parameters the
  snapshot is the whole model, as before.

## 3.18.0 (2026-10-30)

No migration. BL-55: MariaDB as fast as SQLite under load.

* **MariaDB's C driver:** `mysqlclient` is installed with the API on Windows
  (a wheel; elsewhere it needs the MariaDB client library and is installed
  by hand). With `DB_URL=mysql+mysqldb://user:password@host:3306/db?charset=utf8mb4`
  the load test (real model's size, 10 readers, 5 writers) served **82
  requests/s instead of 57** with PyMySQL, writes in half the time; 0
  errors, 0 lost writes; the suite passes on it. `mysql+pymysql://` keeps
  working; to switch, change `DB_URL` in `.env` and restart.

## 3.17.1 (2026-10-30)

Stage 3 closed with the load test (`EPIC_STAGE3_DECISIONS.md`, Measured).

* **Change events come sooner under load:** 0.8 s after the change instead
  of 2.7 s (median; 10 readers, 5 writers, 20 streams, SQLite). The reader
  of the record of changes read the last 200 entries again on every pass,
  with all their columns; each row waited for its turn at the interpreter,
  so a pass took a second. It now reads only the new entries and the ids
  still missing between them (MariaDB commits out of order; looked for
  again for 30 s), only the columns an event needs, and makes each event's
  text once for all its listeners.
* The load test holds change-event streams open with `--listeners N` and
  reports the events each received and how late.

## 3.17.0 (2026-10-30)

No migration. Stage 3 of the multi-user epic, "fresh readers" (the
decisions: [EPIC_STAGE3_DECISIONS.md](EPIC_STAGE3_DECISIONS.md), U1 to U7).

* **Change events (MU-14):** `GET /api/v2/events`, server-sent events that
  tell what changes in the models as it happens. One `change` event per
  transaction (the model, its revision, the first change, `count`, the
  first 20 changes); who made it (user, client, request id) for the role
  editor only, as in `…/history`. `?model=` limits the stream to some
  models; changes of a model as a whole reach every stream. Resuming with
  `Last-Event-ID` gives what came since, or one `reset` event. A
  keep-alive comment every 25 s.
* The events come from the record of changes, read about once a second
  while anyone listens: every writer is seen, also the updates of linked
  models and another process on the same database, and only what was
  committed.
* New settings: `EVENTS`, `EVENTS_POLL_SECONDS`, `EVENTS_KEEPALIVE_SECONDS`,
  `EVENT_STREAMS_PER_KEY`, `EVENT_STREAMS_MAX` (beyond: `503` with
  `Retry-After`).
* Unlinking a model is recorded (op `unlink`), so that the events tell it.
  It does not count as an edit for BL-57.
* `python -m app` ends open streams on Ctrl+C instead of waiting for them,
  and gives other requests 5 seconds to finish.

## 3.16.0 (2026-10-29)

No migration. For editing in the ArchiMate Browser (BR-11; the design and
its decisions: [BROWSER_EDITING.md](BROWSER_EDITING.md)).

* **A replace does not undo changes unasked (BL-57).** A model that is not
  linked and was changed through the API since its last import (or since it
  was made) is replaced from a file only with `overwriteChanges=true`;
  without it the answer is `409` with `undoes`: the number of changes, the
  users and clients who made them, the newest ones. A dry run and the
  answer of a replace that undid them say the same in `changes.undoes`; the
  record of changes notes `undid`. Linking such a model to a file asks the
  same (`overwriteChanges` on `POST …/linked` and `PUT …/link`). Changes of
  created views do not count; a linked model's updates are not concerned.
  Until now such a replace overwrote the changes without a word, unless the
  caller sent `expectedRevision`.
* **The master of a model (BL-58):** a model answers `master`: `file` for
  a model linked to a file (updated from it, read-only), `api` for one
  mastered here (made through the API, or imported and kept here); and for
  the latter `editedSinceImport`, the changes a replace would undo. Also in
  the model list, the import's answer and the snapshot. Unlinking a model
  raises its revision, so that a cached answer does not keep its old master.

## 3.15.0 (2026-10-29)

Migration `0011`: `views.origin` and the columns of created views. Every
view there is becomes a source view.

* **Created views (BL-56).** The first writes over a read-only source, for
  the ArchiMate Browser's *Save as view* and the MCP server's views
  (MCP-28). The design and its decisions: [CREATED_VIEWS.md](CREATED_VIEWS.md);
  the README's [Created views](README.md#created-views).
  * A view is a *source view* (from the model's file) or a *created view*
    (made through the API). Views answer `origin`, and a created one also
    `basedOn`, `createdBy`, `createdAt`, `contentRevision` and `lost`.
    `GET …/views?origin=`, `views.created` in `…/stats`.
  * **No client changes a source view** any more, on any model: `409`.
    Until now the views of a model that was imported, not linked, could be
    changed.
  * `POST …/views` makes a created view, with `content` (its nodes and
    connections, in one transaction) and `basedOn`; `xmiIdentifier` may be
    left out. `PUT …/views/{id}/content` replaces what it shows, with
    `If-Match`. The content's connections must join what shows their
    relationship's own ends. One entry in the record of changes per save.
  * A **linked model** takes created views: they are the exception to its
    read-only rule, in the single endpoints and in `/changes`.
  * **An update from the source keeps them**, pointed at the new ids by XMI
    identifier: what is gone is taken out and listed in `lost`, in
    `changes.createdViews` (dry runs too) and in `warnings`; a created view
    the file now holds is adopted. `changes.views` now counts the source's
    views only.
  * The **export** holds source views only; `include=created` adds the
    created ones, in their own folder and with a property that marks them.
  * `/changes`: `createView`, `updateView`, `deleteView`.
  * A created view is not filed in folders; it may have drill-down links, which an update keeps
    while the view they open is there.

## 3.14.0 (2026-10-29)

No migration.

* **A model's snapshot:** `GET /models/{id}/snapshot` answers everything
  about a model in one response, from one state of the database: the model,
  all elements and relationships (complete, with properties), the views with
  their nodes and connections, the folder tree, property definitions, model
  properties, metadata, statistics, the property index and the quality
  report. Each part is what its own endpoint returns (a test checks it). It is what the ArchiMate
  Browser's offline copy (Browser 2.20.0) is made from; a reader key may take
  it. A model of about a thousand elements and 70 views gives about 3 MB.

## 3.13.2 (2026-10-27)

No migration. Fixes found by the MariaDB run of BL-53 (MariaDB 11.7).

* **Fix: on MariaDB, writers of the same model failed when they came at
  the same time.** In the load test (10 readers, 5 writers) about a fifth
  of the requests failed: writes with `500` ("Record has changed since last
  read", MariaDB's error 1020, and deadlocks, 1213), and requests on the
  same connections without an answer. MariaDB 11.6 and later refuse a write
  of a row that changed after the transaction's snapshot
  (`innodb_snapshot_isolation`), and every write changes the model's row
  (its revision). A request that may write now locks its model's row first,
  as SQLite's `BEGIN IMMEDIATE` does for the whole database: the writers of
  a model take turns, the other models and every reader go on beside them.
  Load test afterwards: 0 errors, 0 lost writes. SQLite is unchanged.
* **Fix: on MariaDB, the first requests after a quiet night failed.**
  MariaDB closes connections idle for longer than its `wait_timeout` (8
  hours by default), and the API used each such connection once more: up
  to five requests failed, `/health` said the database was unavailable.
  Connections are now tried before use and renewed after an hour.
* **Fix: going back below migration `0008` failed on MariaDB** (BL-53):
  it dropped the index of `api_keys.user_id` before the table, which
  MariaDB refuses while the foreign key needs the index (error 1553). The
  table is now dropped with its index. Upgrades were not affected.

## 3.13.1 (2026-10-26)

Needs the migration `0010` (`archimateapi.bat migrate`; `deploy.ps1` runs
it).

* **Search under load** (BL-54): on a model of the real one's size, with 10
  readers and 5 writers, a search took 1.9 s (median); now 207 ms. The time
  went into the interpreter, not the database: the predicates called
  Python's `casefold` from SQL for every row, and each call waited for its
  turn among the request threads.
  * **Folded copies of the searched texts** (migration `0010`):
    `name_folded` and `documentation_folded` on elements, relationships and
    views, `value_folded` on property values, kept on every write. The
    search, the `name` filter of the element and relationship lists and the
    property filters compare these inside the database. The answers and the
    record of changes do not show them.
  * **A 1 ms switch interval** of the interpreter (`python -m app`): every
    request that reads many rows waits less for its turn; the load test
    served 82 instead of 70 requests per second.

## 3.13.0 (2026-10-26)

* **Hide rules in the graph helpers' filters:** `hideRelationships` on the
  neighbourhood, the subgraph and the expansion counts leaves out
  relationships by their type and the types of their ends, e.g.
  `{"type": "Flow", "sourceType": "Node", "targetType": "Node"}` or only
  `{"sourceType": "ApplicationService"}`. A field not given matches any;
  `Relationship` as an end type matches an end that is a relationship. For
  the Browser's diagram filter (2.17.0).
* **A model as an SQLite database:** `GET /models/{id}/export?format=sqlite`
  gives a new SQLite file with the API's own schema (stamped with the
  current migration) holding this model only, with its ids: elements,
  relationships, properties, folders, metadata, views with nodes,
  connections and bendpoints. Users, keys, the record of changes and links
  to files are left out. It opens in any SQLite tool, and an API can use it
  as its database.

## 3.12.0 (2026-10-26)

Stage 2 of the multi-user epic, "safe concurrent writes"
(`EPIC_STAGE2_DECISIONS.md`), the API's part. Needs the migration `0009`
(`archimateapi.bat migrate`; `deploy.ps1` runs it).

* **Every item has a version** (MU-7, T1, T2): elements, relationships,
  views, nodes, connections, folders, property values, property definitions
  and metadata blocks answer `version`, a hash of their JSON (for elements,
  relationships and views with their property values), also as the
  `ETag` of the item's answer. No column holds it: nothing to migrate,
  nothing a write has to raise. Setting the same values again keeps it.
* **`If-Match` on every PUT and DELETE of an item** (T4): with the version
  the client read, a write of an item that changed since is refused with
  **`412 PRECONDITION_FAILED`** and nothing changes. The answer holds the
  item as it is now (`current`) and its last change from the record of
  changes (`lastChange`: who, when, with which client, which fields from
  what to what), so a client can show the difference at once (T5). The
  model itself is checked by its revision (`If-Match: "12"`); `GET` and
  `PUT /models/{id}` answer it as their `ETag`.
* **`expectedVersion` per operation of the changes endpoint**: for
  `updateElement`, `deleteElement`, `updateRelationship`,
  `deleteRelationship`, `updateFolder`, `deleteFolder`, and the owner's
  version for `setProperty`, `removeProperty` and `fileItem`. All are
  compared before the first operation runs, so an earlier operation of the
  same request on the item does not count as someone else's change.
* **Optional** (T3): a write without a version goes ahead as before.
  `REQUIRE_IF_MATCH=true` refuses it (`428 PRECONDITION_REQUIRED`); in the
  changes endpoint `expectedRevision` covers the whole request.
* **Property definition names are unique per model, in the database**
  (T10, migration `0009`): two writers creating one name at the same moment
  (`setProperty` with a new name) cannot both succeed, also on MariaDB. The
  migration stops, with a list, when a model has two definitions of one
  name; an import of such a file is refused (`422`), and `POST` / `PUT
  /property-definitions` of a name that is taken answers `409`.
* CORS allows the header `If-Match`. Error bodies of `412` and `428` have
  the codes `PRECONDITION_FAILED` and `PRECONDITION_REQUIRED` (the `412` of
  `expectedRevision` used to say `ERROR`).
* **Fix (3.11.0):** deleting or changing a node or connection with a font
  size failed with `500`: the record of changes could not store the
  decimal value.
* **One transaction per request on SQLite** (found by the load test): the
  driver began a transaction only before a write, so the reads of one
  request could see different states of the database (a search could fail
  with `500` when an element was deleted between its two queries), and a
  check and the write after it (`If-Match`, a name that is taken) were two
  steps another writer could come between. Now a request that only reads
  sees one state of the database, and one that may write holds SQLite's
  write lock from its first read to its commit (`BEGIN IMMEDIATE`; others
  wait up to the busy timeout). On MariaDB the checked item's row is locked
  (`SELECT … FOR UPDATE`) until the commit.
* **The key lookup no longer holds up the server** (found by the load
  test): authentication read the database on the event loop, so a request
  waiting for the database stopped all others for up to 10 s.
* **The load test** (T9, `tests/load/run_load.py`): readers and writers on
  a copy of a model, with answer times, refusals, errors and a read-back of
  every write; see [Testing](README.md#testing). On SQLite, the real
  model's size, 10 readers and 5 writers for 60 s: about 60 requests per
  second, no errors, no lost writes.

## 3.11.1 (2026-10-26)

* **The record of a model is its own** (fix of 3.11.0): SQLite gives the id
  of a deleted model to the next model, and the entries of the deleted one
  stay. `GET /models/{id}/history` now shows only the entries of the model
  that has the id (after the last `deleteModel` entry), or, for an id
  without a model, those of the model deleted last.
* For the history of one item, `xmiIdentifier` is the reliable filter: a
  replace gives every concept a new id, and an id may be given again after a
  deletion. The Browser (2.14.0) and the MCP server (1.7.1) use it.

## 3.11.0 (2026-10-26)

Stage 1 of the multi-user epic, "who and when" (`EPIC_STAGE1_DECISIONS.md`),
the API's part. Needs the migration `0008` (`archimateapi.bat migrate`;
`deploy.ps1` runs it).

* **Users and their keys in the database** (MU-1): a user has a name, a
  display name and a role (`reader`, `editor`, `admin`) and one or more keys,
  each with a label ("Browser", "MCP on laptop"), an optional expiry date,
  the time it was last used, and a revocation time. Read at every request:
  a revoked key, an expired key and the key of a disabled user are refused
  at once (`401`, with the reason). Managed by admins with
  `/api/v2/admin/users` and `/api/v2/admin/keys`, or on the server with
  `archimateapi.bat keys …` (`python -m app.keys`: `users`, `add-user`,
  `add-key`, `rotate`, `revoke`, `disable`, `enable`, `set-role`, `import`).
  A key is shown once, when it is made; only its SHA-256 digest is kept.
* **`API_KEY` and `API_KEYS_FILE` keep working** as before; `keys import`
  turns the file's entries into users of the database when you wish.
* **`GET /auth/me`** also says where the key is (`source`), its label, the
  user's display name, its expiry and `expiresSoon` (within 14 days).
* **The record of changes** (MU-16): every change to a model's content is
  recorded, one entry per item (element, relationship, view, node,
  connection, folder, filing, property, property definition, metadata,
  model), with the fields before and after, the user, the key's label, the
  client (header `X-Client`) and the request's id, in the transaction of
  the change: a change that rolls back leaves no entry. An import or replace
  is one entry with its counts, deleting a model one entry. Kept for ever,
  or `CHANGE_LOG_DAYS` days. Read with **`GET /models/{id}/history`**
  (filters: kind, item, XMI identifier, user, operation, time; role
  `editor`), also for a deleted model.
* **Request ids and log lines that name the user** (MU-24): every answer has
  `X-Request-Id` (the caller's, when it sends a safe one), error bodies have
  `requestId`, and the log has one line per request with the user, the key's
  label, the client and the id (`REQUEST_LOG`, on by default; it replaces
  uvicorn's access line). Every other log line of a request ends with the
  user and the id. An unexpected error is now logged with its traceback.
* `docs/create_mariadb.sql` still shows revision 0007: it is regenerated
  only against a MariaDB server (`python docs/generate_reference_sql.py
  --mariadb <url>`); until then its test fails.

## 3.10.0 (2026-10-25)

* **Folders in the changes in one transaction** (BL-52): the operations
  `createFolder` (below a folder or at the top level), `updateFolder`
  (label, documentation, move with everything in it; `"parent": null`
  moves it to the top level) and `deleteFolder` (an empty folder, or with
  `moveContentsTo` after moving its entries; elements, relationships and
  views are never deleted). A folder made earlier in the request is named
  by its `ref`: `parent`, `folder`, and the new `folderRef` of
  `createElement`, `createRelationship` and `fileItem`. Two folders of one
  label in one place are refused (`409`), as is a move below itself
  (`422`). For the MCP server's `apply_changes` (MCP-25).
* **A replace says what it changes by name** (BL-36): `changes` of a
  replace, its dry run and the update of a linked model have, per kind,
  `addedItems` and `removedItems` (`xmiIdentifier`, `type`, `name`) and
  `changed`: the kept concepts whose type, name, documentation, properties
  or ends differ, with `before` and `after` per field. `added`, `removed`
  and `kept` stay as they were. For the Browser's preview (BR-16).

## 3.9.0 (2026-10-25)

* **Changes in one transaction** (BL-13): `POST /models/{id}/changes` takes
  up to 1000 operations on the content of a model (create, update and
  delete elements and relationships, set and remove properties, file items
  in folders), applies them in order, and commits them together. An
  operation names an item made by an earlier one by the `ref` it was given.
  The first that fails rolls everything back; the error's message begins
  with it ("Operation 3 (createRelationship): …"). `expectedRevision`
  applies the changes only to the model as it was read (412 otherwise). The
  relationship rules (`RELATIONSHIP_RULES`) apply as on the single
  endpoints. Role `editor`.
* **SQLite in WAL mode, with a busy timeout of 10 s**: readers no longer
  block a writer, and two writers at once (the Browser, the MCP server, a
  script) wait for each other instead of failing with "database is locked".
  The database gets two companion files while the API runs
  (`archimate.db-wal`, `archimate.db-shm`); stop the API before copying the
  database by hand.

## 3.8.0 (2026-10-24)

What the API does with a relationship ArchiMate does not allow (BL-51).

* **New setting `RELATIONSHIP_RULES`:**
  * `strict`: such a relationship is refused when it is created or updated,
    and an import that has one is refused, listing them all (also a dry
    run, a replace and the update of a linked model, which records the
    failure);
  * `strict-writes` (the default): refused when created or updated; an
    import keeps it, with a warning;
  * `lenient`: kept everywhere, with a warning.
* A refusal is `422` with the code `RELATIONSHIP_NOT_ALLOWED`; `details`
  names each relationship with the types that would be allowed. A kept one
  is reported in `warnings`: in the import's answer as before, and, new, in
  the answer of a create or update (only when there is one).
* An update of a relationship is checked even when it changes only its
  name, so that one that breaks the rules is kept as it is only by
  `lenient`. A new type of an element is checked against its relationships;
  relationships that were not allowed before the change do not count.
* **Changed behaviour:** with the default, creating or updating a
  relationship ArchiMate does not allow is refused, where 3.7.0 accepted
  it; importing the synthetic test model gives one warning (its Influence
  onto an Association). Set `RELATIONSHIP_RULES=lenient` for the old
  behaviour, with warnings.

## 3.7.0 (2026-10-24)

Which relationships ArchiMate allows (BL-51).

* **`GET /metamodel/relationships`**: the table of Appendix B of the
  ArchiMate 3.2 specification, as Archi has it: the relationship types
  allowed from a source concept to a target concept, for one pair
  (`source`, `target`), for one side, or the whole table. A concept is an
  element type, or `Relationship` for a relationship that is the end of
  another one. The table is Archi's `relationships.xml`, copied unchanged
  into `app/data/` with its licence (MIT).
* **Quality report:** the check left out in 3.6.0, `relationshipsNotAllowed`:
  relationships whose type is not allowed between the types of their ends;
  each item names both types. On the synthetic model it finds one, the
  Influence from a goal onto an Association.
* The API still accepts such relationships when they are created or
  imported; refusing them is for when clients write models (see
  `IMPROVEMENTS.md`, BL-51).

## 3.6.0 (2026-10-24)

The report helpers (phase 6, step 6 of PLAN.md): HLP-10 of
`API_IMPROVEMENTS.md`, HLP-11 and HLP-12 of `API_IMPROVEMENTS_2.md`.

* **Quality report** (HLP-10): `GET …/analysis/quality`, one paged list per
  check: elements in no view, elements without relationships, unfiled
  elements, relationships and views, duplicate names within a type, empty
  views, empty labels (drill-down links whose view was deleted). The
  spec's "type not allowed" check is left out: the API has no table of the
  relationships ArchiMate allows.
* **Relationship matrix** (HLP-11): `POST …/graph/matrix`, direct or along a
  path pattern of 1 to 3 steps, with types per intermediate position; JSON
  with sparse cells and their paths, or CSV (grid or list).
* **Hierarchy for landscape maps** (HLP-12): `POST …/graph/hierarchy`, the
  elements below root elements along ordered nesting rules, one parent per
  element, the other parent links listed, property values per element.
* New setting `MAX_MATRIX_PATHS` (default 100,000).
* The parity tests of the spec (against the browser's own report code) are
  not built: the browser has no matrix or landscape map yet. The tests use
  cases worked out by hand on the synthetic model.

## 3.5.0 (2026-10-24)

Corrections that predate v2 (phase 6, step 0 and 1 of PLAN.md).

* **`runtests.ps1`** lints first (`ruff`, `ruff.toml`), runs the migration
  chain on MariaDB before the MariaDB suite, and with `-WithClients` the
  suites of the ArchiMate Browser and the ArchiMate MCP server against this
  API; it ends with a table of the steps. Lint found three unused imports
  and a test that did not check what it said (a view's connections and
  nodes going with it); fixed.

* **The XSD's value ranges on what clients send** (BL-2): creating or
  changing a node or connection refuses, with `422`, colour channels
  outside 0–255, an alpha outside 0–100, negative `x`/`y` (also of
  bendpoints and attachment points), `w`/`h` below 1, a `lineWidth` below
  1, a font size below 1 or not in steps of 0.5, and a font style other
  than words of `plain`, `bold`, `italic`, `underline`. The import already
  held files to these ranges through the XSD. Values stored before stay
  readable; no database constraints were added (see BL-2).
* **A folder cannot be moved below itself or its own descendants** (BL-20):
  `PUT …/organizations/{id}` answers `400`. Before, the folders in such a
  loop vanished from the tree and from the export.
* **Property values of another model** (BL-21): checked and recorded as
  done. Every property operation on an element, relationship or view
  already answered `404` when the owner is not part of the model in the
  URL; tests now make sure it stays so.

## 3.4.0 (2026-10-23)

* `deploy.ps1` reads the browser's version from `js/version.js` and takes
  any version number as newer than an installation that has only a date
  (the browser before 2.7.0); the script is the same in all three packages.
* **`GET /api/v2/metamodel`** (BL-50): the layers with their element
  types, the relationship types, and the impact analysis's defaults (how a
  change propagates along each relationship type, which types it follows
  when the request names none). Fixed data that clients had to copy; the
  ArchiMate MCP server serves it to assistants as a resource. Any role.

## 3.3.0 (2026-10-23)

* **The folder tree without its items** (BL-49): `GET …/organizations`
  takes `foldersOnly=true` and then leaves out the items that reference
  elements, relationships and views; with `counts=true` the folders still
  count them. The new ArchiMate MCP server lists the sub-folders of a
  folder this way, without loading every item of a large model.

## 3.2.0 (2026-10-23)

* `deploy.ps1` also stops when a program started from the installation
  (its `.venv`'s Python) still runs, not only when the port answers. The
  script is the same in the packages of the API, the ArchiMate Browser and
  the new ArchiMate MCP server; `$UsesDatabase` in its settings block says
  whether it backs up and migrates a database.
* `createinstallpackage.ps1` leaves only the `.zip` in `dist/`; the folder
  it builds the package in is deleted afterwards (`-KeepFolder` keeps it).
* **The impact analysis as a semicolon CSV** (BL-48): `POST …/graph/impact`
  with `Accept: text/csv` takes `csvDelimiter`, `,` (the default, as
  before) or `;`. The ArchiMate Browser asks for `;`, as in all its CSV
  downloads, so that Excel with Czech regional settings opens it in
  columns.
* **Ctrl+C ends `archimateapi.bat start` quietly.** The server already shut
  down cleanly, but with a loopback `HOST` (the default) `python -m app`
  printed uvicorn's `KeyboardInterrupt` as a traceback afterwards.
* **XSD validation works offline.** The ArchiMate and Dublin Core schemas
  import `xml.xsd` (for `xml:lang`) from w3.org; it was downloaded each
  time the schema was built, and when that failed (offline server, proxy,
  w3.org throttling) imports ran without validation, with only a warning
  in the log. A copy of the W3C `xml.xsd` is now in `xsd/` and is used
  instead; the schema is built without network access. The vendored
  Open Group XSDs are unchanged.

## 3.1.0 (2026-10-20)

* **Linked exchange files** (BL-47): a model can be linked to an `.xml`
  exchange file on the server too, not only to an `.archimate` file. It is
  imported as it is, without Archi, so it also works where Archi is not
  installed; an `.xml` file that holds Archi's own format still goes
  through Archi. Everything else is as for `.archimate`: below
  `LINKED_FILES_DIRS`, read-only, updated by hand or on a schedule, an
  unchanged file is not read again. A file that is not XML, or not an
  exchange file, is refused with `422`.

## 3.0.0 (2026-10-17)

* **Renamed** (2026-10-19): the ArchiMate XMI API is now the **ArchiMate
  API**, in the folder `ArchiMateAPI`; the launcher is `archimateapi.bat`
  (was `archimatexmiapi.bat`), the packages `ArchiMateAPI_<timestamp>`, and
  the ArchimateXMI Browser is the ArchiMate Browser. `deploy.ps1` updates
  an installation that still has the old launcher. The `ARCHIXMI_*`
  variables of the browser and the database name in the MariaDB examples
  keep their names.
* **`/api/v1` is removed** (BL-46). The API serves `/api/v2` only; a request
  to `/api/v1/…` gets `404`. README → *Upgrading* says how to move a client
  that still uses v1 (three responses differ: the connections of a view, the
  search, the import).
* The handlers that only v1 used are gone: the v1 import (the model alone),
  export, search (every match by `id`) and the bare list of a view's
  connections. Every other endpoint answers as in 2.10.0.
* No more `Deprecation`, `Link` and `Sunset` headers, and the setting
  `V1_SUNSET` is no longer read. CORS exposes `Content-Disposition`, `ETag`
  and `X-Open-Lines`.
* `/health` reports `"apiVersions": ["v2"]`.
* `xmi_oas.json` writes every path under `/api/v2`; `app/openapi.py`, which
  repeated the version-neutral paths per version, is gone. The schema
  `SearchResponse` of the v1 search is removed.
* No migration.
* **Installing and updating with `deploy.ps1`** (in the package, and
  `archimateapi.bat deploy <folder> [start]`): installs into a fixed
  folder, or updates the installation there in place: refuses while the API
  runs, backs the installation up (an SQLite database with it), replaces
  the files and deletes those the new version lacks (packages list their
  files in `MANIFEST.txt`), keeps `.env`, `api_keys.json`, databases and
  `.venv`, comments out settings the new version does not know, installs
  `requirements.txt` and migrates. See README → *Installing and updating
  with deploy*.
* `.env.example` names `XSD_DIR` too; a test checks that it names every
  setting.

## 2.10.0 (2026-10-16)

* **Models may share an XMI identifier** (BL-45, BL-37). A model copied by
  copying its file keeps the identifier, and only one of the copies could
  be imported. Migration 0007 makes `models.xmi_identifier` a plain index;
  the model's id tells the copies apart.
  * A plain import of a file whose model is already there is still refused
    (`409`), and the error now lists the models with the identifier as
    `candidates` (id, name, revision, and `sameName`: the model has the
    name of the file's model). `asNew=true` imports the file as a
    separate model.
  * With several models of the identifier, a replacing import needs
    `modelId` to say which one (else `409` with `candidates`).
  * `POST /models/linked`: the model already linked to the file is the one
    updated; with several models of the identifier, `409` with
    `candidates`, or `asNew=true`. A file is linked to one model at most.
    An update from the file replaces the linked model by its id.
  * `POST /models` and `PUT /models/{id}` still refuse an identifier that
    another model has.
  * `archimateapi.bat import file new`, `update file [id]`,
    `check file [id]`.

## 2.9.0 (2026-10-16)

* **Nesting only inside elements of given types** (BL-44). The `nesting` of
  `POST …/graph/neighbourhood`, `…/subgraph` and `…/impact` takes
  `containerTypes`, e.g. `["Grouping"]`: only elements of those types
  contain others, and the other nesting relationships stay lines. Without
  it, any element contains others, as before.
* `createinstallpackage.ps1` writes the package with long-path support, so a
  deep `-OutputDir` no longer fails at Windows' 260-character limit; of the
  documents, only `README.md` and `CHANGELOG.md` go into the package.
* **ETags tell models apart that had the same id** (BL-43). SQLite gives a
  new model the id of the deleted model with the highest id, and a new
  model starts at revision 0, so it answered with the deleted model's
  `ETag`s: clients that sent `If-None-Match` got `304` and kept showing the
  deleted model's statistics and helper results. Every model now gets a
  random `etag_salt` when it is created (migration 0006 gives existing
  models one), and the hash in `"m{model}-r{revision}-{hash}"` covers it.
  The form of the `ETag` is unchanged; every `ETag` given out before the
  upgrade stops matching once.

## 2.8.0 (2026-10-15)

* **Archi's own files and linked models** (BL-42). Where Archi is installed
  on the server (`ARCHI_PATH`), Archi's command line converts `.archimate`
  files:
  * `POST /api/v2/models/import` also takes an `.archimate` file;
    `GET …/export?format=archimate` gives one.
  * A model can be **linked** to an `.archimate` file below a folder of
    `LINKED_FILES_DIRS`: `POST /api/v2/models/linked`,
    `GET`/`PUT`/`DELETE …/link`, `GET /api/v2/models/links`. It is updated
    from the file by `POST …/link/update` (an unchanged file is skipped,
    unless `force=true`) or every `intervalMinutes` by a background thread
    (`LINK_SCHEDULER`, `LINK_CHECK_SECONDS`). An update replaces the content
    as a replacing import does and keeps the link.
  * A linked model is read-only: other changes are refused with `409`, also
    replacing it by an upload.
  * Without Archi or without allowed folders these answer `503` (new error
    code `SERVICE_UNAVAILABLE`).
* Migration `0005`: table `model_links`.
* `archimateapi.bat`: `link`, `refresh`, `unlink`; `.archimate` files for
  `import`, `update`, `check` and `export`.
* `tests/fixtures/Synthetic_Model.archimate`, written by Archi
  (`build_synthetic_model.py --archimate`).

## 2.7.0 (2026-10-15)

* **Lines without ends in the export** (BL-41). The XSD allows a `Line`
  without `source` or `target`, but Archi refuses to import a file with
  one ("Source concept not found for id: null"). `GET /api/v2/models/{id}/export`
  answers `X-Open-Lines` with their number (exposed to other origins), and
  with `omitOpenLines=true` leaves them out, together with the connections
  that end on them. `GET /api/v2/models/{id}/export/check` lists them with
  the view and the missing end, and says how many connections the export
  would leave out. `archimateapi.bat export` warns about them and takes
  `omit-open-lines`. The v1 export is unchanged.
* The synthetic test model's free line got both ends, so Archi imports the
  fixture.
* `createinstallpackage.ps1` also works when run as `powershell -File …`
  (Git Bash, scheduled tasks); its default output folder was empty there
  (BL-39).
* `createinstallpackage.ps1` no longer copies Python's caches (`__pycache__`,
  `*.pyc`) only to delete them, which failed in a long `-OutputDir`
  (Windows' 260-character limit); `-KeepFolder false` (or `0`) works under
  `powershell -File`.

## 2.6.0 (2026-10-14)

* **Folders by their path of labels** (BL-40). `POST …/resolve` also
  takes `folderPaths`, each a list of folder labels from the top
  (`["Application", "ERP domain"]`), and answers `folderPaths` with the id
  of each folder, or null, in the same order. Folders exported by Archi
  have no XMI identifier; their path stays the same when a model is
  replaced, so clients can name them by it. Where sibling folders share a
  label, the first in document order is taken. `xmiIdentifiers` is no
  longer required; one of the two lists is. Answers to requests with
  identifiers only are unchanged.

## 2.5.0 (2026-10-14)

* **Ids by XMI identifier** (BL-35). `POST /api/v2/models/{id}/resolve`
  with `{"xmiIdentifiers": [...]}` (at most 1000) answers, for each, the
  kind (`element`, `relationship`, `view`, `folder`) and the id of the
  concept of that model that has it, and lists the ones that name nothing
  in `notFound`. Ids may change when a model is replaced (2.3.0); XMI
  identifiers do not, so a client can keep those, for example in links,
  and resolve them when it needs ids. Reader role; `ETag` and `304` like
  the graph helpers.

## 2.4.0 (2026-10-14)

* **A dry run of an import** (BL-34). `dryRun=true` on
  `POST /api/v2/models/import` runs the import with all its checks and
  rolls it back: nothing is stored, and the answer (`200`, `dryRun: true`)
  says what the import would do: the warnings, and with `replace` for an
  existing model the `changes` and the model as it would be. For a file
  that would become a new model, `model.id` and `changes` are null. A file
  the import would refuse gets the import's error. A client can show the
  changes and then replace with `expectedRevision` set to
  `model.revision - 1` of the dry run, so that exactly the version shown
  is replaced. Every import answer now carries `dryRun`.
* `archimateapi.bat check model.xml`: what `update` would do.

## 2.3.0 (2026-10-14)

* **Replacing a model with a new version of its file, in one step**
  (BL-33). `POST /api/v2/models/import?replace=true` replaces the model
  that has the file's `xmiIdentifier`: its content is deleted and the
  file's content imported in one transaction, so a file that fails leaves
  the old version as it was, and readers see the old or the new version,
  never a mix. The model keeps its id and takes the file's name, version
  and documentation; its `revision` grows by one, so every `ETag` given
  out for it before stops matching. The ids of everything inside may
  change. The answer is `200` with `changes`: the XMI identifiers of the
  elements, relationships and views added and removed, and how many were
  kept. Without such a model the file is imported as a new one (`201`).
  `expectedRevision` refuses the replace (`412`) when the model was
  changed since the caller last read it. Import without `replace` is
  unchanged: a second copy is refused with `409`.
* **One Windows script** (`archimateapi.bat`) replaces `install.bat`,
  `start.bat` and `run.bat`: `install`, `migrate`, `start`, `run`,
  `import`, `export` and `models`. Import and export use `/api/v2`. The
  development run now also takes `HOST` and `PORT` from `.env` (open point
  O7). The install package contains the script. `archimateapi.bat
  update model.xml` replaces a model with a new version of its file.
* The ArchiXMI Browser is now called the **ArchimateXMI Browser** (folder
  `ArchimateXMIBrowser`); the documentation, comments and the example key
  name `archimatexmi-browser` follow. (Since 2026-10-19: the ArchiMate
  Browser, see 3.0.0.)

## 2.2.0 (2026-10-11)

Two more additions for the ArchiMate Browser, found when its diagrams were
moved to the graph helpers. Nothing existing changes.

* **Nesting in a neighbourhood and in an impact analysis** (BL-31).
  `graph/neighbourhood` and `graph/impact` take `nesting`, as
  `graph/subgraph` does, and then say which of the returned elements to
  draw inside which. A client that draws nested boxes needed a second
  request for that.
* **The relationships of an impact analysis** (BL-31). With
  `"include": ["relationships"]`, `graph/impact` returns the relationships
  to draw between the start and the reached elements: of those it walked
  along, the ones whose two ends are both part of the result. `fields`
  chooses summaries or complete relationships.
* **A view with complete concepts** (BL-32). `GET …/views/{id}/content`
  takes `fields=full` together with `include=concepts`, and then returns
  the elements and relationships with documentation and properties, so that
  a view can be labelled or coloured by a property from one response.

## 2.1.0 (2026-10-11)

Additions for the ArchiMate Browser, which is being moved to `/api/v2`. Its
upgrade found nine things it does that 2.0.0 could not answer without a
workaround in the client. Nothing existing changes: every addition is a new
parameter or request property, and a request that does not use them gets the
answer it got from 2.0.0.

### Graph helpers

* **A condition on a property** (BL-22). The requests of
  `graph/neighbourhood`, `graph/subgraph`, `graph/impact` and
  `graph/expansion-counts` take `"property": { "name", "op", "value" }`,
  with the operations of the lists (`eq`, `ne`, `contains`, `gt`, `lt`,
  `exists`, `missing`). It works like `elementTypes` and `layers`: an
  element that fails it is neither returned nor passed through, and start
  elements are always kept.
* **More ways to name the set of a subgraph** (BL-24): `layer`,
  `relationshipType` (the elements at the ends of every relationship of the
  type; only that type is returned) and `onRelationships` (the same for the
  relationships that end on a relationship).
* **Filters on the set of a subgraph** (BL-24): `elementTypes`, `layers` and
  `property` narrow the set, however it was named.
* **Relationships to leave out** (BL-25): `excludeRelationshipIds` in a
  subgraph request. They are not returned and not used for nesting.
* **What the filters left out** (BL-30): with `"include": ["filtered"]`,
  `neighbourhood` and `subgraph` add `filtered: { elements, relationships }`.

### Lists, search, views and folders

* **`GET …/relationships`:** `onRelationship=true` keeps the relationships
  whose source or target is a relationship, `false` the others (BL-23).
  `include=ends` adds `ends: { elements, relationships }`, summaries of what
  the listed relationships start and end on; `sort=ends` orders them by the
  names of their ends (BL-29).
* **`GET …/views`:** `property`, `propertyValue` and `propertyOp`, as on the
  element and relationship lists (BL-28).
* **`GET …/search`:** `propertyOp`, so that a search by property can use
  every operation and returns elements, relationships and views in one
  response (BL-28).
* **`GET …/views/{id}/content`:** `include=concepts` adds `elements` and
  `relationships`, summaries of everything the view refers to (BL-27).
* **`GET …/organizations/{id}/contents`:** `order=model` lists the items as
  the folder has them, which is the order of the imported file (BL-26).

The additions to the shared lists (`relationships`, `views`) also work under
`/api/v1`, like the list filters of 2.0.0.

## 2.0.0 (2026-10-11)

Version 2 of the API, served under `/api/v2`. `/api/v1` keeps working and is
deprecated. The specification is [`API_IMPROVEMENTS.md`](API_IMPROVEMENTS.md);
[`PLAN.md`](PLAN.md) records what was built for each of its items and where
the result differs from it. To move an installation and its clients to this
version, see "Upgrading to v2" in the [README](README.md#upgrading).

### Breaking differences between v1 and v2

A client that only changes its base path from `/api/v1` to `/api/v2` must
adapt to these three responses. Nothing else it already uses changes.

| Endpoint | v1 | v2 |
| --- | --- | --- |
| `GET /models/{id}/views/{id}/connections` | A bare array | The paged envelope `{ items, total, limit, offset }` (API-2) |
| `GET /models/{id}/search` | `{ query, elements: [], relationships: [], total }`, every match, ordered by id | `{ query, elements: { items, total, limit, offset }, … }`, ranked, paged per kind, with a `match` on every item (API-6) |
| `POST /models/import` | The model | `{ model, warnings }` (BL-4) |

### Changes that also reach v1 clients

These correct v1 without changing the shape of a response.

* **Paging.** Every list takes `limit` 1 to 1000 and `offset` 0 or more; a
  value out of range is rejected with `422`. The default `limit` is 100,
  where it was 20, and the largest value was 200 or unlimited, depending on
  the endpoint. A client that relied on 20 items without sending `limit`
  now gets up to 100. Every list has a fixed order (API-1).
* **Search and `name` filters** take the text literally (`%` and `_` are no
  longer wildcards) and ignore case for every letter, not for ASCII letters
  only (API-6).
* **Roles.** A key has the role `reader`, `editor` or `admin`. `API_KEY` is
  an admin key, so an installation that configures nothing else behaves as
  before. A key whose role is too low gets `403` (API-8).
* **Deprecation headers.** Every v1 response carries `Deprecation: true`
  and `Link: </api/v2/…>; rel="successor-version"`, and `Sunset` once
  `V1_SUNSET` is set.
* **New filters on the lists**, usable in both versions: `ids`,
  `property` / `propertyValue` / `propertyOp`, `include=degree`, `name` on
  relationships, `elementId` / `relationshipId` on views, `counts=true` on
  the folder tree, `direction` on the neighbours of an element.
* **`GET /health`** checks the database and answers `503` when it cannot be
  reached; it lists the API versions served (BL-6).

### New in v2

* **A view in one request:** `GET …/views/{id}/content` (API-2).
* **Where something is shown:** `GET …/elements/{id}/views`,
  `GET …/relationships/{id}/views` (API-4).
* **Model statistics:** `GET …/stats` (API-5).
* **Links between views:** `GET …/views/{id}/links`, `GET …/view-links`
  (API-10).
* **Graph helpers:** `POST …/graph/neighbourhood`, `…/graph/subgraph` (with
  nesting), `…/graph/impact` (JSON or CSV), `…/graph/expansion-counts`,
  `GET …/graph/paths` (HLP-1 to HLP-5).
* **Folder and view helpers:** `GET …/organizations/{id}/contents`,
  `GET …/{elements|relationships|views}/{id}/folder` and `…/folders`,
  `GET …/views/{id}/elements` (HLP-7).
* **Properties in use:** `GET …/properties/index` (HLP-9).
* **The key in use:** `GET /api/v2/auth/me` (API-8).
* **Caching:** every model has a `revision`; the statistics and all helpers
  send an `ETag` built from it and answer `304` to `If-None-Match` (HLP-0).

### Data model (migration `0004`)

* **Connections can end on connections** (`sourceConnectionId`,
  `targetConnectionId`). The import used to drop such connections (API-9).
* **Views can be filed in folders** (`refViewId` on an organization item).
  The import used to drop these items (API-11). **A model imported with an
  earlier version must be imported again** to get them; the migration cannot
  recreate what was never stored.
* **Folders keep their documentation** (BL-19).
* A folder item is deleted together with the element, relationship or view
  it references. The migration deletes items whose reference was already
  gone.
* `conceptRef` and `xpathPart` are accepted on `Label` nodes only (BL-3).

### Operation

* **CORS** for browser clients: `CORS_ORIGINS`, `CORS_MAX_AGE` (API-3).
* **`python -m app`** starts the service on `HOST`:`PORT` and, on Windows,
  listens on IPv4 and IPv6 loopback, which removes a delay of about two
  seconds per request to `localhost` (API-7).
* **Several keys:** `API_KEYS_FILE`, with SHA-256 digests of the keys;
  `python -m app.keys hash` (API-8).
* **Limits:** `MAX_PAGE_SIZE`, `MAX_VIEW_CONTENT_OBJECTS`,
  `MAX_GRAPH_ELEMENTS`.
* The OpenAPI description (`xmi_oas.json`, served at `/openapi.json`)
  describes both versions, marks v1 as deprecated and has an example for
  every v2 endpoint.
* The reference SQL scripts in `docs/` are generated from the migrations.

### Not in this release

* API-12 (text position and alignment of node labels): not implemented, by
  decision; the exchange format has no place for these values.
* HLP-10, HLP-11 and HLP-12 (model quality report, relationship matrix,
  hierarchy for landscape maps): planned for after 2.0.0.
* The open points are listed in `PLAN.md`.

## 1.0.0

The first version: CRUD for models, elements, relationships, properties,
organizations, metadata, views, nodes and connections under `/api/v1`, with
import from and export to the ArchiMate 3 Open Exchange Format, on SQLite or
MariaDB.
