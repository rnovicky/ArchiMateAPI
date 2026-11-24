# Epic: several users, writing at the same time, over HTTP

*Written 2026-10-24, when MCP-15 (writing through the MCP server) was
decided for one writer at a time.* **Status, 2026-10-30:** stages 1 to 3 are
done (API 3.11.0 to 3.17.0, MCP 1.7.0 to 1.11.0, Browser 2.13.0 to 2.26.0),
and of stage 5 the history and editing in the Browser; left are stage 4
(a shared server) and MU-11, MU-18 and MU-29 (see [Stages](#stages)). The epic spans the three
projects: the ArchiMate API (this repository), the ArchiMate MCP server
and the ArchiMate Browser. It is kept here because every part of it rests
on the API. Items get the ids **MU-1** … ; where an item takes over an
existing backlog item, that one is named.

## Why one epic

Today the tools assume one person: one API key per installation, the MCP
server on the user's own machine, the Browser reading only, and no check
that a change is made on the model as the writer last saw it. Each of the
things needed for several users depends on the others:

* **Concurrent writes** need a check against stale changes, and the one
  who loses needs to know who changed what in between.
* **Knowing who** needs a key or a login per person, through every layer:
  the Browser's proxy and the MCP server today send one shared key.
* **A shared server over HTTP** makes concurrent writes the normal case,
  and needs the per-person identity, the limits and the operations the
  local setup never needed.
* **Readers of a model that others change** (the Browser's cache since
  2.9.0, an assistant's earlier answers) need to learn that it changed.

Built one at a time, each would be designed twice. As one epic they share
one identity, one revision scheme and one change log. It is too large for
one release, so it is planned in stages (below), each usable on its own.

## Where things stand (2026-10-24)

| Topic | Today |
| --- | --- |
| Keys and roles | Several keys with roles (`reader`, `editor`, `admin`) in `API_KEYS_FILE` (API-8); a key sees every model (O1) |
| Who changed what | Not recorded. Every change raises the model's `revision` |
| Stale writes | Only a replacing import checks it (`expectedRevision`, BL-33); single writes do not |
| Database | SQLite by default, opened without WAL and without a busy timeout: a second writer gets "database is locked". MariaDB works (BL-5) |
| Browser | Reads only; its proxy injects one key from its `.env`; since 2.9.0 it caches elements and relationships for as long as a model is open, without noticing changes |
| MCP server | One key per installation (D5); over HTTP one shared `MCP_TOKEN` (MCP-14); writing for one writer (MCP-15, D11 to D21) |
| Limits | Page and graph limits; no rate limits, no upload limits (BL-10, BL-11) |

## Topics

### A. Identity and authentication

| ID | Item | Projects | Notes |
| --- | --- | --- | --- |
| MU-1 | A key per person: names that say who, an expiry date, rotation without downtime, a way to revoke one at once | API | **Done** in API 3.11.0: users and keys in the database, with labels, expiry and revocation, read at every request (`archimateapi.bat keys`, `/admin/…`). Was: `python -m app.keys` exists; keys are read at start. Reading the key file again while running, or keys in the database with an admin endpoint |
| MU-2 | The person's key through the MCP server over HTTP: passed through instead of the server's own key (the second option of D5) | MCP | **Done** in MCP 1.7.0 (`CLIENT_KEYS=true`). Was: The client sends its key; the server uses it for every API call of that session. Write tools follow the person's role (D11) |
| MU-3 | Sign-in with an identity provider (OAuth 2.1 / OpenID Connect, e.g. Microsoft Entra ID) instead of keys | API, MCP, Browser | The MCP authorization spec makes the MCP server an OAuth resource server; the API would accept the same tokens. Decide whether keys stay for scripts |
| MU-4 | The Browser without a shared key: each user's own key, or their sign-in; the proxy stops injecting one | Browser | **Done** in Browser 2.13.0: *Sign in* with one's own key; the proxy adds the API's admin key only on `127.0.0.1`. Was: The key setting in *Settings* exists (kept per session, EN-3); the proxy's key becomes optional, off for shared use |

### B. Authorization

| ID | Item | Projects | Notes |
| --- | --- | --- | --- |
| MU-5 | Keys or users limited to certain models, and a role per model | API | O1 and the open part of BL-11 |
| MU-6 | A model can be made read-only for everyone but its owners, as linked models already are | API | Linked models (BL-42) show the mechanism (`_refuse_if_linked`) |

### C. Concurrent writes

| ID | Item | Projects | Notes |
| --- | --- | --- | --- |
| MU-7 | Every write can carry the version it was based on, and is refused with `412` when the item (or model) changed since | API | **Done** in API 3.12.0: a version per item from its content, `If-Match`, `expectedVersion`, `412` with the item now and its last change (decision E3, T1 to T5) |
| MU-8 | Clients that handle `412`: read again, show the difference, try again or ask | MCP, Browser | **Done** in MCP 1.8.0 (`expected_version`, the refusal explained) and Browser 2.15.0 (*Delete model*); the Browser's editing (BR-11) will use it from the start |
| MU-9 | Changes that succeed or fail together: bulk endpoints in one transaction | API, MCP | **Done** in API 3.9.0 (BL-13, `POST /models/{id}/changes`) and MCP 1.4.0 (`apply_changes`) |
| MU-10 | The database under concurrent use: SQLite in WAL mode with a busy timeout for small teams; MariaDB recommended for a shared server, with pool sizes and the isolation level checked | API | **Done:** SQLite in WAL mode with a busy timeout (API 3.9.0); MariaDB measured too (3.13.2, BL-53), and with the C driver `mysqlclient` as fast as SQLite (3.18.0, BL-55). SQLite measured by the load test (3.12.0; 3.13.1 after BL-54): it carries 10 readers and 5 writers; one transaction per request, the write lock from a writing request's start. MariaDB's run: BL-53 |
| MU-11 | Imports and replaces while others work: a replace gives every item a new id, so other users' references break; lock the model for the import, or keep the ids (BL-38) | API | BL-38, BL-36 |
| MU-12 | Unique things created at the same moment: XMI identifiers (a `409` today), property definitions by name, folders by label | API | **Done** for property definitions in 3.12.0 (unique names, migration 0009); folders keep the check in the code |

### D. Seeing what others change

| ID | Item | Projects | Notes |
| --- | --- | --- | --- |
| MU-13 | The Browser notices a changed model: it asks for the revision (cheap) or listens to change events, then empties its cache and redraws, or says "the model changed" | Browser, API | **Done** in Browser 2.14.0 (polling the revision), at once from the change events in 2.26.0. Was: The cache of 2.9.0 (UP-3) keeps items for as long as a model is open; since 2.12.0 *Refresh* (BR-21) reloads by hand |
| MU-14 | Change events from the API: server-sent events per model (revision, what changed), for the Browser and the MCP server | API | **Done** in API 3.17.0: `GET /api/v2/events`, server-sent events (E5; [EPIC_STAGE3_DECISIONS.md](EPIC_STAGE3_DECISIONS.md)). Was: Optional; polling the revision may be enough |
| MU-15 | MCP resources that announce their change (`resources/updated`) | MCP | **Done** in MCP 1.11.0 (`subscriptions/listen`, `resources/subscribe`). For clients that subscribe |

### E. Record of changes and history

| ID | Item | Projects | Notes |
| --- | --- | --- | --- |
| MU-16 | A change log in the API: who, when, which item, what it was before and after | API | **Done** in API 3.11.0: the record of changes. Replaces the MCP server's log line (D20) as the record. Needs MU-1 to say who |
| MU-17 | History of an item and of a model, from the change log: `GET …/history` | API, Browser, MCP | **Done:** `GET …/history` in API 3.11.0, `model_history` in MCP 1.7.0, *History* in Browser 2.14.0. "Who changed this, and when?" |
| MU-18 | Undo a change, or go back to a revision | API | D21 left undo out; with MU-16 it becomes possible. Decide how far back, and what happens to later changes |
| MU-19 | How long the change log is kept, and its size | API | **Done** in API 3.11.0: `CHANGE_LOG_DAYS` (kept for ever by default) |

### F. The MCP server over HTTP for several users

| ID | Item | Projects | Notes |
| --- | --- | --- | --- |
| MU-20 | The MCP server on a shared machine: TLS (behind a reverse proxy), the host and port, sessions of the streamable HTTP transport, more than one process | MCP | Phase 3 of the MCP plan |
| MU-21 | Limits per user: requests per minute, result sizes, concurrent sessions | MCP, API | The rate limiting of BL-11; BL-10 |
| MU-22 | Clients to document: Claude Desktop and Claude Code against a remote server, and others that only connect to OAuth-protected servers | MCP | With MU-3 |

### G. Running a shared installation

| ID | Item | Projects | Notes |
| --- | --- | --- | --- |
| MU-23 | The API, the MCP server and the Browser as services that start on their own (Windows service or containers) | all | |
| MU-24 | Logs that name the user of every request; health and simple monitoring | API, MCP | **Done** for the logs in API 3.11.0 (every request's user, key and request id; `X-Request-Id`); `/health` checks the database. BL-12 |
| MU-25 | Backups that are consistent while people write (SQLite online backup, MariaDB dumps), and restoring one | API | |
| MU-26 | Updates while users are connected: announce, refuse writes for the moment, update, come back | all | `deploy.ps1` refuses while a server runs; it would gain a maintenance step |
| MU-27 | Load test: several users reading and writing on a model of the real model's size | API | **Done** for SQLite: `tests/load/run_load.py` (3.12.0); the MariaDB run with BL-53 |

### H. Editing in the Browser

| ID | Item | Projects | Notes |
| --- | --- | --- | --- |
| MU-28 | Editing names, documentation, properties and relationships in the Browser, behind an edit mode | Browser | **Done** in Browser 2.22.0 to 2.25.0 (created views, *✎ Edit*, the palette, deleting and filing; [BROWSER_EDITING.md](BROWSER_EDITING.md)). BR-11. Not needed for several users, but it is what makes the Browser a second writer, so it should use MU-7 and MU-8 from the start. Its first step is created views (BL-56, BR-25, [CREATED_VIEWS.md](CREATED_VIEWS.md)): content created here as a layer over a read-only source. The editing itself: [BROWSER_EDITING.md](BROWSER_EDITING.md) (proposed 2026-10-29): only API-mastered models, linked ones stay read-only |

### I. Rules

| ID | Item | Projects | Notes |
| --- | --- | --- | --- |
| MU-29 | `RELATIONSHIP_RULES` per model instead of one setting for the API | API | BL-51 noted it |

## Stages

Each stage is a release of the projects concerned and usable on its own.

1. **Who and when** (MU-1, MU-2, MU-4, MU-16, MU-24): a key per person
   through every layer, and a change log that names them. Small, and
   everything later builds on it. Decided 2026-10-26
   ([EPIC_STAGE1_DECISIONS.md](EPIC_STAGE1_DECISIONS.md)); the API's part
   (MU-1, MU-16, MU-24, and the start of MU-17) is **done in 3.11.0**,
   the clients' in MCP 1.7.0 (MU-2) and Browser 2.13.0 (MU-4): **stage 1
   is done**.
2. **Safe concurrent writes** (MU-7, MU-8, MU-9, MU-10, MU-12): writes
   checked against the version they were based on, transactions for many
   changes, the database set up for concurrent use, a load test. Decided
   2026-10-26 ([EPIC_STAGE2_DECISIONS.md](EPIC_STAGE2_DECISIONS.md)): MU-7
   and MU-12 are **done in API 3.12.0**, MU-8 in MCP 1.8.0 and Browser
   2.15.0; MU-9 and MU-10 came before (API 3.9.0); the load test
   (`tests/load/`) is run on SQLite and on MariaDB (BL-53, BL-55): **stage 2
   is done**.
3. **Fresh readers** (MU-13, MU-14, MU-15): the Browser and the MCP
   server notice changes. MU-13 is **done** in Browser 2.14.0 (it polls
   the revision); E5 decided 2026-10-30 for server-sent events
   ([EPIC_STAGE3_DECISIONS.md](EPIC_STAGE3_DECISIONS.md)): MU-14 is
   **done in API 3.17.0**, the Browser listens to it in 2.26.0, and MU-15
   is done in MCP 1.11.0: **stage 3 is done**.
4. **Shared server** (MU-3, MU-5, MU-6, MU-20 to MU-23, MU-25, MU-26):
   sign-in, model permissions, the MCP server and the API on a shared
   machine, limits, operations.
5. **Collaboration** (MU-11, MU-17, MU-18, MU-19, MU-28, MU-29): history
   (**done**: the API's `/history` in 3.11.0, `model_history` in MCP 1.7.0,
   *History* in Browser 2.14.0), editing in the Browser (**done** in 2.22.0
   to 2.25.0); left: undo (MU-18), imports without breaking others' work
   (MU-11), relationship rules per model (MU-29).

The order of 3 and 4 can change: a team on one machine behind a firewall
needs 3 before 4; a server reachable from outside needs 4 first.

## Decisions to take when the epic starts

For stage 1 they are worked out, with the decisions of its own (S1 to S16),
in [EPIC_STAGE1_DECISIONS.md](EPIC_STAGE1_DECISIONS.md) (2026-10-26).
Stage 2's (T1 to T10, with E3 and E4) are in
[EPIC_STAGE2_DECISIONS.md](EPIC_STAGE2_DECISIONS.md) (decided 2026-10-26: E3 a version per item; E4 both, measured).
Stage 3's (U1 to U10, with E5) are in
[EPIC_STAGE3_DECISIONS.md](EPIC_STAGE3_DECISIONS.md) (decided 2026-10-30: the recommendations; E5 server-sent events).

| # | Question | Options |
| --- | --- | --- |
| E1 | Who uses it, and from where | a team in one network · people outside the network too (then MU-3 and TLS are a must) |
| E2 | Sign-in | keys per person · an identity provider (which one) · both |
| E3 | Grain of the stale-write check (MU-7) | the model's revision · a version per item |
| E4 | Database of a shared installation | SQLite in WAL mode for small teams · MariaDB only |
| E5 | Change events (MU-14) | polling the revision · server-sent events |
| E6 | Undo (MU-18) | none · the last change of a user · back to any revision |

## Related

* This API: `IMPROVEMENTS.md` (BL-10, BL-11, BL-12, BL-13, BL-36, BL-38,
  BL-51), `PLAN.md` (O1).
* The MCP server: `PLAN.md` (D5, D11 to D21, phase 3, MCP-15, MCP-16).
* The Browser: `IMPROVEMENTS.md` (BR-11, EN-3), `PLAN.md` (UP-3).
