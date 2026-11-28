# Access rights: keys, roles and who may do what

A guide to access in the three tools: the **ArchiMate API**, the
**ArchiMate Browser** and the **ArchiMate MCP server**. It says who may do
what, where keys are kept and set, and how a team is set up so that every
change is recorded under the name of the person who made it. It describes
**API 3.24.0, Browser 2.33.0 and MCP 1.14.1**; the roles and keys are as
they came in API 3.11.0, Browser 2.13.0 and MCP 1.7.0.

Contents: [How it fits together](#how-it-fits-together) ·
[Roles](#roles-and-what-they-may-do) · [Keys in the API](#keys-in-the-api) ·
[The Browser](#the-archimate-browser) · [The MCP server](#the-archimate-mcp-server) ·
[Command-line scripts](#the-apis-command-line-scripts) ·
[Recommended setup](#recommended-setup) · [Set up a team](#set-up-a-team) ·
[Recipes](#recipes) · [Who changed what](#who-changed-what) ·
[Checking a key](#checking-which-key-is-in-use) ·
[Troubleshooting](#troubleshooting) · [What is not there yet](#what-is-not-there-yet)

## How it fits together

* **Only the API checks access.** Every request to `/api/v2` carries an API
  key in the header `X-API-Key`. The API finds whose key it is (a **user**,
  or a fixed key's **name**) and the **role**, and decides whether the role
  may call the operation.
* **The Browser and the MCP server are clients.** They pass on a key: the
  person's own (signed in to the Browser; in the MCP server's `.env` on the
  person's machine; sent by each client of an MCP server over HTTP with
  `CLIENT_KEYS`), or a key of the tool itself for everyone who uses it. The
  API sees, and records, only the key it gets: with a shared key it cannot
  tell people apart.
* **The API records every change** with the user, the key's label and the
  client (*Who changed what*).
* **The MCP server can have a secret of its own**, `MCP_TOKEN`, for its HTTP
  transport. It is not an API key: it lets MCP clients in, and they all work
  with the server's own API key.
* `GET /health` of the API and of the MCP server answer without a key; they
  tell only whether the service runs and its version.

```
 Browser page ──(your key, signed in)───────> Browser proxy ──(your key, or ARCHIXMI_API_KEY)──┐
                                                                                               ├─> ArchiMate API
 MCP client ──stdio──> MCP server (API_KEY of its .env: your key) ─────────────────────────────┤   key -> user, role
 MCP client ──HTTP, your key (CLIENT_KEYS)──> MCP server ──(your key)──────────────────────────┤   -> allowed?
 MCP client ──HTTP, MCP_TOKEN──> MCP server ──(the server's API_KEY)───────────────────────────┘   -> recorded
```

## Roles and what they may do

There are three roles. Each includes everything of the ones before it.

| Role | May |
| --- | --- |
| `reader` | Read everything: every `GET` (models, elements, relationships, views, folders, properties, the search, the statistics, the reports, the export of a model, also as an SQLite database since 3.13.0, and its snapshot since 3.14.0, also of a part since 3.19.0), the change events (`GET /events`, 3.17.0; who made a change only for `editor`), and the read-only helpers that use `POST` only to carry a long list of ids, or a recipe script to check (`POST /models/{id}/recipe-scripts/check`, 3.24.0; the script of one recipe, `POST /models/{id}/views/{viewId}/recipe-script/check`, 3.25.0) |
| `editor` | Also change the **content** of a model: create, update and delete elements, relationships, property definitions and values, metadata, folders, views, nodes and connections, also many at once in one transaction (`POST /models/{id}/changes`); run recipe scripts, which make and update recipes (`POST /models/{id}/recipe-scripts/run`, 3.24.0), save a recipe edited as a script and forget a kept script (`PUT /models/{id}/views/{viewId}/recipe-script`, `DELETE /models/{id}/recipe-scripts/{scriptId}`, 3.25.0); keep a script as a live template (`POST /models/{id}/recipe-scripts`, 3.26.0); delete all the recipes a script made (`POST /models/{id}/recipe-scripts/delete-recipes`, 3.28.0); update a linked model from its file; and read the **record of changes** (`GET /models/{id}/history`) |
| `admin` | Also work on **models as a whole**: create a model, import a file (also replace a model, a dry run), rename a model, delete a model, link a model to a file on the server or unlink it; and manage **users and their keys** (`/admin/…`) |

### The rule, and its exceptions

The role an operation needs follows from its HTTP method: `GET` (and `HEAD`,
`OPTIONS`) needs `reader`, `POST`, `PUT` and `DELETE` need `editor`. The
exceptions are in `app/auth.py` (`_ROLE_OVERRIDES`, and `/admin/` as a
whole):

| Operation | Needs | Why |
| --- | --- | --- |
| `POST /models`, `POST /models/import`, `PUT /models/{id}`, `DELETE /models/{id}` | `admin` | A model as a whole |
| `POST /models/linked`, `PUT /models/{id}/link`, `DELETE /models/{id}/link`, `GET /models/link-files` (3.20.0) | `admin` | Which files on the server the API reads is the administrator's choice; the list of files shows the server's folders |
| Everything under `/admin/` (users and keys), also `GET` | `admin` | Who may get in |
| `GET /models/{id}/history` | `editor` | What others changed, for those who change things. The change events (`GET /events`) follow the rule (`reader`), but give the user, client and request id of a change to `editor` only, for the same reason |
| `POST /models/{id}/graph/neighbourhood`, `…/graph/subgraph`, `…/graph/impact`, `…/graph/expansion-counts`, `…/graph/matrix`, `…/graph/hierarchy`, `POST /models/{id}/resolve` | `reader` | They only read; `POST` carries their list of ids |

`POST /models/{id}/link/update` (update a linked model from its file now)
follows the rule and needs `editor`. `tests/test_roles.py` calls every
operation with every role, so an operation cannot be added without a
decision about its role.

### Answers when access is refused

| Status | Meaning |
| --- | --- |
| `401` | No key, or a key that does not work, with the reason: *Missing or invalid API key.* (unknown), *This API key has been revoked.*, *This API key expired on 2027-10-31.*, *The user 'jnovak' is disabled.* |
| `403` | A working key whose role is too low; the message names the key and the role needed, e.g. *API key 'jnovak' has role 'reader'; 'editor' is required.* |
| `409` | A change to a **linked** model (one updated from a file on the server): it is read-only for everyone, whatever the role, because the next update from the file would undo the change. Allowed on a linked model: deleting the model, changing or removing the link, updating it from the file, reading its record of changes, and (3.15.0) making and changing created views. A change to a view of the model's source is refused on every model (BL-56) |

Every error answer has a `requestId`, also in the header `X-Request-Id`: it
finds the request in the API's log.

Not a matter of access, but also refusals, for every role (see the README):

* with the setting `RELATIONSHIP_RULES`, a relationship ArchiMate does not
  allow is refused with `422 RELATIONSHIP_NOT_ALLOWED`;
* since 3.12.0 a change or delete based on an item that someone changed
  since it was read (`If-Match`, `expectedVersion`) is refused with `412
  PRECONDITION_FAILED`, which names who changed it; with
  `REQUIRE_IF_MATCH=true` a change that says no version is refused with
  `428 PRECONDITION_REQUIRED`, and `GET /auth/me` answers
  `requireIfMatch: true` (3.21.0). The Browser (2.29.0) and the MCP server
  (1.12.0) send a version with every change; their older versions missed
  some (folders, filing, the model's own properties), and scripts may send
  none, so leave it off while they are in use.

## Keys in the API

The API knows keys from three places:

| Where | Read | For |
| --- | --- | --- |
| 1. `API_KEY` in the API's `.env` | at start | the admin key `default`: setting up, the command-line scripts |
| 2. The key file, `API_KEYS_FILE` | at start | fixed keys, as before 3.11.0 |
| 3. **Users and keys in the database** (3.11.0) | at every request | **people**, and programs that should be named: a user with a role, keys with labels, expiry and revocation |

**Use 3 for everyone**, and keep 1 for setting up (see
[Set up a team](#set-up-a-team)). 2 keeps working; `keys import` moves its
entries into 3.

### 1. `API_KEY`: the admin key

* Always role `admin`, name `default`.
* Written in `.env` as the key itself (not a hash), so keep `.env` private.
* Its default `change-me-before-use` makes the API log a warning at start:
  set a real one.
* It is the key for setting up: the API's command-line scripts use it (see
  below), and the Browser's proxy falls back to it on the person's own
  machine. Give people and other programs keys of their own.
* To change it: edit `API_KEY` and restart the API; then update the places
  that use it.

### 2. The key file: `API_KEYS_FILE`

`API_KEYS_FILE` in the API's `.env` names **one** JSON file with further
keys, usually `api_keys.json` in the API's folder:

```
API_KEYS_FILE=./api_keys.json
```

```json
[
  { "name": "archimate-browser", "role": "reader", "sha256": "<64 hexadecimal digits>" },
  { "name": "nightly-import",    "role": "admin",  "sha256": "<64 hexadecimal digits>" }
]
```

| Field | Rule |
| --- | --- |
| `name` | Unique in the file, not `default`. It names the key in `403` messages, in `GET /auth/me` and in the record of changes |
| `role` | `reader`, `editor` or `admin` |
| `sha256` | The SHA-256 digest of the key, never the key itself. `.venv\Scripts\python.exe -m app.keys hash` asks for a key and prints its digest |

A relative path is read from the folder the API starts in (`archimateapi.bat`
starts it in its own). The file is read **only at start**: after a change,
restart the API. A file that cannot be read, or an entry that breaks a rule,
stops the start with a message naming the entry. To revoke a key, delete its
entry and restart.

`deploy.ps1` keeps `.env` and `api_keys.json` when it updates an
installation, and puts both into its backup.

### 3. Users and keys in the database (3.11.0)

A **user** has a name (what the record of changes and the logs show:
letters, digits, `. _ @ -`), a display name and a **role**. The role is the
user's, not the key's. A user has one or more **keys**, each with a
**label** saying what it is for ("Browser", "MCP on laptop", "script"), an
optional **expiry date**, the time it was **last used** (updated at most
every 5 minutes) and, once revoked, when. Only the SHA-256 digest of a key
is stored; **the key is shown once**, when it is made.

They live in the API's database, so they are backed up with it, and are read
at every request: **no restart** for any change.

| What | Command line (on the server, API running or not) | Endpoint (role `admin`) |
| --- | --- | --- |
| List users and keys | `archimateapi.bat keys users` | `GET /admin/users` |
| A new user | `keys add-user jnovak editor Jana Novak` | `POST /admin/users` |
| A key for them | `keys add-key jnovak Browser [2027-10-31]` (prints the key) | `POST /admin/users/{id}/keys` (the answer has `key`) |
| Rotate a key | `keys rotate jnovak Browser`, give out the new key, then `keys revoke <old id>` | make a new key, then `DELETE /admin/keys/{id}` |
| Revoke a key | `keys revoke 7` | `DELETE /admin/keys/7` |
| Change the role | `keys set-role jnovak reader` | `PUT /admin/users/{id}` `{"role": "reader"}` |
| Lock a user out, and in again | `keys disable jnovak`, `keys enable jnovak` | `PUT /admin/users/{id}` `{"disabled": true}` |
| Delete a user and their keys | – | `DELETE /admin/users/{id}` (their entries in the record of changes stay) |
| Move the key file's entries here | `keys import [file]` | – |

`GET /auth/me` warns with `expiresSoon: true` from 14 days before a key
expires, and the Browser says so in its status line. A user may not take
the name of a key of `API_KEY` or the key file. The command line works on
the database of `DB_URL` in the API's `.env`; `archimateapi.bat keys …` runs
it in the API's folder. Only admins manage keys; users cannot yet manage
their own.

## The ArchiMate Browser

The Browser reads, and offers a few administrative actions. What it shows
follows from the permissions of the key in use (it asks `GET /auth/me`):

| The Browser's | Needs | Without the role |
| --- | --- | --- |
| Browsing: the tree, details, search, diagrams, stored views, reports, the basket, exports of diagrams | `reader` | – |
| The change bar: another person or program changed the open model (2.14.0; at once with the API's change events, 2.26.0) | `reader`; who changed it is named for `editor` | – |
| The *History* tab of an item and of the model (2.14.0) | `editor` | The tab is hidden |
| *Export model* (the exchange file, or `.archimate`) | `reader` | – |
| *Share as offline copy…* (2.20.0, API 3.14.0): one HTML file with the whole model, or (2.27.0, API 3.19.0) the selected folder or the open view, optionally with a password | `reader` | – |
| Editing: *Save as view…*, *Edit view*, renaming and deleting created views (2.22.0); *✎ Edit* of an element or a relationship (2.23.0); the palette for new elements and relationships (2.24.0); deleting elements and relationships, filing, folders (2.25.0) | `editor` (and API 3.15.0) | The buttons and menu entries are hidden |
| *Save as recipe…*, saving into a recipe, renaming and deleting recipes (2.30.0); opening a recipe needs only `reader` | `editor` (and API 3.22.0) | The buttons and menu entries are hidden |
| Renaming and deleting a view of the model's source, on a model mastered here (2.31.0) | `editor` (and API 3.23.0) | The buttons and menu entries are hidden |
| *Recipe script…* (2.33.0): *Check* | `reader` (and API 3.24.0) | Not offered with an older API or in an offline copy |
| *Recipe script…*: *Create / update* | `editor` (and API 3.24.0) | The button stays off, with a note that the key may read only |
| *Recipe script…*: *Open a kept script…*; *Edit as script…* on a recipe (2.34.0): *Check* | `reader` (and API 3.25.0) | Not offered with an older API or in an offline copy |
| *Delete its diagrams…* in the script dialog, *Delete all diagrams of its script…* on a recipe (2.36.0) | `editor` (and API 3.28.0) | Hidden |
| *Edit as script…*: *Save* | `editor` (and API 3.25.0) | The button stays off, with a note that the key may read only |
| Live templates in the tree, their diagrams (2.35.0) | `reader` (and API 3.26.0) | Not listed with an older API or in an offline copy |
| *Keep as live template*; *Delete live template…* (2.35.0) | `editor` (and API 3.26.0) | The button stays off; the menu entry is off |
| *Update from file* of a linked model | `editor` | The button is hidden |
| *Import model…*, *Replace*, *Linked file…* (link, change, unlink) | `admin` | The buttons are hidden |
| *Delete model…* | `admin` | Hidden |
| *Rename model…* (2.30.0): its name and documentation | `admin` | Hidden |

**An offline copy is outside the access rights.** Whoever may read a model
may make an offline copy of it, as they may export it; the copy holds the
whole model readably and needs no key, so anyone who gets the file can read
it, and it cannot be withdrawn. It asks nothing of the API and is recorded
nowhere. Share it as you would share an export.

### Signing in (2.13.0)

The top bar shows who you work as, *Jana Novák (editor)*, or *Sign in*. Its
menu says with which key, and offers *Sign in…* and *Sign out*. The sign-in
dialog takes your own key, checks it with the API before keeping it, and
keeps it for the browser session, or remembered with a tick. When the API
refuses the key in use, the dialog opens by itself and says why. Your
changes, for example an update of a linked model, are then recorded under
your name.

### Where the Browser's key comes from

The page sends its requests to the Browser's own proxy (`server/serve.py`),
which forwards them to the API. The key is the first of:

1. **The person's own key**, from *Sign in*, or *Settings → Connection → API
   key*. The page sends it, and the proxy leaves it as it is.
2. **`ARCHIXMI_API_KEY` in the Browser's `.env`**: the proxy adds it to
   every request without a key of its own. **Recommended: a reader key**,
   for those who only look (e.g. a user `browser` with the role `reader`).
   Left empty, everyone signs in.
3. **`API_KEY` of the API's `.env`** (the admin key), when the Browser's
   folder sits next to the API's and has no `.env` of its own, and **only
   when the Browser listens on `127.0.0.1`** (one person on their own
   machine; the default). On a shared machine (`--bind 0.0.0.0`) it is not
   added.

Without its proxy (any static web server, see its README) only 1 is left.
The proxy's `/__proxy/info` says whether it adds a key (`apiKeyInjected`).

## The ArchiMate MCP server

The MCP server reads by default; it writes only when you switch writing on.

| What the server offers | Needs |
| --- | --- |
| Every reading tool (models, search, elements, relationships, views, folders, the graph tools, the reports, `allowed_relationships`, `api_status`), the resources and the prompts | `reader` |
| `model_history` (who changed what, 1.7.0) | `editor`; not offered with a reader key |
| Subscribing to the resources (1.11.0): the client is told when a model changes, from the API's change events | `reader` |
| `check_recipe_script` (1.15.0, API 3.24.0): what a recipe script would make, without changing anything | `reader` |
| `recipe_scripts` (1.16.0, API 3.25.0): the scripts kept with a model, and their text | `reader` |
| `recipe_images` (1.17.0): an image of each diagram of a script, a kept script or chosen recipes | `reader` |
| `diagram_image` (1.12.0): a diagram saved as a PNG or SVG file, drawn by the Browser. The MCP server starts a Browser server of its own on 127.0.0.1 that holds no key: every request of its page carries the key the tool works with (with `CLIENT_KEYS`, the client's own), in a header, never in a URL or a file. The files go to the MCP server's `IMAGE_DIR`, on the machine it runs on | `reader` |
| The write tools (`create_element`, `update_element`, `delete_element`, `create_relationship`, `update_relationship`, `delete_relationship`, `set_property`, `remove_property`, `file_item`, `create_folder`, `update_folder`, `delete_folder`, `update_view`, `delete_view` (created views, 1.9.0; also views of the source on a model mastered here, 1.14.0), `update_property_definition`, `delete_property_definition`, `apply_changes`, `run_recipe_script` (1.15.0), `save_recipe_script` (1.16.0), `keep_recipe_script` (1.17.0), `delete_script_recipes` (1.18.0)) | `editor` **and** `ALLOW_WRITE=true` in the MCP's `.env` |
| `create_model` (a new, empty model), `update_model` (its name, documentation, version) | `admin` **and** `ALLOW_WRITE=true`; with an editor key they are not offered |

An `admin` key may do everything an `editor` key does. Only `create_model`
and `update_model` need `admin`. An admin key also lets the assistant's
requests delete or replace whole models through the API, though no MCP tool
does it: give the MCP server `admin` only when you want models created or
renamed through it.

### Whose key it uses

| How the server runs | Key | The API and its record see |
| --- | --- | --- |
| **stdio** (Claude Desktop, Claude Code start it on your machine) | `API_KEY` of its `.env`: **put your own key there** | you |
| **HTTP with `CLIENT_KEYS=true`** (1.7.0) | each client sends its own API key: `Authorization: Bearer <key>`. The server asks the API whose it is and works with it for that client; the write tools follow that person's role (with `ALLOW_WRITE`). A refused key gets `401` | each person |
| **HTTP with `MCP_TOKEN`** | every client sends the server's token and works with the server's `API_KEY` | the server's key, the same for everyone |

`CLIENT_KEYS` and `MCP_TOKEN` are not set together. Over HTTP on an address
other machines can reach, one of them is required. Claude Code can send the
header (`claude mcp add --transport http … --header "Authorization: Bearer
<key>"`); Claude Desktop's remote connectors sign in with OAuth, which the
server does not offer yet: use Claude Desktop over stdio.

### Its settings, in the MCP's `.env`

| Setting | What it is |
| --- | --- |
| `API_KEY` | The API key for stdio, and for HTTP with `MCP_TOKEN`. With `CLIENT_KEYS=true` it may stay empty |
| `CLIENT_KEYS` | `true`: over HTTP every client sends its own API key (above) |
| `MCP_TOKEN` | For HTTP only: the secret clients send as `Authorization: Bearer <token>`. Not an API key |
| `ALLOW_WRITE` | `false` (default): the write tools are not offered. `true`: offered, if the key may write |
| `CHANGE_LOG` | A file the server records its own writes in (tool, model, item, what changed). Empty by default since 1.7.0: the API's record of changes is the one that counts |

At start (stdio, or HTTP with `MCP_TOKEN`) the server asks the API whose
its key is (`/auth/me`) and decides:

| `ALLOW_WRITE` | Key's role | Result |
| --- | --- | --- |
| `false` | `reader` | Reading tools only (the normal case) |
| `false` | `editor` or `admin` | Reading tools and `model_history`, and a warning in the log: a reader key would do for reading |
| `true` | `editor` or `admin` | Reading and write tools, and `model_history` |
| `true` | `reader` | Reading tools only, and a warning in the log that the key may not write |

`api_status` tells the assistant the key's name, label and role, whether
the server writes, and whether clients send their own keys. Every request
the server makes carries `X-Client: ArchiMate MCP <version>`, so the record
of changes shows it was the MCP server.

## The API's command-line scripts

* `archimateapi.bat import`, `update`, `check`, `export`, `models`, `link`,
  `refresh` and `unlink` call the running API with `ARCHI_API_KEY` from the
  environment, else `API_KEY` of the API's `.env` (the admin key). `import`,
  `update`, `check`, `link` and `unlink` need `admin`; `refresh` needs
  `editor`; `export` and `models` need `reader`. Changes they make are
  recorded under that key.
* `archimateapi.bat keys …` (users and keys) needs no key: it works on the
  database directly, on the server, with the API running or stopped.

## Recommended setup

| Who or what | Key | Role |
| --- | --- | --- |
| Each person | a user of their own, with a key per tool: "Browser", "MCP on laptop" | what they need: `reader`, `editor`, or `admin` for the administrators |
| The Browser, for those who only look | `ARCHIXMI_API_KEY`: the key of a user such as `browser` | `reader` |
| An MCP server over HTTP for a team | none of its own: `CLIENT_KEYS=true` | each person's |
| A scheduled import or another script | a user of its own, e.g. `nightly-import` | what it needs, `admin` for imports |
| You, setting up | `API_KEY` of the API's `.env` | `admin` |

A key per person and tool means a key can be revoked without touching the
others, and that the record of changes, the logs and `403` messages say who
it was.

## Set up a team

1. **Update** the API to 3.11.0 or later (the migration makes the tables),
   the Browser to 2.13.0 and the MCP server to 1.7.0.
2. **Make a user per person**, with the role they need, and a key per tool
   they use:
   ```
   archimateapi.bat keys add-user jnovak editor Jana Novak
   archimateapi.bat keys add-key jnovak Browser
   archimateapi.bat keys add-key jnovak "MCP on laptop"
   ```
   Give each person their keys (they are printed once).
3. **The Browser:** each person signs in with their key. Set
   `ARCHIXMI_API_KEY` to a reader key for those who only look, or leave it
   empty so that everyone signs in.
4. **The MCP server:** on each person's machine (stdio), their own key as
   `API_KEY` in its `.env`; or one server over HTTP with `CLIENT_KEYS=true`,
   each client sending its own key.
5. **Programs** (scheduled imports, scripts): a user each, with its key.
6. **Move the key file's entries** into the database when you like
   (`keys import`), then remove them from the file.
7. **Keep `API_KEY`** for setting up, known to the administrators only.

## Recipes

### Work as yourself on your own machine

1. `archimateapi.bat keys add-user <you> admin <Your Name>`, then
   `keys add-key <you> Browser` and `keys add-key <you> MCP`.
2. **Browser:** *Sign in* in the top bar, with the first key; tick
   *Remember the key in this browser* if you like.
3. **MCP server:** the second key as `API_KEY` in its `.env`; restart the
   MCP client (Claude Desktop, Claude Code), which restarts the server.
   `api_status` shows your name and the label "MCP".

### Give the Browser a reader key

1. `archimateapi.bat keys add-user browser reader "ArchiMate Browser"`,
   then `keys add-key browser proxy`.
2. In the Browser's folder, `ARCHIXMI_API_KEY=<the key>` in `.env` (copy
   `.env.example` if there is none); restart the Browser.
3. *Import* and *Delete model* are no longer offered to those who do not
   sign in.

### Let the MCP server write

1. A key with the role `editor` (or `admin`): the person's own, from
   `keys add-key`.
2. In the MCP server's `.env`: `API_KEY=<the key>` and `ALLOW_WRITE=true`.
3. Restart the MCP client, which restarts the server over stdio; or
   restart `archimatemcp.bat start` for HTTP.
4. `api_status` answers `"role": "editor"` and `"writing": true`; every
   write is in the API's record of changes, which `model_history` reads.

To stop writing, set `ALLOW_WRITE=false` and restart.

### One MCP server over HTTP for a team

1. In its `.env`: `CLIENT_KEYS=true`, `ALLOW_WRITE=true` if people may
   write, `HOST` an address the others can reach; `API_KEY` and `MCP_TOKEN`
   empty. Put it behind TLS (a reverse proxy) when the network is not
   trusted.
2. Each person adds it with their own key, e.g. in Claude Code:
   `claude mcp add --transport http archimate http://<host>:8100/mcp --header "Authorization: Bearer <their key>"`.

## Who changed what

Since 3.11.0 the API records every change to a model's content: who (the
user, the key's label, the client), when, which item, before and after. An
import or replace is one entry, deleting a model one entry. Read it with
`GET /models/{id}/history` (role `editor`; see the API's README, *Who
changed what*) or the MCP tool `model_history`. With keys per person this
answers "who changed this?"; with one shared key it can only name that key.
Entries are kept for ever, or `CHANGE_LOG_DAYS` days.

Since 3.17.0 the same changes also come **as they happen**, as change events
(`GET /api/v2/events`, the API's README, *Change events*): the Browser's
change bar and the MCP server's subscriptions use them. Every role may
listen; the user, client and request id of a change go to `editor` only, as
in the record.

## Checking which key is in use

* **Any client:** `GET /api/v2/auth/me` answers whose key it is:
  ```
  curl -H "X-API-Key: <key>" http://127.0.0.1:8000/api/v2/auth/me
  {"name":"jnovak","role":"editor","permissions":["read","write"],"source":"database",
   "keyLabel":"Browser","displayName":"Jana Novák","expiresAt":null,"expiresSoon":false}
  ```
  The permissions are `read`, plus `write` (editor), plus `import` and
  `deleteModel` (admin). `source` is `default` (`API_KEY`), `file` or
  `database`.
* **The Browser:** the top bar shows who is signed in, or that it works with
  the server's key.
* **The MCP server:** `archimatemcp.bat check` prints the key's name and
  role; the tool `api_status` also its label and whether the server writes.

## Troubleshooting

| Symptom | Cause and remedy |
| --- | --- |
| `401 Missing or invalid API key` | The key is wrong, has a space or line break in `.env`, or is a new entry of the key file and the API was not restarted |
| `401 This API key has been revoked.` / `… expired on …` / `The user '…' is disabled.` | A key of the database: make a new key (`keys add-key`), or `keys enable` the user |
| `403 … has role 'reader'; 'editor' is required` | The key works but its role is too low: `keys set-role`, or for a key of the file edit its role and restart |
| `409 Model … is linked to '…' and is read-only` | A linked model; change its file, or unlink it (admin) |
| The Browser opens *Sign in* by itself | The API refused the key in use; the dialog says why. Sign in with a working key |
| The Browser shows no *Import* | Its key is not `admin`, which is the intent for a reader key |
| The Browser on a shared machine no longer has admin rights | Since 2.13.0 the proxy adds the API's admin key only on `127.0.0.1`: sign in, or set `ARCHIXMI_API_KEY` |
| The MCP server offers no write tools | `ALLOW_WRITE` is not `true`, or the key is not `editor`/`admin`: its log says which; `api_status` shows the role |
| The MCP server offers no `model_history` | The key has the role `reader` |
| The MCP server does not start: *The ArchiMate API refused the key* | `API_KEY` of the MCP's `.env` is not a working key of the API |
| An HTTP client of the MCP server gets `401` | With `CLIENT_KEYS` its key was refused by the API (the answer says why); with `MCP_TOKEN` the token is wrong |
| The API does not start: *API_KEYS_FILE '…' cannot be read*, or an entry is wrong | Fix the path (relative to the folder the API starts in) or the entry named |
| A changed key file has no effect | The API reads it only at start: restart the API. Users and keys of the database need no restart |
| `archimateapi.bat keys …` says *no such table: users* | The database is not migrated: `archimateapi.bat migrate` |

## What is not there yet

* **Keys for certain models only**: a key sees every model (MU-5).
* **Sign-in with an identity provider** instead of keys, and with it Claude
  Desktop's remote connectors (MU-3).
* **Users managing their own keys**: admins only, for now.

These are planned in stage 4 of the multi-user epic,
[EPIC_MULTIUSER.md](EPIC_MULTIUSER.md); stage 1 ("who and when", done in
API 3.11.0, MCP 1.7.0 and Browser 2.13.0) is described in
[EPIC_STAGE1_DECISIONS.md](EPIC_STAGE1_DECISIONS.md), stage 2 ("safe
concurrent writes", done in API 3.12.0, MCP 1.8.0 and Browser 2.15.0) in
[EPIC_STAGE2_DECISIONS.md](EPIC_STAGE2_DECISIONS.md), stage 3 ("change
events", done in API 3.17.0, Browser 2.26.0 and MCP 1.11.0) in
[EPIC_STAGE3_DECISIONS.md](EPIC_STAGE3_DECISIONS.md).
