# ArchiMate API v2: report helpers (HLP-11 – HLP-12)

> **Status:** HLP-11 and HLP-12 are implemented in release 3.6.0 (`POST …/graph/matrix`, `POST …/graph/hierarchy`); see [`PLAN.md`](PLAN.md) and [`CHANGELOG.md`](CHANGELOG.md). The text below is the specification as it was written on 2026-10-11 and is not updated.

This is a supplement to **[API_IMPROVEMENTS.md](API_IMPROVEMENTS.md)**. It
adds two read-only helpers for the common EA reports of browser item
**ALT-4** (see [IMPROVEMENTS.md](IMPROVEMENTS.md)):

* **HLP-11: relationship matrix.** Rows × columns of elements, with the
  relationships (direct, or along a path pattern) that connect them.
  Example: application components × business processes, via
  *Realization → Serving*.
* **HLP-12: hierarchy.** The tree of elements below chosen roots, along
  nesting relationships, with property values. This is the data of a
  landscape map, e.g. a capability map with nested elements coloured by a
  property.

Everything in API_IMPROVEMENTS.md applies unless stated otherwise:

* §0 conventions: v2 under `/api/v2`, errors, OpenAPI and tests;
* the helper rules: `…/graph/…` routes, `reader` role (API-8),
  deterministic order, summaries by default, `MAX_GRAPH_ELEMENTS` with
  `"truncated": true`, `POST` with a JSON body;
* the **shared graph semantics** (rules 1–7);
* `ETag` / `If-None-Match` per model revision (HLP-0).

## Contents

1. [Overview](#overview)
2. [Why in the API](#why-in-the-api)
3. [Shared input: element sets](#shared-input-element-sets)
4. [HLP-11: Relationship matrix](#hlp-11-relationship-matrix)
5. [HLP-12: Hierarchy for landscape maps](#hlp-12-hierarchy-for-landscape-maps)
6. [Implementation notes](#implementation-notes)
7. [Browser changes](#browser-changes)

---

## Overview

| ID | Title | Kind | Breaking | Pri | Size |
| --- | --- | --- | --- | --- | --- |
| HLP-11 | Relationship matrix (direct or via a path pattern), JSON and CSV | new endpoint | no | P3 | M |
| HLP-12 | Hierarchy below root elements, with property values | new endpoint | no | P3 | M |

* No database migration. Both use the existing tables (`elements`,
  `relationships`, `properties`, `organizations`, `nodes`).
* Both depend on the shared graph module (`app/services/graph.py`) of
  HLP-1 – HLP-5. HLP-12 reuses the nesting rules of HLP-2.
* Order: after HLP-2, HLP-4, HLP-7 and HLP-9 (see *Implementation order* in
  API_IMPROVEMENTS.md).

## Why in the API

* **Other consumers.** A matrix is often the report itself: it goes to
  Excel, Power BI or a wiki. With `Accept: text/csv` any client gets it
  without reimplementing graph rules.
* **Large models.** The browser can compute both reports today only because
  it loads the whole model (BR-10). The API can answer from indexes.
* **Indirect links.** Typical questions are two or three steps long
  (component *realizes* service, service *serves* process). A direct-only
  matrix of such sets is nearly empty. Path patterns are joins the database
  answers well, and spelling the pattern out avoids the open-ended ArchiMate
  derivation rules (see *Considered, not proposed* in API_IMPROVEMENTS.md).
* **One definition.** Junction pass-through, relationship endpoints (BR-6)
  and nesting stay identical in every client.

---

## Shared input: element sets

Both helpers select elements with an **element set** object. Exactly one
selector is required; filters narrow it.

```json
{ "elementType": "ApplicationComponent" }
{ "layer": "Business" }
{ "elementIds": [459, 884, 16] }
{ "folderId": 506 }
{ "viewId": 4 }
{ "elementTypes": ["BusinessProcess", "BusinessFunction"], "folderId": 12 }
```

| Field | Rules |
| --- | --- |
| `elementIds` | 1–`MAX_GRAPH_ELEMENTS` ids of this model; unknown ids → `404` listing them |
| `elementType` | one `ElementType` value |
| `elementTypes` | several types (union); combinable with `folderId`, `viewId` or `layer` as a filter |
| `layer` | a layer key of Appendix A of API_IMPROVEMENTS.md |
| `folderId` | elements filed in the folder, **recursively** (HLP-7) |
| `viewId` | the distinct elements shown in the view (HLP-7 `…/views/{id}/elements`) |
| `property`, `propertyValue`, `propertyOp` | optional property filter, as in HLP-9 |

* Selectors: `elementIds`, `elementType`, `layer`, `folderId`, `viewId`.
  `elementTypes` and the property filter only narrow a selector; on their
  own, `elementTypes` acts as the selector.
* Junctions are never members of a set (they are pass-through, rule 3).
* An empty result is not an error.
* `422` when no selector or two selectors are given.

---

## HLP-11: Relationship matrix

`POST /api/v2/models/{mid}/graph/matrix`

### Request

```json
{
  "rows":    { "elementType": "ApplicationComponent" },
  "columns": { "elementTypes": ["BusinessProcess", "BusinessFunction"] },
  "via": {
    "path": [
      { "types": ["Realization"], "direction": "out" },
      { "types": ["Serving"],     "direction": "out" }
    ]
  },
  "includeEmpty": false,
  "details": true,
  "sort": "name"
}
```

| Field | Rules |
| --- | --- |
| `rows`, `columns` | element sets (see above). The same element may be in both. |
| `via` | how a row element connects to a column element. One of the two forms below. Default: `{ "types": null, "direction": "any" }` (direct, all types, either direction). |
| `includeEmpty` | `false` (default): rows and columns without any cell are left out. `true`: all members are returned. |
| `details` | `true` (default): each cell lists its relationships and intermediate elements. `false`: counts only (smaller, faster). |
| `sort` | `name` (default, case-insensitive, then id), `id`, or `count` (most connected first). |

**Form 1: direct relationships**

```json
"via": { "types": ["Serving", "Realization"], "direction": "out" }
```

* `types`: relationship types, or `null` for all.
* `direction`:
  * `out`: row element is the source, column element the target;
  * `in`: the reverse;
  * `any`: either.
* Rules 2 (relationship endpoints) and 3 (junction pass-through) apply: a
  Serving from a component to an *And* junction and on to two processes
  gives two cells.

**Form 2: path pattern**

```json
"via": { "path": [ { "types": ["Realization"], "direction": "out" },
                   { "types": ["Serving"],     "direction": "out" } ],
         "intermediateTypes": [["ApplicationService"]] }
```

* `path`: 1–3 steps. Each step has `types` (or `null`) and `direction`
  (`out`, `in` or `any`), relative to walking from the row towards the
  column.
* `intermediateTypes` (optional): per intermediate position (length =
  steps − 1), the element types allowed there, or `null` for any.
* A step is one hop by rules 1–3: junctions are passed within the step and
  do not count as intermediates.
* Paths are **simple**: an element appears at most once in a path.
* A one-step `path` is equivalent to form 1.

### Response

```json
{
  "rows":    [ { "id": 459, "xmiIdentifier": "id-2901…", "type": "ApplicationComponent", "name": "ERP Core" } ],
  "columns": [ { "id": 16,  "xmiIdentifier": "id-…",     "type": "BusinessProcess",      "name": "Invoice payment" } ],
  "cells": [
    {
      "row": 459, "column": 16, "count": 2,
      "paths": [
        { "relationshipIds": [812, 901], "intermediateIds": [503] },
        { "relationshipIds": [813, 902], "intermediateIds": [504] }
      ]
    }
  ],
  "via": { "path": [ { "types": ["Realization"], "direction": "out" }, { "types": ["Serving"], "direction": "out" } ] },
  "totals": { "rows": 112, "columns": 64, "cells": 87, "paths": 131 },
  "truncated": false
}
```

* `cells` is **sparse**: only connected pairs are listed, ordered by row
  then column position.
* `count` is the number of distinct paths (for form 1: distinct
  relationships, a relationship through a junction counting once per
  reached column).
* `paths` is present when `details` is true. For form 1 each path has one
  relationship and no intermediates. At most 20 paths per cell are listed;
  `count` is always exact.
* `totals.rows` / `totals.columns` count the members **returned**, after
  `includeEmpty`.
* `truncated`: the sets were cut at `MAX_GRAPH_ELEMENTS`, or the number of
  enumerated paths reached `MAX_MATRIX_PATHS` (default 100,000,
  configurable).
* `422` for more than 3 steps, an `intermediateTypes` length that doesn't
  match, or unknown types.

### CSV

With `Accept: text/csv` the same request returns the grid (RFC 4180,
UTF-8 with BOM, so Excel opens it correctly):

```csv
"","Invoice payment","Payroll","…"
"ERP Core","2","","…"
"Kafka","","1","…"
```

* First row: column element names; first column: row element names. Cells
  hold `count`, empty for none.
* `csvLabels=name` (default) or `name+type` (`"ERP Core (ApplicationComponent)"`)
  or `xmi` (XMI identifiers, stable across re-imports).
* `csvLayout=grid` (default) or `list`, one row per cell:
  `row,row type,column,column type,count,relationship types,intermediates`.
  The list form suits pivot tables and large sparse matrices.

### Errors and limits

* Sets larger than `MAX_GRAPH_ELEMENTS` are cut (`truncated`), not
  rejected.
* Rows × columns with `includeEmpty: true` above 250,000 cells → `422` for
  `grid` CSV only (the JSON stays sparse); use `csvLayout=list`.

### Acceptance

* **Parity:** for the sample model, the cells equal those computed by the
  browser (ALT-4 client-side, fixtures generated from it) for:
  * ApplicationComponent × BusinessProcess, direct Serving, `out`;
  * ApplicationComponent × BusinessProcess, path Realization `out` →
    Serving `out`;
  * the same with `intermediateTypes` `[["ApplicationService"]]`.
* A junction between a component and two processes gives two cells.
* A relationship whose target is a relationship reaches that
  relationship's element ends (rule 2).
* Paths never repeat an element.
* CSV grid and list contain the same counts as the JSON.
* A 3-step path over the sample model answers in under 500 ms on SQLite.

---

## HLP-12: Hierarchy for landscape maps

`POST /api/v2/models/{mid}/graph/hierarchy`

### Request

```json
{
  "roots": { "elementType": "Capability" },
  "nesting": [
    { "type": "Composition", "direction": "out" },
    { "type": "Aggregation", "direction": "out" },
    { "type": "Realization", "direction": "in" }
  ],
  "childTypes": null,
  "maxDepth": 4,
  "topLevelOnly": true,
  "properties": ["lifecycle", "owner"],
  "lang": "en",
  "counts": true
}
```

| Field | Rules |
| --- | --- |
| `roots` | an element set (see above) |
| `nesting` | ordered list of `{ type, direction }`. `out`: the source is the parent (Composition, Aggregation, Assignment). `in`: the target is the parent, e.g. capabilities with the applications that *realize* them. Default: Composition `out`, Aggregation `out`. |
| `childTypes` | element types allowed below the roots, or `null` for any |
| `maxDepth` | 1–10 levels below the roots (default 3) |
| `topLevelOnly` | `true` (default): roots that are themselves children of another root are shown only under that parent, so a capability map shows top-level capabilities with their sub-capabilities nested. `false`: every root is a top-level entry (it may then also appear nested). |
| `properties` | property names whose values are returned per element (multi-language: preferred `lang`, then no language, then the first value, as the browser does) |
| `counts` | `true`: each node gets `descendants` (total below it) |

### Nesting rules

The rules of HLP-2's nesting (browser LV-5), applied downwards from the
roots:

* **One parent per element.** If an element could be placed under several
  parents, the preferred one wins: first by the order of `nesting`, then by
  the lowest relationship id. The other links are reported in
  `otherParents`, so a client can mark the element as shared.
* **No cycles:** an element already on the path from its root is not
  placed again.
* Junctions are passed through (rule 3) and never become nodes.
* Relationship endpoints that are relationships follow rule 2.
* An element reached from two roots is placed under the first root (in
  the response order of the roots) and listed in the other's
  `otherParents`.

### Response

```json
{
  "roots": [
    {
      "id": 101, "xmiIdentifier": "id-…", "type": "Capability", "name": "Finance",
      "properties": { "lifecycle": "current", "owner": "CFO" },
      "descendants": 7,
      "children": [
        {
          "id": 102, "type": "Capability", "name": "Accounts payable", "xmiIdentifier": "id-…",
          "properties": { "lifecycle": "current" },
          "via": { "relationshipId": 930, "type": "Composition" },
          "descendants": 2,
          "children": [
            { "id": 459, "type": "ApplicationComponent", "name": "ERP Core", "xmiIdentifier": "id-…",
              "properties": { "lifecycle": "to-be-deprecated" },
              "via": { "relationshipId": 931, "type": "Realization" },
              "descendants": 0, "children": [] }
          ]
        }
      ]
    }
  ],
  "otherParents": [ { "id": 459, "parentId": 140, "relationshipId": 977, "type": "Realization" } ],
  "propertyValues": { "lifecycle": ["current", "planned", "to-be-deprecated"] },
  "truncated": false
}
```

* Children are ordered by name (case-insensitive), then id.
* `properties` lists only the requested names that the element has.
* `propertyValues`: the distinct values of each requested property in the
  result, sorted. A client can build one legend for the whole map.
* `truncated`: `MAX_GRAPH_ELEMENTS` nodes reached, or `maxDepth` cut off
  existing children. In the latter case, nodes at the last level carry
  `"more": true`.

### Acceptance

* **Parity:** with Composition/Aggregation `out`, the parent of every
  element equals the browser's `computeNesting` result for the same
  elements (fixtures).
* A cycle (A composes B composes A) terminates and places each element
  once.
* With `topLevelOnly: true` a sub-capability appears only under its parent.
* `Realization in` puts realizing applications under the capability.
* `otherParents` lists every additional parent link.
* Requested properties honour `lang`.

---

## Implementation notes

* **Module:** `app/services/graph.py` (shared with HLP-1 – HLP-5):
  * `resolve_set(db, mid, spec) -> list[int]`: the element-set selector,
    reusing HLP-7 (folders, views) and HLP-9 (property filter).
  * `matrix(...)`: per step, one batched query over `relationships` for the
    current frontier (`IN` chunks of 500, rule 6), then junction and
    relationship-end resolution in Python. Keep partial paths per row
    element; prune frontier elements that fail `intermediateTypes`.
    Breadth-first from the smaller of the two sets; reverse the pattern
    when starting from the columns.
  * `hierarchy(...)`: breadth-first from the roots, one query per level.
* **Routers:** `app/routers/graph.py` (v2), response models in
  `app/schemas/graph.py` (`MatrixRequest`, `MatrixResponse`,
  `HierarchyRequest`, `HierarchyResponse`, `ElementSetSpec`).
* **CSV:** a small writer next to HLP-3's CSV, content negotiation on
  `Accept`.
* **Indexes:** `relationships(model_id, type)` from migration 0004 helps
  both (already listed there as SHOULD).
* **Config:** `MAX_MATRIX_PATHS` (default 100,000), next to
  `MAX_GRAPH_ELEMENTS`.
* **Tests:** unit tests of both algorithms on small hand-made graphs
  (junctions, relationship ends, cycles, shared parents), parity tests on
  the sample model against browser fixtures, CSV round trip.

## Browser changes

Once available (switching from the client-side ALT-4 implementation):

| Item | Browser change |
| --- | --- |
| HLP-11 | A *Matrix* report: pick row and column sets (type, layer, folder, view, basket, selection), a relationship type or a path pattern; the grid with counts, click a cell to see or diagram its paths; download CSV from the API. |
| HLP-12 | A *Landscape map*: roots (e.g. all capabilities), nesting relationships and a colour property; drawn as nested boxes coloured by the property (with legend), shared elements marked; links to a generated diagram of a branch. |
