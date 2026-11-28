# ArchiMate XMI — Database Import Design

This document describes the relational database structure designed to hold ArchiMate 3 models
imported from the XMI exchange format described in `xmi-basic-description.md`.

---

## 1. Primary Key Strategy

XMI `identifier` strings (e.g. `"ba1"`, `"relation-1"`) are unique only **within a single file**.
Two separately authored models will routinely share the same identifier strings, so they cannot
serve as global primary keys.

| Column | Role |
| --- | --- |
| `id` INT AUTO_INCREMENT | Database PK — used for all joins |
| `xmi_identifier` VARCHAR | Original XMI string — stored for traceability and re-export |
| UNIQUE `(model_id, xmi_identifier)` | Enforces within-model uniqueness, mirroring the XSD `xs:ID` scope |

---

## 2. Tables

### 2.1 `models`

Root record for each imported XMI file.

| Column | Type | Notes |
| --- | --- | --- |
| `id` | INT PK | Auto-increment surrogate key |
| `xmi_identifier` | VARCHAR(255) | `identifier` attribute on `<model>`. Not unique (since migration 0007): a model copied by copying its file keeps it, and both copies may be imported; the `id` tells them apart. Indexed |
| `version` | VARCHAR(50) | `version` attribute on `<model>`; nullable |
| `name` | VARCHAR(500) | Content of the first `<name>` element |
| `documentation` | TEXT | Content of `<documentation>`; nullable |
| `revision` | INT | Not from the XMI file. Starts at 0 and grows by one with every change to the model or its content made through the API; clients use it to cache what they derived from the model |
| `etag_salt` | VARCHAR(16) | Not from the XMI file. Random, set when the model row is inserted; part of the hash in every `ETag`, so that a model created under the id of a deleted one (SQLite reuses the highest id) never has that model's `ETag`s. NULL only if a row was inserted outside the API |

---

### 2.2 `elements`

Flat list of all ArchiMate elements in a model. The `type` column holds any value from
`ElementTypeEnum`, `CompositeTypeEnum`, or `RelationshipConnectorEnum` (see Appendix A of
`xmi-basic-description.md`), e.g. `BusinessActor`, `ApplicationComponent`, `AndJunction`.

| Column | Type | Notes |
| --- | --- | --- |
| `id` | INT PK | Auto-increment surrogate key |
| `model_id` | INT FK → models | Owning model |
| `xmi_identifier` | VARCHAR(255) | `identifier` attribute on `<element>` |
| `type` | VARCHAR(100) | `xsi:type` value |
| `name` | VARCHAR(500) | Content of the first `<name>` element; **nullable** — see note below |
| `documentation` | TEXT | Nullable |

Unique constraint: `(model_id, xmi_identifier)`.

> **Why `name` is nullable:** most concrete element types require `<name>` (they extend the XSD's `RealElementType`), but `Grouping`, `Location`, `AndJunction`, and `OrJunction` extend `ElementType`/`CompositeType`/`RelationshipConnectorType` directly, where `<name>` stays optional (see `xmi-basic-description.md` §2). Making the column nullable avoids losing information when importing a file that legitimately omits the name on one of those four types.

---

### 2.3 `relationships`

Flat list of all ArchiMate relationships. The XSD declares a relationship's
`source`/`target` as plain `xs:IDREF`, unconstrained to a concept kind — so
each endpoint may be either an element (including junction elements,
`AndJunction`/`OrJunction`, which live in the `elements` table) **or another
relationship** (see `xmi-basic-description.md` §3). This is modeled as two
nullable FK columns per endpoint rather than one, with a `CHECK` constraint
requiring exactly one of each pair to be set:

| Column | Type | Notes |
| --- | --- | --- |
| `id` | INT PK | Auto-increment surrogate key |
| `model_id` | INT FK → models | Owning model |
| `xmi_identifier` | VARCHAR(255) | `identifier` attribute on `<relationship>` |
| `type` | VARCHAR(100) | `xsi:type` value (e.g. `Assignment`, `Access`) |
| `source_element_id` | INT FK → elements, nullable | Set when the source is an element |
| `source_relationship_id` | INT FK → relationships, nullable | Set when the source is another relationship |
| `target_element_id` | INT FK → elements, nullable | Set when the target is an element |
| `target_relationship_id` | INT FK → relationships, nullable | Set when the target is another relationship |
| `name` | VARCHAR(500) | Nullable |
| `documentation` | TEXT | Nullable |
| `access_type` | VARCHAR(20) | `Access` only — `Access` \| `Read` \| `Write` \| `ReadWrite` |
| `influence_modifier` | VARCHAR(10) | `Influence` only — `+` \| `++` \| `-` \| `--` \| `0`–`10` or any string |
| `is_directed` | BOOLEAN | `Association` only — default `FALSE` |

Constraints: `(model_id, xmi_identifier)` unique;
`chk_relationships_source` — `(source_element_id IS NOT NULL) + (source_relationship_id IS NOT NULL) = 1`;
`chk_relationships_target` — the same shape for the target pair. All four FK
columns cascade on delete, so deleting an element or relationship that is
itself the source/target of other relationships deletes those too.

---

### 2.4 `property_definitions`

Declares property types for a model; corresponds to `<propertyDefinition>` elements.

| Column | Type | Notes |
| --- | --- | --- |
| `id` | INT PK | Auto-increment surrogate key |
| `model_id` | INT FK → models | Owning model |
| `xmi_identifier` | VARCHAR(255) | `identifier` attribute on `<propertyDefinition>` |
| `name` | VARCHAR(255) | Property name |
| `data_type` | ENUM / TEXT | `string` \| `boolean` \| `currency` \| `date` \| `time` \| `number` |

Unique constraint: `(model_id, xmi_identifier)`.

---

### 2.5 `properties`

Stores all property values regardless of what they are attached to. Exactly one of the four
owner FK columns is non-NULL per row, enforced by a CHECK constraint.

| Column | Type | Notes |
| --- | --- | --- |
| `id` | INT PK | Auto-increment surrogate key |
| `property_definition_id` | INT FK → property_definitions | Which property type this value belongs to |
| `value` | TEXT | The property value |
| `lang` | VARCHAR(35) | `xml:lang` of this `<value>`; nullable |
| `model_id` | INT FK → models | Set when attached to a model; otherwise NULL |
| `element_id` | INT FK → elements | Set when attached to an element; otherwise NULL |
| `relationship_id` | INT FK → relationships | Set when attached to a relationship; otherwise NULL |
| `view_id` | INT FK → views | Set when attached to a view; otherwise NULL |

CHECK: `(model_id IS NOT NULL) + (element_id IS NOT NULL) + (relationship_id IS NOT NULL) + (view_id IS NOT NULL) = 1`

> **Multi-value / multi-language properties:** the XSD allows a single `<property>` to contain more than one `<value>` (see `xmi-basic-description.md` §5.2). There is no uniqueness constraint tying a `(property_definition_id, owner)` pair to a single row, so this maps naturally — each `<value>` becomes its own row sharing the same `property_definition_id` and owner FK, differentiated by `lang`.
>
> **Views can own properties too:** `<view>` extends `NamedReferenceableType` + `PropertiesGroup` in the XSD, so it can carry its own `<properties>` block exactly like a model, element, or relationship — hence the fourth owner column.

---

### 2.6 `organizations`

Represents the `<organizations>` folder tree using a self-referential adjacency list.
A row is a **folder** when `label` is set and all three `ref_*` columns are NULL.
A row is a **leaf** when one of the `ref_*` columns is set and `label` is NULL.
A leaf can reference an element, a relationship or a view.

| Column | Type | Notes |
| --- | --- | --- |
| `id` | INT PK | Auto-increment surrogate key |
| `model_id` | INT FK → models | Owning model |
| `parent_id` | INT FK → organizations | NULL for root-level items |
| `xmi_identifier` | VARCHAR(255) | Optional `identifier` on `<item>`; nullable |
| `label` | VARCHAR(500) | Folder display label; NULL for leaf nodes |
| `documentation` | TEXT | `<documentation>` of a folder; nullable |
| `sort_order` | INT | Preserves sibling order from the source XML; default 0 |
| `ref_element_id` | INT FK → elements | Set for leaf references to elements |
| `ref_relationship_id` | INT FK → relationships | Set for leaf references to relationships |
| `ref_view_id` | INT FK → views | Set for leaf references to views |

CHECK constraint `chk_organizations_single_ref`: at most one of the three `ref_*` columns is set.

All three references use `ON DELETE CASCADE`: a leaf is deleted together with what it references.
Until migration `0004` the two older ones used `SET NULL`, which left a row with neither label nor
reference behind; `0004` deletes those rows.

When a file has several `<organizations>` blocks, their top-level items become root rows in document
order. The export writes them as one block.

---

### 2.7 `model_metadata`

Represents the optional `<metadata>` element (see `xmi-basic-description.md` §6). Because `<metadata>`
content comes from an arbitrary external vocabulary (Dublin Core in the samples, but any namespace is
legal), it is stored as a raw serialized XML fragment rather than as individual columns — this is the
only way to guarantee no information loss regardless of which vocabulary a file uses.

One row represents one `<schemaInfo>` block. The XSD's inline form (fields directly inside `<metadata>`,
used by the sample file) is normalized on import into a single implicit row, identical in shape to an
explicit `<schemaInfo>` wrapper — this is why `sort_order` exists, to preserve block order when a file
uses multiple `<schemaInfo>` wrappers (see §6.1a of the XMI description).

| Column | Type | Notes |
| --- | --- | --- |
| `id` | INT PK | Auto-increment surrogate key |
| `model_id` | INT FK → models | Owning model |
| `schema_name` | VARCHAR(255) | Content of `<schema>`; nullable |
| `schema_version` | VARCHAR(50) | Content of `<schemaversion>`; nullable |
| `content` | TEXT (or `LONGTEXT` on MariaDB) | Raw serialized XML of the vocabulary-specific elements (e.g. `<dc:title>...</dc:title><dc:creator>...</dc:creator>`) |
| `sort_order` | INT | Preserves block order when multiple `<schemaInfo>` blocks exist; default 0 |

---

### 2.8 `views`

Represents a single `<view>` diagram (see `xmi-basic-description.md` §7). A model can have zero or
more views, each holding its own tree of `<node>`s and list of `<connection>`s.

| Column | Type | Notes |
| --- | --- | --- |
| `id` | INT PK | Auto-increment surrogate key |
| `model_id` | INT FK → models | Owning model |
| `xmi_identifier` | VARCHAR(255) | `identifier` attribute on `<view>` |
| `type` | VARCHAR(50) | `xsi:type` value; `"Diagram"` in the current XSD (the only concrete `ViewType`) |
| `name` | VARCHAR(500) | Content of the first `<name>` element; required per XSD |
| `documentation` | TEXT | Nullable |
| `viewpoint` | VARCHAR(255) | `viewpoint` attribute — free text or a name from `ViewpointsEnum` (Appendix D); nullable |
| `viewpoint_ref` | VARCHAR(255) | `viewpointRef` attribute — the raw XMI identifier string of a `<viewpoint>` definition; nullable. Stored as plain text rather than a true FK — see the viewpoint-catalog note in §4 |
| `sort_order` | INT | Preserves the original order of `<view>` elements under `<diagrams>`; default 0 |
| `origin` | VARCHAR(10) | `source` (from the model's file) or `created` (made through the API); default `source`. Not in the XMI (BL-56, migration 0011; see `CREATED_VIEWS.md`) |
| `based_on` | VARCHAR(255) | A created view: the XMI identifier of the source view it copies; nullable |
| `lost` | JSON | A created view: what the last update from the source took out of it; nullable |
| `created_by`, `created_at` | VARCHAR(255), DATETIME | A created view: who made it and when; nullable |
| `content_revision` | INT | A created view: how often its content was saved; nullable |
| `recipe` | TEXT | A created view that is a recipe (3.22.0, migration 0012): the parameters of an ArchiMate Browser link to a generated diagram, held instead of nodes and connections; NULL for every other view. Not in the XMI (an export leaves recipes out) |
| `script`, `script_key` | VARCHAR(255), TEXT | A recipe made by a recipe script (3.24.0, migration 0013): the script's name, and which of its diagrams it is (the name template, and for `for each` a unit separator and the element's link token); running the script again finds its recipes by them. NULL for every other view. Not in the XMI |

Unique constraint: `(model_id, xmi_identifier)`.

Property values attached to a view (`<view><properties>`) are stored in the shared `properties` table
via its `view_id` column (see §2.5).

---

### 2.9 `nodes`

Represents a single `<node>` on a view (see `xmi-basic-description.md` §7.3). Nodes form a tree via the
self-referential `parent_node_id` column (adjacency list, same pattern as `organizations`), so `Container`
and `Element` nodes can visually nest other nodes.

| Column | Type | Notes |
| --- | --- | --- |
| `id` | INT PK | Auto-increment surrogate key |
| `model_id` | INT FK → models | Denormalized for identifier-scoping and simpler queries (see §4) |
| `view_id` | INT FK → views | Owning view |
| `parent_node_id` | INT FK → nodes | NULL for a top-level node (direct child of the view) |
| `xmi_identifier` | VARCHAR(255) | `identifier` attribute on `<node>` |
| `type` | VARCHAR(20) | `xsi:type`: `Element` \| `Container` \| `Label` |
| `x`, `y` | INT | Position of the top-left corner, relative to the view's origin |
| `w`, `h` | INT | Width / height of the bounding box |
| `element_ref_id` | INT FK → elements | Required when `type = 'Element'`; NULL otherwise |
| `concept_ref_element_id` | INT FK → elements | `Label` only — set when `conceptRef` points to an element |
| `concept_ref_relationship_id` | INT FK → relationships | `Label` only — set when `conceptRef` points to a relationship |
| `xpath_part` | VARCHAR(1000) | `Label` only — the `xpathPart` attribute; nullable |
| `label` | VARCHAR(500) | Override display text for this node only; nullable |
| `documentation` | TEXT | Override documentation for this node only; nullable |
| `view_ref_id` | INT FK → views | Optional drill-down target view (first `<viewRef>` only — see §4) |
| `sort_order` | INT | Sibling z-order, per document order; default 0 |
| `line_color_r`, `line_color_g`, `line_color_b`, `line_color_a` | INT | `<style><lineColor>`; r/g/b 0–255, a 0–100; all nullable |
| `fill_color_r`, `fill_color_g`, `fill_color_b`, `fill_color_a` | INT | `<style><fillColor>`; same ranges; all nullable |
| `font_name` | VARCHAR(255) | `<style><font name="...">`; nullable |
| `font_size` | DECIMAL(4,1) | `<style><font size="...">`; nullable |
| `font_style` | VARCHAR(50) | Space-separated combination of `plain`\|`bold`\|`italic`\|`underline`; nullable |
| `font_color_r`, `font_color_g`, `font_color_b`, `font_color_a` | INT | Nested `<font><color>`; nullable |
| `line_width` | INT | `<style lineWidth="...">`; nullable |

Unique constraint: `(model_id, xmi_identifier)`.

CHECK constraints:
- `type <> 'Element' OR element_ref_id IS NOT NULL` — Element nodes must reference an element
- `concept_ref_element_id IS NULL OR concept_ref_relationship_id IS NULL` — a Label's `conceptRef` points to at most one of element/relationship

---

### 2.10 `connections`

Represents a single `<connection>` on a view (see `xmi-basic-description.md` §7.4). Its ends reference
**nodes or other connections of the same view**, not elements/relationships — the diagram topology is a
separate graph layered over the model-level `source`/`target` already on the underlying `<relationship>`.
A connection ends on another connection when the view draws a relationship whose source or target is
itself a relationship. Each end therefore has two nullable columns, of which at most one is set.

| Column | Type | Notes |
| --- | --- | --- |
| `id` | INT PK | Auto-increment surrogate key |
| `model_id` | INT FK → models | Denormalized, same rationale as `nodes` |
| `view_id` | INT FK → views | Owning view |
| `xmi_identifier` | VARCHAR(255) | `identifier` attribute on `<connection>` |
| `type` | VARCHAR(20) | `xsi:type`: `Relationship` \| `NestingRelationship` \| `Line` |
| `source_node_id` | INT FK → nodes | Set when the connection starts at a node |
| `source_connection_id` | INT FK → connections | Set when the connection starts at another connection |
| `target_node_id` | INT FK → nodes | Set when the connection ends at a node |
| `target_connection_id` | INT FK → connections | Set when the connection ends at another connection |
| `relationship_ref_id` | INT FK → relationships | Required when `type IN ('Relationship', 'NestingRelationship')`; NULL for `Line` |
| `label` | VARCHAR(500) | Override display text; nullable |
| `documentation` | TEXT | Override documentation; nullable |
| `source_attachment_x`, `source_attachment_y` | INT | `<sourceAttachment>` point; nullable |
| `target_attachment_x`, `target_attachment_y` | INT | `<targetAttachment>` point; nullable |
| `view_ref_id` | INT FK → views | Optional drill-down target view (first `<viewRef>` only — see §4) |
| `sort_order` | INT | Document order; default 0 |
| *(16 style columns)* | | Identical set to `nodes` — `line_color_*`, `fill_color_*`, `font_*`, `line_width` |

Unique constraint: `(model_id, xmi_identifier)`.

CHECK constraint `chk_connections_endpoints`:

* at most one of `source_node_id` / `source_connection_id` is set, and likewise for the target;
* unless `type = 'Line'`, each end has one of its two columns set and `relationship_ref_id` is set.

Both `*_connection_id` columns use `ON DELETE CASCADE`: deleting a connection deletes the connections
that end on it. A connection that ends on itself, directly or through others, cannot be expressed as a
CHECK constraint; the API rejects it and the import skips such connections.

---

### 2.11 `bendpoints`

Represents the ordered list of `<bendpoint>` waypoints on a `<connection>` — a separate child table
because a connection may have any number of them, and their order matters for correct line routing.

| Column | Type | Notes |
| --- | --- | --- |
| `id` | INT PK | Auto-increment surrogate key |
| `connection_id` | INT FK → connections | Owning connection |
| `x`, `y` | INT | Waypoint coordinates |
| `sort_order` | INT | Waypoint order along the line; default 0 |

### 2.11a `recipe_scripts`

The text of a recipe script as it was last run (3.25.0, migration 0014; see `RECIPE_SCRIPTS.md`). Written by
every run of the script; the recipes it made are the views whose `script` is its name (no foreign key between
them). Not in the XMI.

| Column | Type | Notes |
| --- | --- | --- |
| `id` | INT PK | Auto-increment surrogate key |
| `model_id` | INT FK → models | Owning model; deleted with it |
| `name` | VARCHAR(255) | The name of `script "…"`; unique within the model |
| `text` | TEXT | The whole script as run, or as kept without running (3.26.0) |
| `live` | BOOLEAN | A live template (3.26.0, migration 0015): makes no views; its diagrams are worked out whenever asked for. Default false |
| `created_by`, `created_at` | VARCHAR(255), DATETIME | Who ran it first and when (UTC); nullable |
| `updated_by`, `updated_at` | VARCHAR(255), DATETIME | Who ran it last and when (UTC); nullable |

Unique constraint: `(model_id, name)`.

---

### 2.12 Tables outside a model's content

Four tables hold what the API needs to run, not what the exchange format
describes; an export never writes them.

| Table | Since | Holds |
| --- | --- | --- |
| `model_links` | migration 0005 (API 2.8.0) | A model linked to a file on the server (one row per model, `model_id` the key): `path`, `interval_minutes`, the file's `file_sha256`, and when and how the last check and update went (`last_checked_at`, `last_updated_at`, `last_status`, `last_message`). See the README, *Archi files and linked models* |
| `users` | migration 0008 (API 3.11.0) | People and programs with a `role` (`reader`, `editor`, `admin`): `name` (unique), `display_name`, `disabled`, `created_at` |
| `api_keys` | migration 0008 | A user's keys: `label`, the key's `sha256` digest (never the key), `expires_at`, `revoked_at`, `last_used_at`. See `ACCESS_RIGHTS.md` |
| `change_log` | migration 0008 | The record of changes: one row per changed item, with `time`, `model_id` and `model_name`, the model's `revision`, who (`user_name`, `key_label`, `client`, `request_id`), the `op`, the item (`kind`, `item_id`, `xmi_identifier`, `name`) and its fields `before` and `after` as JSON. Read by `GET …/history` and by the change events (`GET /events`, 3.17.0); kept for ever or `CHANGE_LOG_DAYS` days. No foreign key to `models`: the entries of a deleted model stay |

---

## 3. Entity Diagram

```
models
 ├──< elements              (model_id)
 ├──< relationships         (model_id,
 │                           source_element_id → elements | source_relationship_id → relationships,
 │                           target_element_id → elements | target_relationship_id → relationships)
 ├──< property_definitions  (model_id)
 ├──< properties            (property_definition_id,
 │                           model_id | element_id | relationship_id | view_id)
 ├──< organizations         (model_id,
 │                            parent_id → organizations,
 │                            ref_element_id → elements | ref_relationship_id → relationships
 │                              | ref_view_id → views)
 ├──< model_metadata        (model_id)
 └──< views                 (model_id)
       ├──< nodes           (view_id, model_id,
       │                     parent_node_id → nodes,
       │                     element_ref_id → elements,
       │                     concept_ref_element_id → elements,
       │                     concept_ref_relationship_id → relationships,
       │                     view_ref_id → views)
       └──< connections     (view_id, model_id,
                              source_node_id → nodes | source_connection_id → connections,
                              target_node_id → nodes | target_connection_id → connections,
                              relationship_ref_id → relationships,
                              view_ref_id → views)
             └──< bendpoints (connection_id)
```

---

## 4. Design Decisions

| Decision | Choice | Reason |
| --- | --- | --- |
| PK type | `INT AUTO_INCREMENT` | XMI identifiers collide across models |
| XMI traceability | `xmi_identifier` VARCHAR column | Needed for re-export and debugging |
| Within-model uniqueness | `UNIQUE(model_id, xmi_identifier)` | Approximates the XSD's `xs:ID` scope, which is actually **document-wide** across every concept, view, node, and connection combined (see `xmi-basic-description.md` §9). Enforcing one global unique constraint across seven different tables isn't practical in a relational schema without triggers; scoping the constraint per-table-per-model is safe in practice since real-world tools always generate globally-unique identifiers. A hand-crafted file with a colliding ID across two different concept types (e.g. an element and a view sharing the same `identifier`) would violate the XSD without violating these constraints — an accepted, documented gap |
| Multi-language names | Single `name`/`label` column | One language per row is sufficient at this scale; add a `_names` side-table only if multilingual export is needed. Applies uniformly to `models.name`, `elements.name`, `relationships.name`, `views.name`, and `nodes.label` |
| `elements.name` nullability | Nullable | `Grouping`, `Location`, `AndJunction`, `OrJunction` don't require `<name>` per the XSD (see `xmi-basic-description.md` §2); all other element types do, but relaxing the column for four types is simpler than a partial constraint |
| Type-specific relationship extras | Sparse nullable columns | Only 3 of 11 relationship types carry extra attributes; a separate table would be over-engineering |
| Relationship source/target | Nullable FK pair per endpoint (`*_element_id` / `*_relationship_id`) + `CHECK (... = 1)` | The XSD's `source`/`target` are plain `xs:IDREF`, so either endpoint may be an element *or another relationship*; a single FK column can't target two tables, and a lone relationship-id column with no element option would lose the common case. Mirrors the pattern already used for `nodes.concept_ref_element_id`/`concept_ref_relationship_id`, except source/target are **required** (exactly one, not at most one) |
| Property owner | Nullable FK quartet + CHECK | Extended from 3 to 4 owners (added `view_id`) since `<view>` can also carry `<properties>`; still no polymorphic magic, sparse rows are fine at this scale |
| Multi-value properties | No uniqueness constraint on `(property_definition_id, owner)` | The XSD allows multiple `<value>` per `<property>` (see §5.2 of the XMI description); each becomes its own row, differentiated by the `lang` column |
| Organization tree | Self-join on `parent_id` | Standard adjacency list; nested sets are unnecessary at this depth and scale |
| Organization leaf | Nullable FK trio (`ref_element_id` / `ref_relationship_id` / `ref_view_id`) + `CHECK (... <= 1)`, `ON DELETE CASCADE` | The XSD's `identifierRef` may name an element, a relationship or a view. A leaf has no meaning without its target, so it is deleted with it rather than left as an empty row |
| Connection ends | Nullable FK pair per end (`*_node_id` / `*_connection_id`) + `CHECK` | The XSD's `ConnectionSourceRef` / `ConnectionTargetRef` refer to a node or a connection of the view. Same pattern as relationship source/target, except that a `Line` may leave an end out |
| Model revision | `models.revision` counter, incremented by the API in the transaction of each change | Lets a client cache derived results (neighbourhoods, statistics) per model without comparing content. Not part of the exchange format: an imported model starts at 0 and the export does not write it |
| Text position and alignment of node labels | **Not modeled** | Archi stores them, but the Open Exchange Format has no attribute for them: none of the four XSD files declares one, so Archi's exchange export drops them and an import can never learn them. Adding columns would only serve a client that sets them through the API and would need an extension namespace on export; revisit if such a client appears (API-12 of the v2 specification, option B) |
| Metadata storage | Raw XML fragment (`model_metadata.content`) + extracted `schema_name`/`schema_version` | `<metadata>` content comes from an arbitrary external vocabulary (Dublin Core or otherwise); storing individual columns per vocabulary is infeasible, so the safest lossless option is a raw serialized fragment, with the two hint fields extracted for convenience/filtering |
| Node/connection tree | Self-join on `parent_node_id`, denormalized `model_id`/`view_id` on every row | Mirrors the `organizations` adjacency-list pattern; direct `view_id` avoids a recursive query just to find "all nodes in view X" |
| Style attributes | Inlined nullable columns on `nodes`/`connections` (not a separate `styles` table) | `<style>` is 0..1 per node/connection with a small fixed set of scalar fields (colors, font, line width); a join table would add overhead for no benefit, consistent with the "sparse nullable columns over over-engineering" philosophy already used for relationship extras |
| `<viewpoints>` catalog (full `<viewpoint>` definitions: concerns, stakeholders, allowed types, modeling notes) | **Not modeled** — only `views.viewpoint` / `views.viewpoint_ref` plain-string columns | An advanced, rarely-used feature not exercised by any sample file (see `xmi-basic-description.md` §7.6). Deliberately deferred rather than partially/speculatively modeled; revisit if a real file requires it |
| Multiple `<viewRef>` per node/connection | Single nullable `view_ref_id` column (not a child table) | The XSD technically allows 0..unbounded drill-down view references per node/connection, but this is an obscure feature not exercised by any sample file; only the first reference is preserved — a documented, deliberate simplification |
| Stereotypes / `extensions` | **Not modeled** | Referenced by key/keyref plumbing in `archimate3_Model.xsd` but no `<stereotype>`/`<extensions>` element type is actually defined in any of the four XSD files — a forward-looking hook for a companion schema, out of scope here |

---

## 5. SQL Scripts

For reading the data with SQL (exports, reports, properties as columns), the skill
`skills/archimate-db-sql/` holds a column-by-column reference of this schema, the
differences between SQLite and MariaDB that matter for queries, and tested queries.
A migration that changes the schema updates it too (README, *Adding a migration*).

Two scripts show the schema of a deployed database, one per dialect:

| File | Target |
| --- | --- |
| `create_sqlite.sql` | SQLite |
| `create_mariadb.sql` | MariaDB (InnoDB, `utf8mb4`) |

They are **generated**, not written by hand: `docs/generate_reference_sql.py` runs the Alembic
migrations on an empty database and writes down what the database then reports. They are for reading.
To create or change a database, run `alembic upgrade head`.

```bash
python docs/generate_reference_sql.py --mariadb mysql+pymysql://user:password@host:3306/empty_scratch_db
```

Run it after adding a migration. A test (`tests/test_migrations.py`) fails when `create_sqlite.sql` no
longer matches the migrations, or when `create_mariadb.sql` was generated from an older revision.

### Key dialect differences

| Feature | MariaDB | SQLite |
| --- | --- | --- |
| Auto-increment | `int(11) NOT NULL AUTO_INCREMENT` | `INTEGER NOT NULL` primary key (SQLite numbers the rows itself) |
| Boolean type | `tinyint(1)` | `BOOLEAN` (stored as 0 / 1) |
| Foreign key enforcement | Always on with InnoDB | Requires `PRAGMA foreign_keys = ON` on every connection; the application sets it (`app/database.py`) |
| Indexes | Listed inside `CREATE TABLE` as `KEY` | Separate `CREATE INDEX` statements |
| Character set | `DEFAULT CHARSET=utf8mb4` | UTF-8 by default; no declaration needed |
| Value ranges (colours, sizes) | Not constrained | Not constrained |

Value ranges that the XSD defines (colour components 0–255, alpha 0–100, positive sizes) are not
enforced by either schema; the API checks them on every write since 3.5.0 (backlog item BL-2).
