# Stage 3 of the multi-user epic: decisions to take

*Written 2026-10-30. **Decided 2026-10-30: the recommendations, all ten.** Done: the API's part (U1 to U7) in 3.17.0, the Browser's (U8, U9) in 2.26.0, the MCP server's (U10) in 1.11.0.* Stage 3 of
[EPIC_MULTIUSER.md](EPIC_MULTIUSER.md), **"fresh readers"**: the Browser and
the MCP server learn of a change when it happens, not up to 15 seconds later.
It covers MU-14 (change events from the API) and MU-15 (MCP resources that
announce their change), and the epic's decision E5. MU-13 is done (Browser
2.14.0 polls the revision). Each decision below has its options, what follows
from each, and a recommendation (**bold**). Answer per number, or "go with
your recommendations".

## Where things stand

| Topic | Today |
| --- | --- |
| The Browser | Every 15 s while the page is visible (`changeCheckSeconds`), `GET /models/{id}`; a higher `revision` shows the change bar (*Refresh*, *Show changes*, *Dismiss*), with who changed what for editors (`/history`). Its own changes are known by counting (`ownChange`) |
| The record of changes | Every change of every writer is a row of `change_log` (3.11.0): id, time, model, revision, user, client, request id, op, kind, item, before and after. Also the scheduler's updates of linked models and imports |
| Who may read it | `/history` needs the role editor: before and after can hold any content |
| The API's process | One uvicorn process; synchronous SQLAlchemy in FastAPI's thread pool. BL-55 considers several worker processes for MariaDB |
| Authentication | `X-API-Key` header. The Browser sends it with `fetch`; the browser's `EventSource` cannot send headers |
| Request ids | The API takes a client's `X-Request-ID` and writes it into `change_log.request_id` |
| The MCP server | Reads on each call, keeps no cache. Resources `archimate://models`, `…/views/{view}`, `…/elements/{element}` (MCP-12). The SDK (mcp 2.3) supports `resources/subscribe` and `notifications/resources/updated` |

**The case to solve.** Jana has *Order Handling* open in the Browser while
the assistant, at Petr's request, adds three relationships to it. Today Jana
sees the bar up to 15 seconds later, and every open Browser asks the API
every 15 seconds whether anything changed, even when nothing did. With stage
3 the bar appears within about a second, with who changed what, and a quiet
model costs no requests.

---

## A. The events (MU-14)

### U1 (E5). How changes reach a client

| Option | What follows |
| --- | --- |
| a. Keep polling the revision | Works today. Up to `changeCheckSeconds` late; one request per open page every 15 s even when nothing changes |
| **b. Server-sent events** (`text/event-stream` over a long `GET`) | Plain HTTP, one direction (server to client), which is all that is needed; reconnecting and resuming (`Last-Event-ID`) are part of the format; passes proxies that pass HTTP. One open connection per listening page |
| c. WebSockets | Two directions, not needed; another protocol for proxies, keys and tests |

**Recommendation: b**, with polling kept as the fallback (U9).

### U2. Where the events come from

| Option | What follows |
| --- | --- |
| a. Published in the API's process when a transaction commits (the change log's `before_commit`) | Immediate. But only this process's writes: with several worker processes (BL-55) a listener misses the others' changes; a commit that fails after publishing would announce a change that did not happen |
| **b. The API reads `change_log` for rows newer than the last one it saw**, about once a second, and only while someone listens; one reader per process, fanned out to its listeners | Every writer is seen: other worker processes, the scheduler, a script on the database. Only committed changes. Costs one small indexed query a second per process while anyone listens, nothing otherwise. Up to about a second late |

**Recommendation: b.** It stays right when BL-55 adds worker processes, and
the change log is already the record of what happened.

### U3. One stream per model, or one for all

| Option | What follows |
| --- | --- |
| a. `GET /api/v2/models/{id}/events` | Simple. But a new or deleted model (the Browser's model list, the MCP resource `archimate://models`) is no model's event |
| **b. `GET /api/v2/events`, optionally `?model=` (repeatable)** | One connection per page, also for the list of models: imports, deletes, renames and links reach it. The Browser listens with `model=` the open one; changes of the list come always |

**Recommendation: b.** Events of other models than the ones asked for are
left out, except model-level ones (created, deleted, renamed, linked,
unlinked), which every listener gets.

### U4. What an event says

| Option | What follows |
| --- | --- |
| a. Only the model and its new revision | Enough for "something changed"; the client asks `/history` for more |
| **b. One event per change: its id, the model, revision, time, op, kind, the item's id and name, and (for keys that may read `/history`) user and client** | The bar can say who changed what without another request; the MCP server knows which element or view changed. No before and after: those stay in `/history` |
| c. The whole change entry | Before and after reach readers, which `/history` keeps from them (3.11.0) |

**Recommendation: b.** A transaction of many changes (the changes endpoint,
an import) is one event with a `count` and the first changes listed (up to
20), not hundreds of events: an import is one `import` event. User and client
follow `/history`'s rule: given to editors and admins, left out for readers.

### U5. How the Browser authenticates the stream

| Option | What follows |
| --- | --- |
| **a. `fetch` with the `X-API-Key` header, reading the stream itself** | The key goes the way it goes for every other request. `EventSource` is not used; the Browser parses the few lines of the format itself (about 60 lines) and reconnects itself |
| b. The key in the query string (`?key=`) for `EventSource` | Keys end up in logs, proxies and the browser's history: no |
| c. A short-lived ticket from `POST /events/ticket`, then `EventSource` with `?ticket=` | Works with `EventSource`; one more endpoint and a store of tickets |

**Recommendation: a.**

### U6. Resuming after a dropped connection

| Option | What follows |
| --- | --- |
| a. None: after a reconnect the client compares the revision | Simple; the bar still appears, but without who and what |
| **b. The event id is the change entry's id; with `Last-Event-ID` (or `?after=`) the API sends what came since, from `change_log`** | Nothing is lost across a short drop (a laptop waking up). After more than 500 entries, or an id that is gone (the log trimmed, MU-19), one `reset` event: "reload" |

**Recommendation: b.** The log is already there; resuming costs a query.

### U7. Keeping connections alive, and limits

**Proposed, no options needed:** a comment line every 25 seconds (proxies and
browsers drop quiet connections); `Cache-Control: no-store` and
`X-Accel-Buffering: no` (nginx would buffer otherwise); at most 20 streams per
key and 200 in all (`EVENT_STREAMS_PER_KEY`, `EVENT_STREAMS_MAX`; beyond:
`503` with `Retry-After`, and the client falls back to polling); the stream
ends when the API shuts down, and `EVENTS=false` turns the endpoint off
(`404`). The endpoint is `async`; its database reads run in the thread pool,
so a waiting listener holds no worker thread.

---

## B. The Browser (MU-13 with events)

### U8. What the Browser does with an event

| Option | What follows |
| --- | --- |
| **a. The same bar as now, at once, with who and what from the event** | Nothing redraws under the user's hands; they choose when to load. The least to change, and the safest while editing |
| b. Reload what changed by itself (the item in the details, the diagram if it shows it) | Fresher; but a diagram moving while someone looks or edits is confusing, and needs care for every kind of change |

**Recommendation: a.** Two small additions: the list of models in the tree
follows created, deleted and renamed models by itself (nothing is open
there to disturb); and the page's own changes are recognised by the
`X-Request-ID` it sends with each write, instead of by counting (the
counting of `ownChange` misses a change made in another tab of the same
person).

### U9. Polling as the fallback

| Option | What follows |
| --- | --- |
| a. Events only; an older API gets no checks | Breaks the Browser against an API before 3.17.0 |
| **b. Events when the API offers them (its version from `/health` is 3.17.0 or newer, and the stream answers); polling every `changeCheckSeconds` when the stream fails or is refused (`503`), trying the stream again later** | Works with every API and behind a proxy that cuts long connections. `changeCheckSeconds` stays, as the fallback |

**Recommendation: b.**

---

## C. The MCP server (MU-15)

### U10. Change notifications to MCP clients

| Option | What follows |
| --- | --- |
| a. None | An assistant reads at each call anyway; nothing it holds goes stale except what it already said |
| **b. Resource subscriptions:** the server declares `resources.subscribe`; while a client subscribes to `archimate://models` or to an element's or a view's URI, the server listens to the API's events (one stream for all its sessions) and sends `notifications/resources/updated` for each subscribed resource that changed | MU-15 as written. Few clients subscribe today (the Claude apps attach resources but do not subscribe), so its use is for clients that do, and the stream is opened only while one does. Works over stdio and over HTTP sessions |
| c. b, and also a tool `wait_for_changes` (blocks until the model changes or a timeout) | Lets an assistant wait for a person's edit in the Browser; long tool calls time out in many clients. Not now |

**Recommendation: b.** It is small with the SDK's support, costs nothing
while no client subscribes, and is what MU-15 asks. The tools stay as they
are: they read fresh on every call.

---

## D. Releases and tests

| Release | Content |
| --- | --- |
| API 3.17.0 | `GET /api/v2/events` (U1 to U7), OpenAPI, the settings of U7 |
| Browser 2.26.0 | The stream with polling as the fallback (U5, U8, U9), own changes by request id, the model list kept current |
| MCP 1.11.0 | Resource subscriptions (U10) |

**Tests.**

* **API:** the stream against a real uvicorn on a free port (FastAPI's
  `TestClient` does not stream well): an event per transaction with the
  right fields; user and client for editors only; `?model=` filters but
  model-level events come always; resuming with `Last-Event-ID`; `reset`
  after a gap; the limits (`503`); the keep-alive; `EVENTS=false`. On
  SQLite and on MariaDB (`archimate_scratch`). The load test (`tests/load/`)
  run again with 20 listeners open, to see that writes are not slower.
* **Browser:** a unit test of the stream parser; a smoke test where a change
  made through the API shows the bar within 3 seconds with who changed it,
  and the fallback to polling when the stream is refused.
* **MCP:** a client subscribes to an element, a change through the API sends
  `notifications/resources/updated` for it, and nothing for others.

## Measured

The load test (`tests/load/run_load.py --listeners 20`), 2026-10-30, on the
real model's size (about 1000 elements, 70 views), 10 readers and 5 writers
for 60 s, with and without 20 change-event streams of the model held open:

| Database | API | Streams | Requests | Errors, lost writes | From change to event (median / 95th percentile) |
| --- | --- | --- | --- | --- | --- |
| SQLite | 3.17.0 | none | 69 to 80/s (three runs) | 0, 0 | |
| SQLite | 3.17.0 | 20 | 65/s | 0, 0 | 2.7 / 3.4 s |
| SQLite | 3.17.1 | 20 (in the load test's process) | 73/s | 0, 0 | 0.8 / 1.2 s |
| SQLite | 3.17.1 | 20 (in a process of their own) | 73/s | 0, 0 | |
| MariaDB 11.7, PyMySQL | 3.17.1 | none | 57/s | 0, 0 | |
| MariaDB 11.7, PyMySQL | 3.17.1 | 20 | 54/s | 0, 0 | 1.3 / 1.9 s |
| MariaDB 11.7, mysqlclient (BL-55) | 3.17.1 | none | 82/s | 0, 0 | |
| MariaDB 11.7, mysqlclient | 3.17.1 | 20 | 74/s | 0, 0 | 1.2 / 1.8 s |

The first run found the events about 2.5 s late under load: each pass of
the reader read the last 200 entries again (the look-back for MariaDB's
order of commits), with their before and after, and each row read waited
for its turn at the interpreter (as in BL-54); a pass took about a second.
Fixed in 3.17.1: a pass reads only the new entries and the ids missing
between them (looked for again for 30 s), only the columns an event needs,
and makes each event's text once for all its listeners. Without load an
event comes 0.5 s after its change (the reader looks once a second).

**Twenty open streams cost a team of this size a few percent at most**:
the runs with them lie within the spread of the runs without. The time
from a change to its event is the write's own time plus up to a second.

## Related

* [EPIC_MULTIUSER.md](EPIC_MULTIUSER.md): MU-13, MU-14, MU-15, E5; MU-19
  (how long the log is kept) affects U6's `reset`.
* [EPIC_STAGE1_DECISIONS.md](EPIC_STAGE1_DECISIONS.md): the record of
  changes and who may read it.
* `IMPROVEMENTS.md`: BL-55 (worker processes), which U2 b keeps working.
