# ArchiMate API v2: specification of improvements (API-1 – API-12, HLP-0 – HLP-10)

> **Status, 2026-10-11:** implemented in release 2.0.0, except HLP-10, which is planned for later. [`PLAN.md`](PLAN.md) lists, for each of API-1 to API-12 and HLP-0 to HLP-9, what was built, the acceptance results, and where the result differs from this text; [`CHANGELOG.md`](CHANGELOG.md) summarises the release. The text below is the specification as it was written and is not updated. Release 3.0.0 removed `/api/v1` (BL-46 in [`IMPROVEMENTS.md`](IMPROVEMENTS.md)): what this text says about serving both versions and deprecating v1 (§0.1, §0.5) is history.

This document specifies the changes for **version 2** of the ArchiMate API
(`ArchiMateAPI`). Each item comes from the observations in section 1 of
[IMPROVEMENTS.md](IMPROVEMENTS.md). They were collected while building the
ArchiMate Browser, which currently works around them.

* **Baseline:** API 1.0.0 (`/api/v1`), Alembic migrations `0001`–`0003`,
  source as of 2026-10-10. File and function names below refer to that code.
* **Scope:** API-1 to API-10 as requested. **API-11** (view folders) and
  **API-12** (text position) are also included because the same upgrade
  touches them. API-12 is optional.
* **Helpers:** **HLP-0 – HLP-10** add graph and query helpers. They move work
  the browser does on the whole model to the API and database: neighbourhood,
  subgraph, impact analysis, paths, explorer counts, folders and the property
  index.
* **Keywords:** MUST, SHOULD and MAY have the RFC 2119 meaning.
* **Sample model** for figures and acceptance tests: a large real model, with
  1,057 elements, 1,480 relationships, 72 views, 161 folders and 75
  drill-down references.

---

## Contents

0. [Cross-cutting v2 conventions](#0-cross-cutting-v2-conventions)
1. [API-1: Consistent paging limits](#api-1-consistent-paging-limits)
2. [API-2: Paged envelope for connections; view content in one call](#api-2-paged-envelope-for-connections-view-content-in-one-call)
3. [API-3: CORS support](#api-3-cors-support)
4. [API-4: Views containing an element or relationship](#api-4-views-containing-an-element-or-relationship)
5. [API-5: Model statistics](#api-5-model-statistics)
6. [API-6: Search v2](#api-6-search-v2)
7. [API-7: Fast local access on Windows](#api-7-fast-local-access-on-windows)
8. [API-8: API keys with roles (read-only access)](#api-8-api-keys-with-roles-read-only-access)
9. [API-9: Connections attached to connections](#api-9-connections-attached-to-connections)
10. [API-10: View link index](#api-10-view-link-index)
11. [API-11: Views in folders](#api-11-views-in-folders)
12. [API-12: Text position and alignment (optional)](#api-12-text-position-and-alignment-optional)
13. [Graph and query helpers (HLP-0 – HLP-10)](#graph-and-query-helpers-hlp-0--hlp-10)
14. [Database migration 0004](#database-migration-0004)
15. [Implementation order](#implementation-order)
16. [Appendix A: element type → layer](#appendix-a-element-type--layer)
17. [Appendix B: browser changes after v2](#appendix-b-browser-changes-after-v2)
18. [Appendix C: related API backlog items](#appendix-c-related-api-backlog-items)

## Overview

| ID | Title | Kind | Breaking for v1 clients | Priority | Effort |
| --- | --- | --- | --- | --- | --- |
| API-1 | Consistent paging limits (max 1000 everywhere) | fix | no | P1 | S |
| API-2 | Paged envelope for view connections; `GET …/views/{id}/content` | change + new | **yes** (connections list shape) | P1 | S |
| API-3 | CORS support | config | no | P1 | S |
| API-4 | Views containing an element / relationship | new endpoints | no | P1 | S |
| API-5 | Model statistics | new endpoint | no | P2 | S |
| API-6 | Search v2: per-kind paging, filters, ranking, property search | change | **yes** (search response shape) | P1 | M |
| API-7 | Fast `localhost` on Windows | ops / docs | no | P2 | S |
| API-8 | API keys with roles (read-only keys) | new | no (the existing key keeps full access) | P1 | M |
| API-9 | Connections attached to connections | schema + import/export | additive | P2 | M |
| API-10 | View link index (incoming/outgoing drill-down links) | new endpoints | no | P2 | S |
| API-11 | Views in folders (`refViewId`) | schema + import/export | additive | P2 | S |
| API-12 | Text position / alignment on nodes | optional extension | additive | P3 | M |
| HLP-0 | Model revision + `ETag` for caching | schema + headers | additive | P2 | S |
| HLP-1 | Multi-hop neighbourhood | new endpoint | no | P1 | M |
| HLP-2 | Subgraph of a set (+ optional nesting) | new endpoint | no | P1 | M |
| HLP-3 | Impact / dependency analysis | new endpoint | no | P2 | M |
| HLP-4 | Paths between two elements | new endpoint | no | P3 | M |
| HLP-5 | Expansion counts (explorer "+N") | new endpoint | no | P1 | S |
| HLP-6 | Degree on element lists | new parameter | no | P2 | S |
| HLP-7 | Folder and view helpers | new endpoints / parameter | no | P1 | S |
| HLP-8 | Batch fetch by ids | new parameter | no | P2 | S |
| HLP-9 | Property index and property filters | new endpoint / parameters | no | P2 | M |
| HLP-10 | Model quality report | new endpoint | no | P3 | M |

---

## 0. Cross-cutting v2 conventions

### 0.1 Versioning and coexistence with v1

* v2 routes MUST be served under **`/api/v2`**.
* `/api/v1` MUST keep working unchanged for at least one release after v2
  ships, and is then frozen; no new features are added to it.
* Every v1 response SHOULD carry these headers (RFC 8594 and RFC 9745):
  * `Deprecation: true`
  * `Link: </api/v2/…>; rel="successor-version"`, pointing to the v2 path.
  * `Sunset: <date>`, once a removal date is decided.
* Differences between v1 and v2 are limited to the items marked *breaking*
  above (API-2 connections list, API-6 search response). Everything else is
  additive, so both versions SHOULD share the services and ORM code.
  * Recommended layout: `app/routers/` keeps the shared handlers.
  * Version-specific response shaping goes into thin adapters, e.g.
    `app/routers/v1_compat.py`, or into separate modules under
    `app/routers/v2/` for the two changed endpoints.
* The fixes to v1's own behaviour MAY also be applied to v1: API-1 limits,
  API-3 CORS, API-7 binding, API-8 roles. They don't change v1's response
  shapes.

### 0.2 Paging (applies to every list endpoint)

* Every paginated list MUST return the standard envelope (`PagedResponse` in
  `app/schemas/common.py`):

  ```json
  { "items": [ … ], "total": 1480, "limit": 200, "offset": 400 }
  ```

* Query parameters: `limit` (integer, 1–1000, default 100) and `offset`
  (integer, ≥ 0, default 0).
  * Values out of range MUST be rejected with `422 VALIDATION_ERROR`, not
    clamped silently.
  * One shared dependency MUST define them, so the limits can't drift between
    routers (see API-1).
* Ordering MUST be stable and documented per endpoint, so that paging never
  skips or repeats rows: by `id`, or `sort_order` then `id`.
* Tree endpoints are documented as **unpaged**, because they return complete
  trees: `GET …/organizations` and `GET …/views/{id}/nodes`. BL-10 covers their
  size risks.

### 0.3 Errors

* The error body stays as in v1: `{ "code", "message", "details"? }`.
* New uses:
  * `403 FORBIDDEN`: authenticated, but the key's role is insufficient
    (API-8).
  * `400 BAD_REQUEST`: "exactly one of" reference rules (API-9, API-11), as
    for relationships today (BL-18).
  * `422 VALIDATION_ERROR`: out-of-range paging, unknown enum values in
    filters (API-1, API-6).

### 0.4 Health and discovery

`GET /health` MUST return:

```json
{ "status": "ok", "version": "2.0.0", "apiVersions": ["v1", "v2"] }
```

BL-6 (a real database check returning 503) is recommended in the same
change.

### 0.5 OpenAPI

* `xmi_oas.json` is served as the canonical description (`_custom_openapi`
  in `app/main.py`). It MUST be extended with the v2 paths and schemas, with
  `info.version` set to `2.0.0`.
* The v1 paths SHOULD be kept and marked `deprecated: true`.
* `servers` SHOULD list `http://127.0.0.1:8000` (see API-7).
* The OAS `limit` parameter already says `maximum: 1000`; after API-1 the code
  agrees with it.

### 0.6 Tests

Every item lists acceptance criteria. They MUST be added to the existing
pytest suite (`tests/`, see BL-1) and run against SQLite and MariaDB
(BL-5).

---

## API-1: Consistent paging limits

**Current behaviour**

* `xmi_oas.json` (`components.parameters.limit`) documents
  `limit` 1–1000, default 100.
* The code doesn't match:

  | Endpoint | Code | Max | Default |
  | --- | --- | --- | --- |
  | `GET /models/{id}/elements` | `elements.py` `Query(20, ge=1, le=200)` | 200 | 20 |
  | `GET /models/{id}/relationships` | `relationships.py` `Query(20, ge=1, le=200)` | 200 | 20 |
  | `GET /models/{id}/views` | `views.py` `limit: int = 20` | unbounded, no validation | 20 |
  | `GET /models` | `models.py` `limit: int = 20` | unbounded | 20 |
  | `GET /models/{id}/property-definitions`, `…/properties` | `limit: int = 20` | unbounded | 20 |
  | `GET …/views/{id}/connections` | `limit: int = 100` | unbounded | 100 |

* A request with `limit=1000` returns `422 … less than or equal to 200` on
  elements and relationships, but works on views. Negative values are
  accepted where nothing validates them.

**Requirements**

1. Add a shared dependency in `app/routers/_utils.py`:

   ```python
   class Paging(NamedTuple):
       limit: int
       offset: int

   def paging(
       limit: int = Query(100, ge=1, le=1000, description="Maximum number of items to return"),
       offset: int = Query(0, ge=0, description="Number of items to skip"),
   ) -> Paging:
       return Paging(limit, offset)
   ```

2. Every list endpoint MUST use it (`p: Paging = Depends(paging)`), including
   the new endpoints of API-2, API-4, API-6 and API-10.
3. Default `limit` 100, maximum 1000, `offset` ≥ 0. Out of range → `422`.
4. The maximum MUST come from one constant (e.g. `MAX_PAGE_SIZE = 1000` in
   `app/config.py`), referenced by the dependency and by the OAS. It MAY be
   configurable (`MAX_PAGE_SIZE` environment variable), with 1000 as the
   default.

**Acceptance**

* `limit=1000` returns 200 on every list endpoint.
* `limit=1001`, `limit=0` and `offset=-1` return 422 `VALIDATION_ERROR` on
  every list endpoint.
* On the sample model, `GET …/relationships?limit=1000&offset=1000` returns
  480 items with `total: 1480`.

**Client impact:** the browser pages with `limit=200` (`api.getAll()`); with
1000 the 1,480 relationships load in 2 requests instead of 8.

---

## API-2: Paged envelope for connections; view content in one call

**Current behaviour**

* `GET /models/{mid}/views/{vid}/connections` accepts `limit`/`offset`
  (default 100) but returns a **bare JSON array** (`views.py`
  `list_connections`).
* Clients can't learn the total, and must keep requesting until a short page
  arrives.
* Rendering one view takes at least three requests: the view, its nodes
  (tree) and its connections (paged).

**Requirements**

1. **v2:** `GET /api/v2/models/{mid}/views/{vid}/connections` MUST return the
   standard envelope `{items, total, limit, offset}` (`ConnectionList =
   PagedResponse[ConnectionRead]`). Order: `sort_order`, then `id`. Paging
   per §0.2.
2. **v1** keeps the bare array (compatibility). Its `limit`/`offset` MUST be
   validated as in API-1.
3. **New:** `GET /api/v2/models/{mid}/views/{vid}/content` returns everything
   needed to draw a view in one response, unpaged:

   ```json
   {
     "view": { "id": 4, "xmiIdentifier": "id-…", "name": "Order Handling View", "type": "Diagram",
               "documentation": null, "viewpoint": null, "viewpointRef": null, "sortOrder": 3, "properties": [] },
     "nodes": [ { "id": 101, "type": "Element", "x": 12, "y": 40, "w": 120, "h": 55, "elementRefId": 459,
                  "style": { … }, "children": [ … ] } ],
     "connections": [ { "id": 900, "type": "Relationship", "sourceNodeId": 101, "targetNodeId": 102,
                        "relationshipRefId": 812, "bendpoints": [ { "x": 300, "y": 90 } ], "style": { … } } ]
   }
   ```

   * `view` is `ViewRead`.
   * `nodes` has the same shape as `GET …/nodes`: a nested tree, children
     ordered by `sort_order`.
   * `connections` lists **all** connections of the view, as `ConnectionRead`
     ordered by `sort_order`.
   * Implementation: two queries (nodes, connections with
     `selectinload(Connection.bendpoints)`) plus the existing
     `_build_node_tree`. No per-connection lazy loading (N+1).
   * The response is not paged. It MAY be limited by a configurable safety cap
     (e.g. `MAX_VIEW_CONTENT_OBJECTS = 20000`): if a view exceeds it, respond
     `422` with a message to use the paged endpoints.
4. `GET …/views/{vid}/nodes` stays as is: a tree, unpaged.

**Acceptance**

* The `connections` envelope has the correct `total`.
* `content` matches the separate `nodes` and `connections` responses
  exactly, for every view of the sample model (72 views).
* `content` for an unknown view returns 404.

**Client impact:** the browser's `ModelStore.viewContent()` replaces three
calls (one of them a paging loop) with one. *Find views* (API-4) and the view
link index (API-10) remove the remaining need to download all views.

---

## API-3: CORS support

**Current behaviour:** no CORS headers. Browsers on another origin can't call
the API, so the ArchiMate Browser ships its own reverse proxy
(`server/serve.py`).

**Requirements**

1. New settings in `app/config.py` (environment variables / `.env`):

   | Setting | Type | Default | Meaning |
   | --- | --- | --- | --- |
   | `CORS_ORIGINS` | comma-separated list | empty (CORS off) | Allowed origins, e.g. `http://127.0.0.1:8090,http://localhost:8090`. `*` allowed (see 3). |
   | `CORS_MAX_AGE` | int (s) | 600 | Preflight cache time. |

2. When `CORS_ORIGINS` is not empty, `app/main.py` MUST add Starlette's
   `CORSMiddleware`:

   ```python
   app.add_middleware(
       CORSMiddleware,
       allow_origins=settings.cors_origins,
       allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
       allow_headers=["X-API-Key", "Content-Type"],
       expose_headers=["Content-Disposition", "Deprecation", "Link", "Sunset"],
       allow_credentials=False,
       max_age=settings.cors_max_age,
   )
   ```

3. Credentials (cookies) are not used, because auth is a header. So
   `allow_credentials` MUST stay `False`, which makes `*` a valid origin
   value. `*` SHOULD only be used together with read-only keys (API-8).
4. Preflight (`OPTIONS`) requests MUST succeed without an API key. The
   middleware answers them before the routers' `verify_api_key` dependency
   runs.
5. `.env.example` and README MUST document the settings and the security
   note: CORS doesn't protect the key; any page that knows a key can use it.

**Acceptance**

* With `CORS_ORIGINS=http://127.0.0.1:8090`, a preflight from that origin
  returns 200 with `Access-Control-Allow-Origin: http://127.0.0.1:8090` and
  `X-API-Key` among the allowed headers.
* A preflight from another origin gets no CORS headers.
* With the setting empty, the behaviour is identical to v1.

---

## API-4: Views containing an element or relationship

**Current behaviour:** there is no reverse lookup. To answer "which views
show element X", a client downloads the nodes of **all** views. The browser
does this with 6 parallel requests, 72 views on the sample model.

**Requirements**

1. **Element usage:** `GET /api/v2/models/{mid}/elements/{eid}/views` (paged,
   §0.2).

   ```json
   {
     "items": [
       { "view": { "id": 4, "xmiIdentifier": "id-…", "name": "Order Handling View", "type": "Diagram", "viewpoint": null },
         "nodeIds": [101, 117],
         "labelNodeIds": [] }
     ],
     "total": 3, "limit": 100, "offset": 0
   }
   ```

   * `nodeIds`: nodes with `element_ref_id = eid`.
   * `labelNodeIds`: `Label` nodes with `concept_ref_element_id = eid`.
   * A view is listed if either list is non-empty.
   * `view` is a light summary (`ViewSummary`: id, xmiIdentifier, name, type,
     viewpoint), not the full `ViewRead` with properties.
   * Order: `views.sort_order`, then `views.id`. Unknown element in that model
     → 404.
2. **Relationship usage:** `GET /api/v2/models/{mid}/relationships/{rid}/views`
   has the same shape, with `connectionIds` (connections with
   `relationship_ref_id = rid`) and `labelNodeIds` (Label nodes with
   `concept_ref_relationship_id = rid`).
3. **Filter on the views list (SHOULD):**
   `GET /api/v2/models/{mid}/views?elementId=…` and `?relationshipId=…`
   return the matching views as the normal paged `ViewRead` list.
4. **Queries.** Single indexed queries; the indexes already exist on
   `nodes.element_ref_id`, `nodes.concept_ref_element_id` and
   `connections.relationship_ref_id`. For example:

   ```sql
   SELECT n.view_id, n.id, n.type
   FROM nodes n
   WHERE n.model_id = :mid AND (n.element_ref_id = :eid OR n.concept_ref_element_id = :eid)
   ORDER BY n.view_id, n.sort_order;
   ```

   Group by view in Python, then load the view summaries with one
   `IN (...)` query.

**Acceptance**

* For every element of the sample model, the set of view ids equals the set
  computed by scanning all views' nodes.
* An element in no view returns `{"items": [], "total": 0, …}`.
* Paging works when an element appears in more than `limit` views.

**Client impact:** *Find views showing this element* becomes one request.
*Views showing this element* in context menus (browser CM-1) becomes cheap.

---

## API-5: Model statistics

**Current behaviour:** there are no aggregate endpoints. A client that wants
counts per type loads the whole model.

**Requirements**

`GET /api/v2/models/{mid}/stats`:

```json
{
  "modelId": 1,
  "elements": {
    "total": 1057,
    "byType": { "ApplicationComponent": 186, "BusinessProcess": 74, "…": 0 },
    "byLayer": { "Strategy": 12, "Business": 301, "Application": 520, "Technology": 140,
                 "Physical": 0, "Motivation": 30, "ImplementationMigration": 20, "Other": 34 }
  },
  "relationships": {
    "total": 1480,
    "byType": { "Assignment": 410, "Serving": 380, "…": 0 },
    "onRelationships": 12
  },
  "views": { "total": 72, "nodes": 2310, "connections": 1650, "drillDownLinks": 75 },
  "organizations": { "folders": 161, "items": 1400 },
  "propertyDefinitions": 14,
  "propertyValues": { "total": 3200, "byOwner": { "model": 3, "element": 3010, "relationship": 150, "view": 37 } }
}
```

* The numbers in the example are illustrative. Only the element,
  relationship, view, folder and drill-down totals are those of the sample
  model.
* `byType` lists only types with a count > 0. Keys are the
  `ElementType`/`RelationshipType` enum values.
* `byLayer` uses the mapping in [Appendix A](#appendix-a-element-type--layer).
  All eight layer keys MUST be present, including zero counts.
* `relationships.onRelationships` counts relationships with a source or
  target that is another relationship (BR-6/BL-18).
* `views.drillDownLinks` is the number of nodes plus connections with
  `view_ref_id` set (matches API-10).
* `organizations.folders` counts rows with no `ref_*` set; `items` counts
  rows with a reference (after API-11 including `ref_view_id`).
* Implementation: one `GROUP BY` query per table; no ORM object loading.
  Unknown model → 404.
* Response headers: `Cache-Control: no-cache`. The endpoint SHOULD support
  `ETag` (hash of the JSON) with `If-None-Match` → `304`.

**Acceptance**

* The counts equal the lengths of the corresponding full list endpoints on
  the sample model.
* An empty model returns zeros (with all layer keys).
* Response time under 200 ms on the sample model (SQLite).

**Client impact:** status lines and a model overview without a full load. It
is a prerequisite for lazy loading of large models (browser BR-10).

---

## API-6: Search v2

**Current behaviour** (`models.py` `search_model`):

* Case-insensitive substring match (`ILIKE '%q%'`) on name and documentation
  of elements and relationships.
* **All** matches are returned in one response (`{query, elements,
  relationships, total}`), with no paging per kind and no filters.
* Results are ordered by id (no relevance).
* Views and property values are not searchable.
* `%` and `_` in `q` are not escaped, so they act as wildcards.
* On SQLite, `ILIKE` lower-cases ASCII only, so `q=účet` does not match
  `Účetnictví`.

**Requirements (v2 endpoint `GET /api/v2/models/{mid}/search`)**

| Parameter | Type | Default | Meaning |
| --- | --- | --- | --- |
| `q` | string | `""` | Search text, matched case-insensitively as a substring. May be empty if a filter below is set (then all items matching the filters are returned). Empty `q` and no filters → empty result (200). |
| `kinds` | CSV of `elements`, `relationships`, `views` | `elements,relationships` | Which result groups to compute and return. |
| `in` | CSV of `name`, `documentation`, `properties` | `name,documentation` | Which fields `q` is matched against. `properties` = property **values** (any definition, or the one given by `property`). |
| `elementTypes` | CSV of `ElementType` | all | Filter for elements. Unknown value → 422. |
| `relationshipTypes` | CSV of `RelationshipType` | all | Filter for relationships. Unknown value → 422. |
| `layers` | CSV of layer keys (Appendix A) | all | Filter for elements by layer. Combined with `elementTypes` as intersection. |
| `property` | string | — | Property **definition name**. With `in=properties`, only values of this property are searched. Without `q`: items that **have** this property. |
| `propertyValue` | string | — | With `property`: items whose value of that property equals this (case-insensitive, exact). |
| `limit`, `offset` | §0.2 | 50 / 0 | Applied **per kind**. |

Response (only the requested kinds are present):

```json
{
  "query": "kafka",
  "elements": {
    "items": [
      { "…ElementRead fields…": "…", "match": { "fields": ["name"], "rank": 2 } }
    ],
    "total": 3, "limit": 50, "offset": 0
  },
  "relationships": { "items": [], "total": 0, "limit": 50, "offset": 0 },
  "views": {
    "items": [ { "…ViewRead fields…": "…", "match": { "fields": ["documentation"], "rank": 6 } } ],
    "total": 1, "limit": 50, "offset": 0
  }
}
```

**Matching and ranking (MUST)**

1. **Escaping:** `q` is a literal. `%`, `_` and the escape character MUST be
   escaped (`LIKE … ESCAPE '\'`).
2. **Case folding:**
   * Comparison MUST be case-insensitive for non-ASCII letters too.
   * MariaDB: the default `utf8mb4_*_ci` collations already do this.
   * SQLite: register a deterministic SQL function `casefold(text)` (Python
     `str.casefold`) on every connection, e.g. in a
     `@event.listens_for(engine, "connect")` hook in `app/database.py`. Then
     compare `casefold(name) LIKE casefold(:pattern)`.
   * Accent-insensitive matching (`ucet` → `Účet`) MAY be offered with
     `accents=ignore`, using `unicodedata` normalisation in the same SQLite
     function and an `_ai_ci` collation on MariaDB.
3. **Rank:** computed in SQL with `CASE` (lower is better):
   * 1: name equals `q`
   * 2: name starts with `q`
   * 3: a word in the name starts with `q` (after space, `-`, `_`, `.`, `(` or `[`)
   * 4: name contains `q`
   * 5: a property value contains `q` (if `in` includes `properties`)
   * 6: documentation contains `q` (if `in` includes `documentation`)

   Order by `rank`, then `name` (case-insensitive, nulls last), then `id`.
   `match.fields` lists every field that matched; `match.rank` is the best
   one.
4. **Property matching** uses `EXISTS (SELECT 1 FROM properties p JOIN
   property_definitions d ON … WHERE p.element_id = elements.id AND …)`, and
   likewise for relationships and views. It MUST NOT duplicate rows.
5. **Views** are searched in `views.name`, `views.documentation` and, with
   `in=properties`, in view property values. Views have no types; `layers`
   and `elementTypes` don't apply to them.
6. `total` per kind is the full count before paging.

**v1** keeps its current response, but SHOULD get fixes 1 and 2 (escaping,
case folding), since they correct wrong results without changing the shape.

**Performance:** on the sample model with SQLite, typical queries SHOULD
answer in under 200 ms. BL-14 (FTS5 / `FULLTEXT` indexes) is the follow-up
if larger models need it. The parameters above are designed to stay valid
with FTS.

**Acceptance**

* `q=kafka` on the sample model ranks *Kafka* (exact name) first.
* `q=50%` matches only names containing the literal `50%`.
* `q=účet` finds `Účetnictví` on SQLite and MariaDB.
* `kinds=views&q=order` returns views only.
* `property=Owner&propertyValue=finance` without `q` lists the elements and
  relationships with that value.
* Paging: elements `total` stays correct with `limit=1`.
* Unknown `elementTypes` value → 422.

**Client impact:** the browser can drop its client-side `@name=value`
property search and its "first N of total" message. It can also page results
and search views.

---

## API-7: Fast local access on Windows

**Current behaviour**

* `run.bat` starts `uvicorn app.main:app --reload …`, which binds
  `127.0.0.1` (IPv4) by default.
* On Windows, `localhost` resolves to `::1` first. The IPv6 connection
  attempt fails slowly before the client falls back to IPv4, so every
  request to `http://localhost:8000` costs about **2 s**. `127.0.0.1` is
  fast.

**Requirements**

1. **Configuration:** `HOST` (default `127.0.0.1`) and `PORT` (default
   `8000`) settings. `run.bat` MUST pass them explicitly: `uvicorn
   app.main:app --host %HOST% --port %PORT% --reload --reload-dir app
   --reload-exclude .venv`, with defaults set in the batch file.
2. **Documentation:** README, `.env.example` and the OAS `servers` entry MUST
   use `http://127.0.0.1:8000`. README MUST explain the `localhost` delay on
   Windows.
3. **Dual-stack loopback (SHOULD):** a launcher `app/__main__.py`
   (`python -m app`) that binds **both** `127.0.0.1` and `::1` on the same
   port. Then `localhost` is fast for every client:

   ```python
   import socket, uvicorn
   from app.config import settings

   def _sock(family, host):
       s = socket.socket(family, socket.SOCK_STREAM)
       s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
       if family == socket.AF_INET6:
           s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
       s.bind((host, settings.port))
       return s

   config = uvicorn.Config("app.main:app", log_level="info")
   uvicorn.Server(config).run(sockets=[_sock(socket.AF_INET, "127.0.0.1"), _sock(socket.AF_INET6, "::1")])
   ```

   * Binding `::` alone is **not** a substitute. Windows sockets default to
     `IPV6_V6ONLY=1`, so IPv4 clients would be refused.
   * If `::1` is unavailable (IPv6 disabled), the launcher MUST log a warning
     and continue with IPv4 only.
   * `--reload` stays a `run.bat` feature for development. The launcher is
     for normal runs.

**Acceptance** (Windows): with the launcher, `curl -s -o NUL -w
"%{time_total}" http://localhost:8000/health` reports under 0.1 s. Without it,
`http://127.0.0.1:8000/health` reports under 0.1 s.

**Client impact:** the browser's proxy (`server/serve.py`) uses
`http://127.0.0.1:8000` because of this. With dual-stack binding, users can
type either address.

---

## API-8: API keys with roles (read-only access)

**Current behaviour** (`app/auth.py`):

* One static key (`API_KEY`) in the `X-API-Key` header, compared with `!=`.
* Every key holder has full write access, including import and model
  deletion.
* Browsing clients have to hold the master key.

**Requirements**

1. **Roles** (ordered): `reader` < `editor` < `admin`.

   | Role | Allowed |
   | --- | --- |
   | `reader` | All `GET`/`HEAD` endpoints (including export, search, stats). |
   | `editor` | `reader` + `POST`/`PUT`/`DELETE` on model **content**: elements, relationships, property definitions and values, metadata, organizations, views, nodes, connections. |
   | `admin` | `editor` + `POST /models` (create), `POST /models/import`, `PUT /models/{id}`, `DELETE /models/{id}`. |

2. **Key configuration:**
   * `API_KEY` (existing) stays valid with role `admin`, named `default`, so
     v1 deployments keep working unchanged.
   * Additional keys come from `API_KEYS_FILE` (path to a JSON file,
     optional):

     ```json
     [
       { "name": "archimate-browser", "role": "reader", "sha256": "9f2c…e1" },
       { "name": "ci-import",        "role": "admin",  "sha256": "41aa…07" }
     ]
     ```

   * Keys are stored as **SHA-256 hex digests** of the key string, never in
     plain text.
   * A helper `python -m app.keys hash <key>` prints the digest for the file.
   * The file is read at startup; a change needs a restart. Hot reload MAY be
     added.
3. **Verification:**
   * Hash the presented key and compare with `hmac.compare_digest` against
     every configured digest (constant time).
   * The single plain `API_KEY` is also compared in constant time.
   * Keys MUST never be logged. Logging the key *name* is allowed.
4. **Enforcement:**
   * Replace `verify_api_key` with `require_role(role)`, a dependency factory
     returning the authenticated principal `{name, role}`.
   * Routers keep `dependencies=[Depends(require_role(Role.reader))]`.
     Mutating routes add `Depends(require_role(Role.editor))` or `admin`.
   * Alternatively, a single dependency derives the needed role from the HTTP
     method plus an explicit admin list. Either way, the role table above
     MUST hold, and a test MUST cover every route.
5. **Responses:**
   * Missing or unknown key → `401 UNAUTHORIZED` (as today).
   * Known key with insufficient role → `403 FORBIDDEN`, e.g. message
     `"API key 'archimate-browser' has role 'reader'; 'editor' is required."`.
6. **Discovery:** `GET /api/v2/auth/me` returns the principal (any role):

   ```json
   { "name": "archimate-browser", "role": "reader", "permissions": ["read"] }
   ```

   `permissions` is derived from the role: `read`; plus `write` for editor;
   plus `import` and `deleteModel` for admin.
7. **Optional (MAY):** per-key model scope (`"models": [1, 3]`). Requests for
   other models return 404, so their existence isn't revealed. Rate limiting
   stays in BL-11.

**Acceptance**

* For every route × role combination: the expected 200/201/204 or 403.
* No key → 401; wrong key → 401.
* `API_KEY` alone (no file) behaves exactly like v1.
* `auth/me` returns the right role.
* A log check confirms no key string appears in the logs.

**Client impact:**
* The browser can run with a reader key, so its proxy no longer needs the
  master key.
* It can hide *Import*/*Delete model* when `auth/me` doesn't grant them
  (browser BR-13 follow-up).
* With API-3, a reader key makes direct browser access (without the proxy)
  acceptable.

---

## API-9: Connections attached to connections

**Current behaviour**

* `connections.source_node_id`/`target_node_id` can only reference **nodes**
  (`app/models/connection.py`).
* The exchange format allows a connection's `source`/`target` to be a
  **node or a connection** (`archimate3_Diagram.xsd`: `ConnectionSourceRef` /
  `ConnectionTargetRef` refer to `ViewConceptKey` = `node | connection`). This
  is how views show a relationship attached to another relationship (BR-6).
* `xmi_import.py` `_insert_connections` resolves endpoints against
  `xmi_to_node` only. A connection ending on a connection is **dropped** with
  the warning "missing source/target/relationshipRef — skipped".

**Requirements**

1. **Schema** (migration 0004):
   * `connections.source_connection_id INTEGER NULL REFERENCES connections(id)
     ON DELETE CASCADE`, indexed.
   * `connections.target_connection_id INTEGER NULL REFERENCES connections(id)
     ON DELETE CASCADE`, indexed.
   * Replace `chk_connections_endpoints` with (portable `CASE` sums):

     ```sql
     CHECK (
       (CASE WHEN source_node_id IS NOT NULL THEN 1 ELSE 0 END
        + CASE WHEN source_connection_id IS NOT NULL THEN 1 ELSE 0 END) <= 1
       AND
       (CASE WHEN target_node_id IS NOT NULL THEN 1 ELSE 0 END
        + CASE WHEN target_connection_id IS NOT NULL THEN 1 ELSE 0 END) <= 1
       AND (
         type = 'Line' OR (
           relationship_ref_id IS NOT NULL
           AND (source_node_id IS NOT NULL OR source_connection_id IS NOT NULL)
           AND (target_node_id IS NOT NULL OR target_connection_id IS NOT NULL)
         )
       )
     )
     ```

   * ORM: add the columns and relationships `source_connection` /
     `target_connection`, plus back-references `attached_as_source` /
     `attached_as_target` with `passive_deletes=True`.
2. **API** (v2, additive; v1 SHOULD also expose the new read fields):
   * `ConnectionRead`, `ConnectionCreate` and `ConnectionUpdate` gain
     `sourceConnectionId` and `targetConnectionId` (nullable integers).
   * Create/update validation, mirroring BL-18 for relationships:
     * For each end, **at most one** of node/connection may be given;
       non-`Line` types need exactly one. Otherwise → `400` with a clear
       message.
     * Referenced nodes and connections MUST exist in the same view → `404`
       if not.
     * A connection MUST NOT reference itself, and MUST NOT create a cycle
       (following `*_connection_id` links back to itself) → `400`.
     * Updating an end with one kind clears the other kind on that end
       (e.g. `sourceConnectionId` clears `sourceNodeId`).
   * Deleting a connection deletes the connections attached to it
     (database cascade). The endpoint description MUST say so.
3. **Import** (`_insert_connections`): resolve in passes, like relationships
   in BL-18.
   * Pass 1 inserts connections whose ends are nodes (or `Line`s without
     ends). It builds `xmi_to_connection`.
   * Each further pass inserts connections whose remaining ends resolve
     against `xmi_to_connection`, until a pass makes no progress.
   * Leftovers are real dangling references or cycles. They are skipped with
     a warning, returned to the caller once BL-4 is done.
   * Connections MAY reference connections of the same view only; the XSD key
     scope is the view.
4. **Export** (`xmi_export.py`): write `source`/`target` from whichever
   column is set, using a connection XMI-id map next to the node map.
5. **Semantics (SHOULD, warning only):** for `type = Relationship`, the
   attached connection's relationship should have the referenced
   connection's relationship as source/target. Report a mismatch as an
   import warning, not an error.

**Acceptance**

* New fixture `tests/fixtures/Connection_To_Connection.xml`: an Association
  from an element to a Flow relationship, drawn in a view. The attaching
  connection is declared **before** the connection it references.
* Import keeps it, the full round trip (import → export → import) is
  identical, and the CRUD validation cases return 400 or 404 as specified.
* Cascade: deleting the referenced connection deletes the attached one.

**Client impact:** the browser can draw these in stored views; today they
are only drawn in generated diagrams, through helper dots. Its renderer would
attach the line to the midpoint of the referenced connection's route.

---

## API-10: View link index

**Current behaviour**

* Drill-down links are stored as `nodes.view_ref_id` and
  `connections.view_ref_id`; both columns are indexed.
* In the sample model, all 75 are `Label` nodes.
* "Which views link to view X" needs a reverse index, so the browser loads
  every view.

**Requirements**

1. **Per view:** `GET /api/v2/models/{mid}/views/{vid}/links`:

   ```json
   {
     "viewId": 13,
     "outgoing": [
       { "targetViewId": 17, "targetViewName": "Order detail", "viaNodeId": 4410, "viaConnectionId": null,
         "label": "Detail ↗", "elementRefId": null }
     ],
     "incoming": [
       { "sourceViewId": 2, "sourceViewName": "Overview", "viaNodeId": 812, "viaConnectionId": null,
         "label": "Ordering", "elementRefId": null }
     ]
   }
   ```

   * `label` is the node's or connection's label.
   * `elementRefId` is set when the linking node is an element node.
   * Order: outgoing by node/connection `sort_order`; incoming by the
     source view's `sort_order`.
   * Unpaged: links per view are few. Unknown view → 404.
2. **Model-wide:** `GET /api/v2/models/{mid}/view-links`, paged (§0.2),
   ordered by `fromViewId`, `toViewId`, `id`:

   ```json
   { "items": [ { "fromViewId": 2, "toViewId": 13, "viaNodeId": 812, "viaConnectionId": null, "label": "Ordering" } ],
     "total": 75, "limit": 100, "offset": 0 }
   ```

   This is the data for a "view map" (browser BR-8 follow-up).
3. **Queries:** a `UNION ALL` of nodes and connections with
   `view_ref_id IS NOT NULL`, joined to `views` for names. Use the existing
   indexes.
4. **Out of scope:** multiple `viewRef`s per node or connection. Only the
   first is stored, a documented simplification in
   `xmi_basic_db_description.md` §4. If it is ever needed: a link table
   `view_refs(owner_node_id | owner_connection_id, view_id, sort_order)`
   would replace the columns; these endpoints would keep their shape.

**Acceptance:** on the sample model, `view-links` returns `total: 75`. For
every view, `incoming` and `outgoing` equal the corresponding filters of
`view-links`.

**Client impact:** *Find views linking here* becomes one request.

---

## API-11: Views in folders

**Current behaviour**

* An organization item can reference an element (`ref_element_id`) or a
  relationship (`ref_relationship_id`), not a view.
* The import inserts organizations **before** views (`import_from_bytes`:
  the organizations block runs before "insert: views"). An `<item
  identifierRef="…">` pointing to a view is therefore unresolvable, and is
  dropped with "Organization identifierRef … not found — skipped".
* In the sample model, all 13 sub-folders of *Views* end up empty.
* Related defect: `ref_element_id`/`ref_relationship_id` use
  `ON DELETE SET NULL`. Deleting an element leaves a leaf row with no label
  and no reference, which looks like an unnamed folder.

**Requirements**

1. **Schema** (migration 0004):
   * Add `organizations.ref_view_id INTEGER NULL REFERENCES views(id) ON
     DELETE CASCADE`, indexed.
   * Add a CHECK that at most one reference is set:
     `(CASE WHEN ref_element_id IS NOT NULL THEN 1 ELSE 0 END + CASE WHEN
     ref_relationship_id IS NOT NULL THEN 1 ELSE 0 END + CASE WHEN ref_view_id
     IS NOT NULL THEN 1 ELSE 0 END) <= 1`.
   * Change `ref_element_id` and `ref_relationship_id` to `ON DELETE
     CASCADE`, so a leaf disappears with its target.
   * Before changing the foreign keys, the migration MUST delete existing
     orphan leaves: rows with no label, no reference and no children, left
     over from earlier `SET NULL` deletes.
2. **ORM and API:**
   * `Organization.ref_view` relationship.
   * `OrganizationRead`, `OrganizationCreate` and `OrganizationUpdate` gain
     `refViewId`. v2 MUST and v1 SHOULD expose it (additive).
   * Validation: the referenced view exists in the model, otherwise 404. At
     most one `ref*` is set, otherwise 400. Setting one `ref*` on update
     clears the others.
3. **Import:** move the organizations insertion **after views pass 1** (all
   views created, `xmi_to_view` built). `_collect_org_items` resolves
   `identifierRef` against elements, then relationships, then views. Only
   unresolved references are skipped.
4. **Export:** `_build_org_items` writes `<item identifierRef="view-xmi-id"/>`
   for view leaves, using the view XMI ids (add `("view", id)` to
   `xmi_id_map`).
5. **Existing data:** view folders were lost at import, and the migration
   can't recover them. Models MUST be **re-imported** to get them; release
   notes MUST say so.

**Acceptance**

* After re-importing the sample model, the 13 sub-folders of *Views* contain
  views.
* The round trip keeps view placement.
* Deleting a view removes its leaf; deleting an element removes its leaf
  (no unnamed folders remain).
* The CRUD validation cases work as specified.

**Client impact:** the browser can show views in their folders. It currently
lists views in a flat branch.

---

## API-12: Text position and alignment (optional)

**Current behaviour and constraint**

* Archi stores text position and alignment for nodes: `textPosition` (top,
  middle, bottom) and `textAlignment` (left, centre, right).
* The **Open Exchange Format has no such attributes.** The XSDs in `xsd/`
  contain none, so Archi's exchange export drops them. The API therefore
  can't learn them from an XMI import.
* The browser centres labels, and puts them at the top for containers and
  groups (its LV-2).

**Options**

* **A, recommended unless a client sets these values:** won't implement.
  Document the limitation in `xmi_basic_db_description.md` §4 as a
  deliberate simplification.
* **B, only if a tool will set them through the API:**
  1. Schema (migration 0004 or later): `nodes.text_position VARCHAR(10)
     NULL` (`top` | `middle` | `bottom`) and `nodes.text_alignment
     VARCHAR(10) NULL` (`left` | `center` | `right`). NULL means the
     renderer's default.
  2. API: `NodeRead`, `NodeCreate` and `NodeUpdate` gain `textPosition` and
     `textAlignment` (enums; invalid value → 422).
  3. Export: write them as foreign attributes in an extension namespace
     (e.g. `xmlns:axmi="urn:archixmi:ext:2026"`, `axmi:textPosition="top"`).
     The XSD allows foreign attributes (`xs:anyAttribute namespace="##other"
     processContents="strict"`), but strict processing requires a schema for
     the namespace. So `xsd/extensions/archixmi-ext.xsd` MUST be added and
     registered with the validator (this depends on BL-7).
  4. Import: read the attributes when present; ignore them when absent.
     Exports from Archi never contain them.

**Acceptance (option B):** set the values via the API → export → re-import
→ the values are kept. A file without the extension imports as before.

---

## Graph and query helpers (HLP-0 – HLP-10)

The browser loads **the whole model** (every element and relationship) at
start-up and does all graph work in JavaScript. That includes:

* neighbourhoods and the relationships to draw for a set of elements;
* impact analysis;
* the explorer's "+N" counts;
* folder contents and paths;
* the property index.

This works for 1,000 elements, but not for large models (BR-10). It also
duplicates model semantics in every client. The helpers below move this work
to the API, where the database can use its indexes.

The existing `GET …/elements/{id}/neighbours` (one hop, one element) is the
model for these helpers. All of them:

* live under **`/api/v2/models/{mid}/graph/…`**, or extend existing
  resources where noted;
* are read-only and need the `reader` role (API-8);
* return deterministic results, ordered by `id` unless stated otherwise;
* return element and relationship **summaries** by default. Pass
  `fields=full` for complete `ElementRead`/`RelationshipRead` objects with
  properties and documentation:
  * element summary: `{ id, xmiIdentifier, type, name }`
  * relationship summary: `{ id, xmiIdentifier, type, name,
    sourceElementId, sourceRelationshipId, targetElementId,
    targetRelationshipId, accessType, isDirected }`
* enforce a size cap. Default `MAX_GRAPH_ELEMENTS = 5000`, configurable.
  When a result would exceed it, it is cut at the cap and
  `"truncated": true` is set; this is not an error;
* use `POST` with a JSON body where the input can be a long id list. A
  `GET` variant with CSV query parameters MAY be offered for short inputs.

### Shared graph semantics

These rules are what the browser implements today. The helpers MUST
implement them identically, so results don't change when a client switches.

1. **Hop:** following one relationship from an element to the element(s)
   at its other end, in the allowed direction:
   * `out` follows source → target;
   * `in` follows target → source;
   * `both` follows either.
2. **Relationship endpoints (BR-6):** if the other end of a relationship is
   itself a relationship, the hop reaches that relationship's element ends,
   resolved recursively. A visited set prevents cycles.
3. **Junctions** (`AndJunction`, `OrJunction`) are passed through in the
   same hop. A chain *A → (And) → B* is one hop, and the junction is part of
   the result.
4. **Filters** (`elementTypes`, `layers`, `relationshipTypes`):
   * Filtered-out elements are neither returned nor traversed further.
   * Start elements ("seeds") are always included.
   * `layers` uses Appendix A.
5. **Relationships of a result set:** all relationships of the allowed types
   whose two ends are both in the set, plus the closure of relationships whose
   relationship-end is itself in that list. Chains of relationships on
   relationships are included the same way. This is
   `ModelStore.relationshipsForDiagram` in the browser.
6. **Large `IN` lists:** id lists are queried in chunks of at most 500 ids
   (SQLite's variable limit). Each BFS level SHOULD cost a constant number of
   queries, not one per element.
7. **Recursive SQL:** `WITH RECURSIVE` is supported by SQLite and MariaDB
   10.2+. It MAY be used, but batched breadth-first search in Python is
   acceptable and easier to keep identical to rules 2–3.

### HLP-0: Model revision (for caching)

* Add `models.revision INTEGER NOT NULL DEFAULT 0` (migration 0004).
* Every successful mutating request on a model's content increments it in
  the same transaction: create, update and delete of elements,
  relationships, properties, organizations, views, nodes and connections.
  A shared helper, e.g. `bump_revision(db, model_id)`, does this.
* Expose `revision` in `ModelRead` and in `GET …/stats` (API-5).
* Every helper below and API-5 return
  `ETag: "m{mid}-r{revision}-{hash of normalised parameters}"` and honour
  `If-None-Match` → `304`. Clients can cache heavy results until the model
  changes.

### HLP-1: Neighbourhood (multi-hop subgraph)

`POST /api/v2/models/{mid}/graph/neighbourhood`

```json
{
  "seeds": [459],
  "depth": 2,
  "direction": "both",
  "relationshipTypes": null,
  "elementTypes": null,
  "layers": null,
  "fields": "summary"
}
```

| Field | Rules |
| --- | --- |
| `seeds` | 1–1000 element ids of this model (unknown → 404 listing the missing ids) |
| `depth` | 0–5 (0 = only the seeds plus the relationships among them) |
| `direction` | `both` (default), `out`, `in` |
| `relationshipTypes` | `null` = all; otherwise the types followed **and** returned |
| `elementTypes`, `layers` | filter for reached elements (rule 4) |

Response:

```json
{
  "seeds": [459],
  "elements": [ { "id": 459, "xmiIdentifier": "id-2901…", "type": "ApplicationComponent", "name": "ERP Core", "distance": 0 },
                { "id": 884, "xmiIdentifier": "id-…", "type": "ApplicationComponent", "name": "Kafka", "distance": 1 } ],
  "relationships": [ { "id": 812, "type": "Flow", "sourceElementId": 459, "targetElementId": 884, "…": "…" } ],
  "truncated": false
}
```

* `distance` is the hop count from the nearest seed. Junctions reached
  within a hop get that hop's distance.
* Elements are ordered by `distance`, then `id`.

**Acceptance:** on the sample model, ERP Core gives 51 elements and 75
relationships at depth 1, and 109 elements and 158 relationships at depth 2.
These are the browser's current results. Depth 2 answers in under 150 ms on
SQLite.

**Replaces:** `ModelStore.neighbourhood` + `relationshipsForDiagram` for
neighbourhood diagrams, the basket's "+ neighbours" and explorer start-ups.

### HLP-2: Subgraph of a set of elements

`POST /api/v2/models/{mid}/graph/subgraph`

```json
{ "elementIds": [459, 884, 16], "relationshipTypes": null, "fields": "summary", "nesting": null }
```

* Returns `{ "elements": […], "relationships": […], "truncated": false }`.
  The relationships follow rule 5.
* Up to `MAX_GRAPH_ELEMENTS` ids.
* **Folder or type subgraph:** instead of `elementIds`, the body MAY contain
  exactly one of `"folderId": 506` (recursive, HLP-7), `"elementType":
  "BusinessActor"` or `"viewId": 4` (the view's elements, HLP-7). The
  server then resolves the set.
* **Nesting (optional):** `"nesting": { "types": ["Composition",
  "Aggregation"] }`. Add `"Assignment"` to nest it too. The response then
  also contains:

  ```json
  "nesting": { "parentOf": { "884": 459 }, "nestedRelationshipIds": [812], "hiddenRelationshipIds": [] }
  ```

  The rules are those of the browser's `computeNesting` (LV-5):
  * The source of a nesting relationship is the parent; at most one parent
    per element.
  * Preference follows the order of `types`, then relationship id.
  * No cycles. Junctions are never nested, and relationships that other
    relationships attach to stay lines.
  * `hiddenRelationshipIds` are other relationships between an element and
    one of its ancestors.

**Replaces:** basket, folder and type diagrams, explorer steps (the new
relationships when elements are added), and the nesting computation.

### HLP-3: Impact and dependency analysis

`POST /api/v2/models/{mid}/graph/impact`

```json
{
  "start": [459],
  "direction": "impact",
  "relationshipTypes": ["Serving", "Realization", "Assignment", "Composition", "Aggregation", "Access", "Flow", "Triggering"],
  "maxDepth": 5,
  "propagation": null,
  "elementTypes": null,
  "layers": null
}
```

* `direction`: `impact` (what is affected by a change of the start elements)
  or `dependencies` (what they depend on).
* `start`: one or more elements. Several start elements answer "the impact
  of this basket or folder" (BR-12 follow-up).
* **Default propagation** of a change, overridable per type with
  `propagation`, e.g. `{"Access": "both"}`:

  | Type | Propagates | Meaning |
  | --- | --- | --- |
  | Serving, Realization, Assignment, Flow, Triggering, Influence | `out` | the target depends on the source |
  | Composition, Aggregation | `in` | the whole (source) depends on its parts (target) |
  | Access | `in` | the behaviour (source) depends on the data (target) |
  | Specialization | `in` | the specialised concept depends on its generalisation |
  | Association | `both` | undirected |

  For `impact`, `out` types are followed source → target and `in` types
  target → source; `dependencies` reverses both. Junctions are passed
  through at the same level; relationship endpoints follow rule 2.
* `maxDepth`: 1–10. Default types as in the example (the browser's
  `DEFAULT_TYPES`).

Response:

```json
{
  "start": [459],
  "results": [ { "elementId": 884, "level": 1, "viaRelationshipId": 812, "fromElementId": 459 } ],
  "maxLevel": 3,
  "truncated": false,
  "relationshipIds": [812, 830]
}
```

* `results` is ordered by `level`, then `elementId`. Each element appears
  once, at its first (lowest) level.
* `via`/`from` give the breadth-first tree: walking `from` back to a start
  element gives the path.
* `truncated` is true when elements exist beyond `maxDepth`. Compute it by
  searching one level deeper, as the browser does.
* `relationshipIds` are the relationships traversed (`via`), plus the
  relationships they attach to (BR-6). These are exactly the lines an
  impact diagram draws.
* With `Accept: text/csv`, return the browser's CSV columns:
  `level,name,type,layer,via relationship,from,xmi identifier`
  (RFC 4180).

**Acceptance:** the results equal the browser's `analyse()` for every
element of the sample model at depth 5 with default types. This is a parity
test with fixtures generated from the browser.

### HLP-4: Paths between two elements

`GET /api/v2/models/{mid}/graph/paths?from=459&to=16&maxLength=6&k=3&direction=any&relationshipTypes=…`

* Returns up to `k` (1–10, default 3) shortest **simple** paths, each with
  at most `maxLength` (1–10) relationships.
* `direction=any` ignores arrow direction. `directed` follows source →
  target only.
* Junctions count as path nodes. Relationship endpoints follow rule 2.

```json
{
  "from": 459, "to": 16,
  "paths": [
    { "length": 2, "steps": [ { "elementId": 459 }, { "relationshipId": 812 }, { "elementId": 884 },
                              { "relationshipId": 901 }, { "elementId": 16 } ] }
  ],
  "truncated": false
}
```

* Implementation: bidirectional breadth-first search for the shortest
  length, then enumerate paths of that length (and longer up to
  `maxLength` if `k` isn't reached), within the element cap.
* No path → `"paths": []` (200).

**Use:** "how are these two connected", path highlighting (browser CM-9,
BR-12 follow-up).

### HLP-5: Expansion counts (explorer "+N")

`POST /api/v2/models/{mid}/graph/expansion-counts`

```json
{ "elementIds": [459, 884], "visibleIds": [459, 884, 16], "direction": "both",
  "relationshipTypes": null, "elementTypes": null, "layers": null, "byType": true }
```

For each element in `elementIds`, this counts the related elements (one hop
by rules 1–4) that are **not** in `visibleIds`:

```json
{
  "counts": {
    "459": { "total": 50, "out": 42, "in": 10,
             "byType": [ { "type": "Assignment", "direction": "out", "count": 23 },
                         { "type": "Access", "direction": "out", "count": 7 } ] },
    "884": { "total": 6, "out": 2, "in": 4, "byType": [] }
  }
}
```

* `out` and `in` can add up to more than `total`: an element related both
  ways is counted once in `total`.
* `byType` is sorted by count descending, then type. It is omitted when
  `"byType": false`.
* Implementation: two grouped queries (outgoing and incoming) over
  `relationships` with `element_id IN (…)`. Junction pass-through and
  relationship ends then resolve in Python over the small candidate set.

**Replaces:** the explorer's `hiddenNeighbours` / `hiddenByType`. These run
for every drawn element on every step.

### HLP-6: Degree on element lists

An `include=degree` parameter on `GET …/elements`, `GET …/elements/{id}`,
search (API-6) and the helper responses (`fields=summary|full`) adds:

```json
"degree": { "outgoing": 42, "incoming": 10 }
```

* Counts are over all relationship types; relationships ending on a
  relationship count for the element at the other end.
* Implementation: one grouped count query per page, joined in Python.

**Replaces:** the tree's "n↗ m↙" hints and the decision whether an element
can be expanded, without loading every relationship.

### HLP-7: Folder and view helpers

* **Recursive contents.** `GET
  /api/v2/models/{mid}/organizations/{fid}/contents?recursive=true&kinds=elements,relationships,views`
  returns `{ elements: Paged, relationships: Paged, views: Paged }` (summaries,
  ordered by name). Views require API-11.
* **Counts in the tree.** `GET …/organizations?counts=true` adds
  `"counts": { "elements": 23, "relationships": 4, "views": 2, "folders": 3 }`
  to every folder node. The counts are recursive.
* **Folder path of an item.** `GET …/elements/{id}/folder`,
  `…/relationships/{id}/folder`, `…/views/{id}/folder` return the folder
  chain from the root:
  `[{ "id": 12, "label": "Application" }, { "id": 506, "label": "Sales domain" }]`.
  An item filed nowhere returns `[]`.
* **Elements of a view.** `GET …/views/{id}/elements` returns the distinct
  elements shown in the view (element nodes, plus Label `conceptRef`s, as
  summaries). It MAY add their positions `{x, y, w, h}` with
  `?positions=true`; the first occurrence wins.

**Replaces:** the browser's folder index (`loadFolders`, `folderElementIds`,
`folderPathOf`, recursive counts). Also "add view's elements to the
diagram", which today downloads the view.

### HLP-8: Batch fetch by ids

* `ids` filter (CSV, up to 1000 ids) on `GET …/elements`,
  `GET …/relationships` and `GET …/views`, e.g.
  `GET …/elements?ids=459,884,16&fields=full`.
* Unknown ids are ignored. The response is the normal paged envelope.

**Use:** lazy loading. Load only the elements a diagram or a tree branch
needs.

### HLP-9: Property index and property filters

* **Index.** `GET
  /api/v2/models/{mid}/properties/index?owner=element&maxValues=50`:

  ```json
  [ { "definitionId": 3, "name": "Owner", "dataType": "string", "count": 412, "distinctValues": 18,
      "values": [ { "value": "Finance", "count": 120 }, { "value": "HR", "count": 77 } ],
      "langs": ["cs", "en"] } ]
  ```

  * `owner`: `element` (default), `relationship`, `view` or `model`.
  * `values` lists the most frequent values first, at most `maxValues`
    (0–1000; 0 omits values).
  * This feeds the filter, label and colour panels (browser BR-7).
* **Filters on lists.** `property` and `propertyValue` (as in API-6), plus
  `propertyOp` = `eq` (default), `contains`, `gt`, `lt`, `exists` on `GET
  …/elements` and `GET …/relationships`.
  * `gt`/`lt` compare numerically when the definition's `dataType` is
    `number` or `currency`, and as ISO strings for `date`/`time`.
  * A non-numeric value of a `number` property doesn't match (no error).

### HLP-10: Model quality report (optional)

`GET /api/v2/models/{mid}/analysis/quality` returns lists (summaries, paged
per list, `limit` default 100) of:

* elements in **no view**;
* elements with **no relationships**;
* elements and relationships **not filed** in any folder;
* **duplicate names** within a type (case-insensitive, trimmed);
* views with **no nodes**;
* drill-down links to **missing** views;
* relationships whose **type is not allowed** between their element types
  (only if a relationship-rules table is added; MAY be left out).

**Use:** a "model health" page in the browser. MAY be postponed (P3).

### Considered, not proposed

* **Derived relationships** (ArchiMate 3.2 §B derivation rules): valuable,
  but the rules are complex and potential derivations need care. Revisit
  after HLP-1 and HLP-4 exist; it would be `POST …/graph/derive`.
* **Server-side layout** (ELK on the server): the browser already lays out
  diagrams quickly with ELK in a Web Worker. Moving layout server-side adds a
  JVM or Node dependency for little gain.
* **Model comparison** (`…/compare/{otherModelId}` by `xmiIdentifier`):
  useful for re-import checks, but independent of the browser's needs.
  Candidate for a later version.

---

## Database migration 0004

One Alembic migration, `alembic/versions/0004_v2.py` (`down_revision =
"0003"`), MUST implement and reverse:

| Table | Change | Item |
| --- | --- | --- |
| `connections` | add `source_connection_id`, `target_connection_id` (FK `connections.id` CASCADE, indexed); replace `chk_connections_endpoints` | API-9 |
| `organizations` | add `ref_view_id` (FK `views.id` CASCADE, indexed); add at-most-one-reference CHECK; change `ref_element_id`/`ref_relationship_id` FKs to CASCADE after deleting orphan leaves | API-11 |
| `nodes` | *(option B only)* add `text_position`, `text_alignment` | API-12 |
| `models` | add `revision INTEGER NOT NULL DEFAULT 0` | HLP-0 |
| indexes | SHOULD add `relationships(model_id, type)` and `properties(property_definition_id, element_id)` if query plans for HLP-5 and HLP-9 show table scans on MariaDB | HLP-5, HLP-9 |

Lessons from BL-5 and BL-18 that MUST be applied:

* Create CHECK constraints with explicit `batch_op.create_check_constraint`
  (not `table_args`), so they exist on MariaDB too.
* Drop foreign keys before the indexes and columns they depend on.
* Drop indexes explicitly before dropping columns in SQLite batch mode.
* Verify `upgrade → downgrade → upgrade` on SQLite **and** MariaDB.
* Regenerate or update `docs/create_sqlite.sql` and `docs/create_mariadb.sql`
  (BL-8), and `docs/xmi_basic_db_description.md`.

---

## Implementation order

1. **Without schema changes (v2 routes, quick wins):**
   * API-1 (paging dependency), API-3 (CORS), API-7 (host/launcher)
   * API-2 (envelope + `content`), API-4, API-10, API-5
   * API-6 (search)
   * API-8 (roles)
   * `/health` and OAS updates
2. **Graph and query helpers:**
   * Shared graph module `app/services/graph.py`, with rules 1–7 and unit
     tests against browser-generated fixtures.
   * Then HLP-1, HLP-2, HLP-5 and HLP-7 (what the browser needs most), then
     HLP-3, HLP-6, HLP-8 and HLP-9, then HLP-4.
   * HLP-10 is optional.
3. **Migration 0004:** API-9 and API-11 (plus API-12 if option B is chosen),
   HLP-0 `revision` and the `ETag` support, with the import/export changes and
   fixtures.
4. **Release 2.0.0:**
   * v1 marked deprecated (headers, OAS).
   * README section "Upgrading to v2", including the re-import note for
     API-11.
   * Changelog listing the breaking v2 differences (API-2, API-6).

---

## Appendix A: element type → layer

Used by `stats.elements.byLayer` (API-5) and the `layers` search filter
(API-6). Keys are case-sensitive.

| Layer key | Element types |
| --- | --- |
| `Strategy` | Resource, Capability, CourseOfAction, ValueStream |
| `Business` | BusinessActor, BusinessRole, BusinessCollaboration, BusinessInterface, BusinessProcess, BusinessFunction, BusinessInteraction, BusinessEvent, BusinessService, BusinessObject, Contract, Representation, Product |
| `Application` | ApplicationComponent, ApplicationCollaboration, ApplicationInterface, ApplicationFunction, ApplicationInteraction, ApplicationProcess, ApplicationEvent, ApplicationService, DataObject |
| `Technology` | Node, Device, SystemSoftware, TechnologyCollaboration, TechnologyInterface, Path, CommunicationNetwork, TechnologyFunction, TechnologyProcess, TechnologyInteraction, TechnologyEvent, TechnologyService, Artifact |
| `Physical` | Equipment, Facility, DistributionNetwork, Material |
| `Motivation` | Stakeholder, Driver, Assessment, Goal, Outcome, Principle, Requirement, Constraint, Meaning, Value |
| `ImplementationMigration` | WorkPackage, Deliverable, ImplementationEvent, Plateau, Gap |
| `Other` | Grouping, Location, AndJunction, OrJunction |

The mapping covers every value of `ElementType` (`app/schemas/enums.py`). A
unit test MUST assert that every enum value maps to exactly one layer. It
matches the layer grouping of the ArchiMate Browser (`js/archimate.js`).

## Appendix B: browser changes after v2

Once v2 is deployed, the ArchiMate Browser can switch its API base to
`/api/v2` and simplify:

| Item | Browser change |
| --- | --- |
| API-1 | `api.getAll()` pages with `limit=1000`. |
| API-2 | `ModelStore.viewContent()` uses `GET …/views/{id}/content`; the bare-array paging loop goes. |
| API-3 | `server/serve.py` becomes optional (static hosting is possible). |
| API-4 | *Find views showing this element* uses `…/elements/{id}/views`; no more loading all views. |
| API-5 | Model status line from `…/stats`; enables lazy loading (BR-10). |
| API-6 | Server-side search with paging, view results and property search; the client-side `@name=value` search can go. |
| API-7 | The proxy can target `localhost` again (with the dual-stack launcher). |
| API-8 | Runs with a reader key; hides import/delete unless `auth/me` grants them. |
| API-9 | Stored views draw connections attached to connections. |
| API-10 | *Links to views* / *Find views linking here* from `…/views/{id}/links`; view map from `…/view-links`. |
| API-11 | Views shown in their folders. |
| API-12 | Label position/alignment honoured if option B is implemented. |
| HLP-0 | Caches heavy results per model revision (`ETag`). |
| HLP-1, HLP-2 | Neighbourhood, basket, folder, type and explorer diagrams come from the API; no full model load needed for them. |
| HLP-3 | Impact analysis and its CSV from the API, including several start elements. |
| HLP-4 | New "path between two elements" diagram and path highlighting. |
| HLP-5 | Explorer "+N" badges and the per-type menu from one request per step. |
| HLP-6, HLP-8 | Lazy tree: degrees and items loaded per branch (BR-10). |
| HLP-7 | Folder tree with server counts and paths; "add a view's elements" without downloading the view. |
| HLP-9 | Property filter, label and colour panels from the index; server-side property filters. |
| HLP-10 | Optional "model health" page. |

## Appendix C: related API backlog items

These items in `ArchiMateAPI/IMPROVEMENTS.md` are closely related. They are
not part of this specification, but are worth scheduling with it:

* **BL-4:** return import warnings in the response. API-9 and API-11 add new
  skip cases.
* **BL-6:** real database health check (§0.4).
* **BL-7:** extension XSD registry (needed by API-12 option B).
* **BL-8:** SQL DDL drift (migration 0004 touches the reference scripts).
* **BL-11:** auth hardening beyond API-8 (rate limiting).
* **BL-14:** full-text indexes (performance follow-up to API-6).
* **BL-16:** API versioning strategy, which this document defines for v2
  (§0.1).
