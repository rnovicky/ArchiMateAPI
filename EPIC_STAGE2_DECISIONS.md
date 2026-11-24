# Stage 2 of the multi-user epic: decisions to take

*Written 2026-10-26. **Decided 2026-10-26: the recommendations, all ten.*** Stage 2 of
[EPIC_MULTIUSER.md](EPIC_MULTIUSER.md), **"safe concurrent writes"**: when
two people (or a person and an assistant) change the same model at the same
time, no change is lost unnoticed. It covers MU-7, MU-8, MU-10 and MU-12,
and the epic's decisions E3 and E4. Each decision below has its options,
what follows from each, and a recommendation (**bold**). Answer per number,
or "go with your recommendations".

## Where things stand

| Topic | Today |
| --- | --- |
| Changes in one transaction | Done (BL-13, MU-9): `POST /models/{id}/changes`, all or nothing |
| Stale-write check | Only for a model as a whole: `expectedRevision` of the changes endpoint and of a replacing import (`412`). The single endpoints (`PUT`, `DELETE` of an element, relationship, view, folder, property) have none: **the last write wins**, silently |
| The model's `revision` | Grows with every change anywhere in the model; the ETags of the read helpers are built from it |
| Who changed what | The record of changes (3.11.0) knows who changed an item last, and from what to what |
| Readers | The Browser notices a changed model and offers to reload (2.14.0) |
| Database | SQLite in WAL mode with a busy timeout (3.9.0): writers wait for each other instead of failing. MariaDB works; 0008 not yet run on it (BL-53). No load test (BL-10) |
| Uniqueness | XMI identifiers are unique per model in the database (`409`). Property definitions by name and folders by label are kept unique by the code, not the database |
| Clients | The MCP server's write tools read an item and write it in the same call, a moment later; what the assistant saw minutes before is not checked. The Browser writes little (import, replace, update from file, delete a model) |

**The case to solve.** Jana reads *Order Handling* in the Browser; the
assistant renames it to *Order handling process*; Jana, not seeing it,
changes its documentation and saves the old name with it. Today the
assistant's rename is lost without a word. With stage 2, Jana's save is
refused (`412`), she is told who changed what, and she decides.

---

## A. The check (MU-7)

### T1 (E3). What a write is checked against

| Option | What follows |
| --- | --- |
| a. The model's `revision` | Exists. But any change anywhere in the model refuses every other writer: with an assistant writing all the time, people's saves are refused for changes that have nothing to do with theirs |
| b. A version number per item (a column `version` on elements, relationships, views, folders, …) | Exact and cheap to compare; needs a migration on every content table, and every write path (also the changes endpoint, imports) must raise it |
| **c. A version per item computed from its content**: the hash of what the API answers for the item (fields and properties), given as its `ETag` | Per item, like b, **without a migration**: the API computes it when it answers and when it checks. A change that sets the same values again does not count as a conflict. Slightly more work per check (read the item, hash it) |

**Recommendation: c.** It is standard HTTP (`ETag` and `If-Match`), the
check is per item, and no table changes. The model's `revision` stays for
operations on the model as a whole (replace, many changes at once).

### T2. How a client says which version it saw

| Option | What follows |
| --- | --- |
| **a. `If-Match: <ETag>` on `PUT` and `DELETE` of an item; in the changes endpoint, `expectedVersion` per operation** | Standard; clients that send nothing work as today |
| b. A field `expectedVersion` in the body of every write | One way for all, but not the HTTP way, and `DELETE` has no body |

**Recommendation: a.** Every `GET` of an item, and every write's answer,
carries the item's `ETag`; the item JSON also has it as `version`, for
clients that cannot read headers (and for the MCP server's answers).

### T3. Optional or required

| Option | What follows |
| --- | --- |
| **a. Optional**: a write without `If-Match` is accepted as today; a setting `REQUIRE_IF_MATCH=false` can make it required (`428 Precondition Required`) | Nothing breaks; scripts keep working; our own clients always send it |
| b. Required from the start | Safe at once; breaks every script and older client |

**Recommendation: a.**

### T4. Which writes are checked

| Option | What follows |
| --- | --- |
| a. Elements and relationships only | The common case; views and folders stay last-write-wins |
| **b. Every `PUT` and `DELETE` of an item**: elements, relationships, views (and their nodes and connections), folders, property definitions, property values, metadata, and the model itself (`PUT /models/{id}`, by its `revision`) | One rule, no exceptions to explain |

**Recommendation: b.** Creating needs no check: a new item conflicts with
nothing (a duplicate XMI identifier is a `409` already).

### T5. What a refused write answers

| Option | What follows |
| --- | --- |
| a. `412` with *changed since you read it* | The client has to find out what changed |
| **b. `412` with the item as it is now (and its `ETag`), and the last change from the record: who, when, which fields from what to what** | The client can show the difference and let the person decide at once, without another request |

**Recommendation: b.** The code `PRECONDITION_FAILED`, the current item in
`current`, the last entry of the record in `lastChange`.

## B. The clients (MU-8)

### T6. The MCP server

| Option | What follows |
| --- | --- |
| a. Keep reading and writing in the same call (protects only that moment) | No change; what the assistant saw earlier is not checked |
| **b. `get_element`, `get_relationship`, `get_view` answer the item's `version`; the write tools take an optional `expected_version`, and use it in `If-Match`; without it they use the version read in the same call. A `412` reaches the assistant with who changed what, and the server's instructions say: read again, tell the user, then decide** | The assistant's edits are checked against what it showed the user. `apply_changes` gets `expected_version` per change |

**Recommendation: b.**

### T7. The Browser

| Option | What follows |
| --- | --- |
| **a. Nothing now**: it hardly writes; its editing (BR-11, stage 5) sends `If-Match` from the start and shows a `412`'s difference | No work now |
| b. `If-Match` (the model's revision) also on *Delete model* | Protects against deleting a model someone just changed; small |

**Recommendation: a, plus b** (small, and deleting is the costliest write).

## C. The database (MU-10, MU-12)

### T8 (E4). The database of a shared installation

| Option | What follows |
| --- | --- |
| a. SQLite only | One file, no server; writes are serialised. Fine for a few people |
| b. MariaDB only | A database server to run; better under many writers |
| **c. Both, with a measured recommendation**: a load test (MU-27, BL-10) on a model of the real one's size, SQLite in WAL mode against MariaDB, gives the number of people up to which SQLite is enough | The documents say "SQLite up to about N writers, MariaDB above", from numbers, not guesses |

**Recommendation: c.** It needs BL-53 (0008 on MariaDB) first: a MariaDB
run of yours.

### T9. The load test

| Option | What follows |
| --- | --- |
| **a. A script in the API (`tests/load/`, not part of the normal tests)**: N simulated users reading (search, details, diagrams) and M writing (renames, properties, changes in one transaction), against a copy of a model; it reports answer times (median, 95th percentile), refusals (`412`, `409`), errors and "database is locked" | Repeatable, before each release that touches writing; also checks that no write is lost (every write's effect is read back) |
| b. A tool (Locust, k6) | Nicer reports; another tool to install |

**Recommendation: a**, with only the Python standard library and `httpx`,
like the tests.

### T10. Unique names created at the same moment

| Option | What follows |
| --- | --- |
| a. As today: the code checks, inside the transaction | SQLite serialises writers, so the check holds there; on MariaDB two writers can both pass the check |
| **b. Database constraints where the data allows**: unique property definition names per model (a migration, after checking that no model in a database has two definitions of one name, else a message); folders keep the check in the code, since imported models may have two folders of one name side by side | Holds on both databases for property definitions, which are created implicitly (`set_property`), the likeliest race |
| c. Locks (`SELECT … FOR UPDATE`) | MariaDB only; easy to get wrong |

**Recommendation: b**, the migration checked by the load test on both
databases.

---

## The plan if the recommendations are taken

| Release | Content | Effort |
| --- | --- | --- |
| API 3.12.0 | Item ETags and `version` (T1, T2), `If-Match` on every `PUT`/`DELETE` of an item and `expectedVersion` in the changes endpoint (T4), optional with `REQUIRE_IF_MATCH` (T3), the `412` answer with the current item and the last change (T5); unique property definition names (T10, migration 0009) | M |
| MCP 1.8.0 | `version` in the answers, `expected_version` in the write tools and `apply_changes`, the `412` explained (T6) | S |
| Browser 2.15.0 | `If-Match` on *Delete model* (T7) | S |
| Load test | `tests/load/` in the API, run on SQLite and MariaDB; the recommendation in the documents (T8, T9) | M, after BL-53 |

## Measured (T8, T9)

The load test (`tests/load/run_load.py`) on SQLite in WAL mode, on the
developer's machine, 2026-10-26, API 3.12.0:

| Model | People | Requests | Errors | Lost writes | Answer times (median / 95th percentile) |
| --- | --- | --- | --- | --- | --- |
| Synthetic (30 elements) | 8 readers, 4 writers, 30 s | 2400 (80/s) | 0 | 0 | element 55 / 91 ms, rename 152 / 354 ms, search 194 / 545 ms |
| The real model's size (about 1000 elements, 70 views) | 10 readers, 5 writers, 60 s | 3700 (61/s) | 0 | 0 | element 20 / 40 ms, rename 58 / 607 ms, view 191 / 408 ms, search 1.9 / 3.4 s (BL-54) |
| The same, API 3.13.1 (BL-54 fixed) | 10 readers, 5 writers, 60 s | 4977 (82/s) | 0 | 0 | element 43 / 80 ms, rename 122 / 962 ms, view 334 / 713 ms, search 207 / 379 ms (three times as many searches in the minute) |
| **MariaDB 11.7**, API 3.13.1, 2026-10-27 | 10 readers, 5 writers, 60 s | 3331 (55/s) | **716** | 0 | writers of one model refused (1020) or deadlocked (1213) |
| MariaDB 11.7, API 3.13.2 (fixed) | 10 readers, 5 writers, 60 s | 3354 (56/s) | 0 | 0 | element 134 / 184 ms, rename 454 / 591 ms, view 281 / 369 ms, search 307 / 405 ms |

Its first runs found two faults, fixed in 3.12.0: a request's reads saw
different states of the database, and a check and its write were not one
step (now one SQLite transaction per request, the write lock held by a
writing request from its start); and authentication read the database on
the event loop, stopping every request for up to 10 s. **SQLite carries a
team of this size.** The comparison with MariaDB waits for its run (BL-53).

The MariaDB run (BL-53, 2026-10-27, on the user's MariaDB 11.7) found that
writers of one model failed when they came at the same time: MariaDB 11.6
and later refuse a write of a row changed after the transaction's snapshot,
and every write changes the model's row. Fixed in 3.13.2: a writing request
locks its model's row first. **Both carry a team of this size**, without
errors or lost writes. SQLite is the faster of the two here (82 against 56
requests/s): the API runs in one process and its MariaDB driver decodes rows
in Python (BL-55). MariaDB is for an installation that wants a database
server for its own reasons (backups, other tools, several API processes).

## Answers

| # | Decision | Answer |
| --- | --- | --- |
| T1 | What a write is checked against | c. a version per item from its content (API 3.12.0) |
| T2 | How a client says which version it saw | a. `If-Match`; `expectedVersion` in the changes endpoint (API 3.12.0) |
| T3 | Optional or required | a. optional, `REQUIRE_IF_MATCH` (API 3.12.0) |
| T4 | Which writes are checked | b. every `PUT` and `DELETE` of an item, the model by its revision (API 3.12.0) |
| T5 | What a refused write answers | b. `412` with `current` and `lastChange` (API 3.12.0) |
| T6 | The MCP server | b. `version` and `expected_version` (MCP 1.8.0) |
| T7 | The Browser | a, plus b: `If-Match` on *Delete model* (Browser 2.15.0) |
| T8 | The database of a shared installation | c. both, measured: both carry 10 readers and 5 writers without errors; SQLite is faster in one process (82 against 56 requests/s); MariaDB for its own reasons (API 3.13.2) |
| T9 | The load test | a. `tests/load/` in the API |
| T10 | Unique names | b. unique property definition names, migration 0009 (API 3.12.0) |
