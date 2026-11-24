# Stage 1 of the multi-user epic: decisions to take

*Written 2026-10-26. **Decided 2026-10-26: the recommendations, all sixteen.*** Stage 1 of
[EPIC_MULTIUSER.md](EPIC_MULTIUSER.md), **"who and when"**: a key per
person through every layer, and a record of changes in the API that names
them. It covers MU-1, MU-2, MU-4, MU-16 and MU-24, and the epic's decisions
E1 and E2. Each decision below has its options, what follows from each, and
a recommendation (**bold**). Answer per number, or "go with your
recommendations".

## Where things stand

| Layer | Today |
| --- | --- |
| API | `API_KEY` (admin, named "default") and `API_KEYS_FILE`: name, role, SHA-256 of the key; read once at start. No expiry, no revocation without a restart. `GET /auth/me` names the key |
| Browser | One key per page: typed into *Settings* (per person, optional), else the proxy adds `ARCHIXMI_API_KEY`, else the API's admin key when the folders sit side by side |
| MCP server | One key per installation (`API_KEY` in its `.env`). Over HTTP every client shares it; `MCP_TOKEN` only guards the door |
| Who changed what | Not recorded in the API. The MCP server writes `changes.log` with the key's name (D20), which over HTTP is the server's, not the person's |
| Logs | The API's log lines do not name the key |

## What stage 1 delivers

1. **People and their keys in the API**: each person (user) has a name and
   a role, and one or more keys; keys can expire and be revoked at once,
   without a restart.
2. **Every layer sends the person's key**: the Browser (each user signs
   in with their key), the MCP server over HTTP (each client's own key),
   scripts (their own key).
3. **A record of changes in the API**: who, when, which item, before and
   after, written in the same transaction as the change.
4. **Logs that name the user** of every request.

Not in stage 1: sign-in with an identity provider, keys for certain models
only, history views and undo (stages 4 and 5). Stage 1 is built so that
they can follow without redoing it.

---

## A. Scope

### S1 (E1). Who uses it, and from where

| Option | What follows |
| --- | --- |
| **a. A team inside one network** (office, VPN), on one shared machine | Keys over plain HTTP inside the network are acceptable for a start; TLS is advised but not required. Stage 4 (outside access) can come later |
| b. Also people outside the network | TLS is a must from the start (a reverse proxy), and sign-in with an identity provider (MU-3) moves forward: keys alone are weak on the internet |
| c. Still one person, several tools | Stage 1 is mostly the record of changes; keys per person matter little |

**Recommendation: a.** It is what stage 1 can serve well, and it does not
close b: the same users and keys get tokens from an identity provider
later.

### S2 (E2). How people sign in

| Option | What follows |
| --- | --- |
| **a. Keys per person now; an identity provider later (stage 4), keys staying for scripts** | Small: builds on what exists. A person copies their key once into the Browser and the MCP client |
| b. An identity provider now (e.g. Microsoft Entra ID, OpenID Connect) | Best for users (single sign-on), but needs the provider's app registration, token checks in the API, a sign-in flow in the Browser and OAuth in the MCP server: the size of stage 4 |
| c. Both now | The most work; only worth it with b's need |

**Recommendation: a.** The API is built around a *user* (S4), so that a
token from a provider can later map to the same user.

## B. Users and keys in the API (MU-1)

### S3. Where users and keys are kept

| Option | What follows |
| --- | --- |
| a. The key file, read again when it changes | No migration. But nothing can be written back: no "last used", no revocation from a tool, expiry only by editing the file |
| **b. Tables in the database** (`users`, `api_keys`), managed with admin endpoints and the existing command line (`python -m app.keys`, `archimateapi.bat keys …`) | One migration. Revocation, expiry and "last used" work at once and without a restart; the record of changes refers to the user. Backed up with the database |
| c. Both: the file for a few fixed keys, the database for people | Two places to look; only for compatibility |

**Recommendation: b**, with the current file and `API_KEY` still read at
start (see S16), so that nothing breaks on update.

### S4. A key per person, or users with keys

| Option | What follows |
| --- | --- |
| a. One key = one person (as today, with a better name) | Simple; but a person with a Browser key and an MCP key appears as two, and rotating means a moment with no valid key |
| **b. A user (name, display name, role) with several keys**, each with a label ("Browser", "MCP on laptop", "script") | The record names the user, and the key used; a new key can be made before the old one is revoked (rotation without downtime); revoking one key leaves the others |

**Recommendation: b.** The role belongs to the user, not the key.

### S5. Expiry and rotation

| Option | What follows |
| --- | --- |
| a. No expiry | As today |
| **b. An optional expiry date per key** (none by default); `GET /auth/me` warns 14 days before; an expired key gets `401` with *expired* in the message | Admins who want it can set it; nobody is locked out by surprise |
| c. Expiry required (e.g. one year) | Safer; more work for every user |

**Recommendation: b.** Rotation is "make a new key, switch, revoke the
old"; the command line gets `keys rotate <user> <label>` that does the
first and prints the new key once.

### S6. Who manages users and keys

| Option | What follows |
| --- | --- |
| **a. Admins only** (endpoints `/admin/users`, `/admin/keys` with the role `admin`, and the command line on the server) | Small; matches a team with one or two admins |
| b. Admins, plus each user rotating or revoking their own keys (`/auth/keys`) | Handy for people with several machines; one more set of endpoints and a Browser page |

**Recommendation: a** in stage 1; b when people ask for it.

## C. The Browser (MU-4)

### S7. How a person gives the Browser their key

| Option | What follows |
| --- | --- |
| a. As today: *Settings → Connection → API key* | Works, but hidden; people forget it and fall back to the shared key |
| **b. A sign-in dialog**: when the API answers `401`, or from a *Sign in* item in the top bar; the key is kept for the browser session, or remembered with a tick; the top bar shows who is signed in, with *Sign out* | Clear who is working; the setting in *Settings* stays for those who use it |

**Recommendation: b.**

### S8. The proxy's own key

| Option | What follows |
| --- | --- |
| a. As today: the proxy adds `ARCHIXMI_API_KEY`, or the API's admin key when the folders sit side by side | Everyone who opens the Browser is that key, often admin |
| **b. The proxy adds a key only when one is set** (recommended: a reader key, for anonymous reading); the fallback to the API's admin key stays only when the Browser listens on `127.0.0.1` (one person on their own machine) | A shared installation needs a sign-in to change anything; reading can stay open, or be closed by leaving the key empty |
| c. The proxy never adds a key | Everyone signs in, even to read |

**Recommendation: b.** It changes behaviour for anyone who relied on the
admin fallback on a shared machine: the release notes say so.

## D. The MCP server (MU-2)

### S9. Whose key the MCP server uses over HTTP

| Option | What follows |
| --- | --- |
| **a. The client's own key, passed through**: the client sends `Authorization: Bearer <its API key>` instead of the shared `MCP_TOKEN`; the server checks it with the API (`/auth/me`), uses it for every API call of that session, and offers the write tools by that user's role | The API and its record see the person. The tool list can differ per session, which the server must then build per session (some work in the server) |
| b. The server's key, plus a header naming the person (`X-Acting-User`), trusted because the server's key may act for others | The server must know who the person is anyway (a login of its own); the API trusts a header: weaker, and two places of identity |
| c. Stay with one shared key over HTTP | No person in the record for HTTP clients |

**Recommendation: a.** Over **stdio** (Claude Desktop or Claude Code
starting the server) nothing changes: the key in the `.env` is the
person's own. Clients: Claude Code can send a header to an HTTP server;
Claude Desktop's remote connectors expect OAuth, which is stage 4 (MU-3,
MU-22), so Desktop users keep the server on stdio with their own key until
then. `MCP_TOKEN` stays as an option for a server that only reads.

### S10. The MCP server's own `changes.log` (D20)

| Option | What follows |
| --- | --- |
| a. Drop it once the API records changes | One record, but the tool and the assistant's intent (which tool, which call) are lost |
| **b. Keep it, off by default** (`CHANGE_LOG=` empty); the API's record is the one that counts | Useful for looking at what an assistant did; no double bookkeeping by default |
| c. Keep it on, as today | Two records to keep in step |

**Recommendation: b**, and the API's record gets the client's name (S12),
so "through the MCP server" is visible there too.

## E. The record of changes in the API (MU-16)

### S11. What one entry is

| Option | What follows |
| --- | --- |
| a. One entry per request: who, when, which endpoint and model, the new revision | Small and cheap; "what changed" needs the request body, which is not kept |
| **b. One entry per item changed**: who, when, model, revision, operation (create, update, delete, file, property), kind and id and XMI identifier of the item, the fields **before and after**; one entry for an import or replace as a whole, with its counts (and BL-36's `changes`) | Answers "who changed this element, and from what"; the base for history (MU-17) and undo (MU-18). The changes endpoint already computes `before`; the single endpoints get the same |
| c. b, plus a full copy of every item before each change | Most complete; large |

**Recommendation: b.** Entries are written in the same transaction as the
change: a change that rolls back leaves no entry.

### S12. Who an entry names

| Option | What follows |
| --- | --- |
| a. The user | Enough to answer "who" |
| **b. The user, the key's label, and the client** (`X-Client: ArchiMate MCP 1.7.0`, sent by the Browser and the MCP server; scripts may leave it out) | Tells a change made in the Browser from one an assistant made with the same person's key |

**Recommendation: b.**

### S13. How long entries are kept, and what deleting a model does

| Option | What follows |
| --- | --- |
| **a. Kept for ever by default; a setting `CHANGE_LOG_DAYS` deletes older ones** (once a day). Deleting a model keeps its entries (with its name), plus one entry for the delete | A model's record survives it; for the real model's size, an estimated few MB a year at normal use |
| b. A fixed period (e.g. 365 days) | Bounded size; old answers lost |
| c. Entries go with their model | A deleted model leaves no trace |

**Recommendation: a.** MU-19 can revisit it with real numbers.

### S14. Reading the record in stage 1

| Option | What follows |
| --- | --- |
| a. None yet: the table only, read with SQL | The smallest; history comes in stage 5 |
| **b. One endpoint, `GET /models/{id}/history`**, filterable by item, user and time, paged; for editors and admins; the MCP server gets a tool `model_history` ("who changed X?") | Useful at once, small, and the start of MU-17 |
| c. b plus a history panel in the Browser | Better for people; more work (stage 5's MU-17) |

**Recommendation: b.**

## F. Logs (MU-24)

### S15. What the request log says

| Option | What follows |
| --- | --- |
| **a. Each request line names the user and the key's label, with a request id** that also goes into the record of changes and into error answers | Enough to trace a problem from a user's report to the log and the record |
| b. a, as JSON lines (for a log collector) | Wanted with monitoring (BL-12); a setting `LOG_FORMAT=json` can add it later |

**Recommendation: a**, JSON with BL-12.

## G. The update

### S16. What happens to today's keys

| Option | What follows |
| --- | --- |
| **a. Nothing breaks**: `API_KEY` stays the admin key "default" (a bootstrap key, with a warning in the log when it is used for everyday work); the entries of `API_KEYS_FILE` keep working, and `archimateapi.bat keys import` turns them into users of the database when you wish | Update first, move people over at your pace |
| b. The update moves the file's entries into the database and stops reading the file | One place at once; a surprise for whoever edits the file |

**Recommendation: a.**

---

## The plan if the recommendations are taken

| Release | Content | Effort |
| --- | --- | --- |
| API 3.11.0 | Users and keys in the database, admin endpoints and command line, expiry and revocation (S3 to S6, S16); the record of changes with `GET /models/{id}/history` (S11 to S14); logs naming the user (S15) | L |
| Browser 2.13.0 | Sign-in dialog, who is signed in, *Sign out*; the proxy's key only when set, admin fallback only on `127.0.0.1` (S7, S8); `X-Client` | M |
| MCP 1.7.0 | The client's key passed through over HTTP, tools by that user's role (S9); `changes.log` off by default (S10); `model_history`; `X-Client` | M |
| Documents | `ACCESS_RIGHTS.md` rewritten for users and keys; a recipe "set up a team"; the epic's stage 1 marked done | S |

In that order: the API first, then the two clients. Each release works with
the one before it (the clients without sign-in still send one key).

## Answers

| # | Decision | Answer |
| --- | --- | --- |
| S1 | Who and where | recommendation |
| S2 | Sign-in | recommendation |
| S3 | Where users and keys live | recommendation |
| S4 | Users with keys | recommendation |
| S5 | Expiry | recommendation |
| S6 | Who manages keys | recommendation |
| S7 | Browser sign-in | recommendation |
| S8 | The proxy's key | recommendation |
| S9 | MCP over HTTP | recommendation |
| S10 | MCP `changes.log` | recommendation |
| S11 | One entry is | recommendation |
| S12 | Who an entry names | recommendation |
| S13 | Keeping entries | recommendation |
| S14 | Reading the record | recommendation |
| S15 | Logs | recommendation |
| S16 | Today's keys | recommendation |
