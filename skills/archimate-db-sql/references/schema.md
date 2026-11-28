# Schema reference (Alembic revision 0015)

Every table and every column of the API's database, with what it means for a
query. `tests/test_sql_skill.py` compares the `### table` sections and their
column rows below with the real database: a column added, renamed or dropped by a
migration fails it until this file follows. The full DDL is in the API's
`docs/create_sqlite.sql` and `docs/create_mariadb.sql`; the design in
`docs/xmi_basic_db_description.md`.

Contents: [Conventions](#conventions) · [Model content](#model-content) ·
[Views](#views-diagrams) · [Folders](#folders) · [Properties](#properties) ·
[Outside a model's content](#outside-a-models-content) · [Traps](#traps)

## Conventions

- Every table has an integer `id` (except `model_links`, keyed by `model_id`). Ids
  are the API's: they change when a model is replaced from its file. The stable key
  of an item within its model is `xmi_identifier` (the identifier in the exchange
  file, e.g. `id-4f2c...`).
- Every content table has `model_id`; filter by it (join `models` for the name).
- `sort_order` keeps the order of the source file; order by it, then `id`.
- `*_folded` columns are `casefold()` copies of names, documentation and property
  values, kept by the API for its search. Useful for case-insensitive matching in
  SQLite (`name_folded LIKE '%erp%'` with a lower-case pattern); never needed in
  MariaDB, whose collation (`utf8mb4_unicode_ci`) already ignores case.
- Booleans are `0`/`1`. Date-times are UTC, without zone: text
  `YYYY-MM-DD HH:MM:SS[.ffffff]` in SQLite, `DATETIME` in MariaDB; comparing with
  `'2026-10-01'` works in both.
- Colours are split into `*_r`, `*_g`, `*_b` (0-255) and `*_a` (alpha, 0-100).

## Model content

### `models`

| Column | Meaning |
| --- | --- |
| `id` | The model's id |
| `xmi_identifier` | The model's identifier in its exchange file. Several copies of one file share it |
| `version` | The version label of the model (free text, may be NULL) |
| `name` | The model's name. Not unique |
| `documentation` | The model's documentation |
| `revision` | Counts every change to the model; `0` for a new model |
| `etag_salt` | Internal (HTTP caching). Ignore |

### `elements`

| Column | Meaning |
| --- | --- |
| `id` | The element's id |
| `model_id` | Its model |
| `xmi_identifier` | Its identifier in the exchange file; unique within the model |
| `type` | The ArchiMate type, CamelCase: `BusinessActor`, `ApplicationComponent`, `Node`, `Grouping`, `AndJunction`, ... (62 types; the layer is derived, recipe R2) |
| `name` | Its name; may be NULL (junctions usually have none) |
| `documentation` | Its documentation; may be NULL |
| `name_folded` | `casefold(name)`, for searching |
| `documentation_folded` | `casefold(documentation)`, for searching |

### `relationships`

| Column | Meaning |
| --- | --- |
| `id` | The relationship's id |
| `model_id` | Its model |
| `xmi_identifier` | Its identifier in the exchange file |
| `type` | `Composition`, `Aggregation`, `Assignment`, `Realization`, `Serving`, `Access`, `Influence`, `Triggering`, `Flow`, `Specialization`, `Association` |
| `name` | Its name; usually NULL |
| `documentation` | Its documentation |
| `access_type` | Access only: `Access`, `Read`, `Write`, `ReadWrite` (NULL elsewhere) |
| `influence_modifier` | Influence only: the strength, e.g. `+`, `++`, `-` (free text) |
| `is_directed` | Association only: `1` directed, `0` or NULL not |
| `source_element_id` | The source, when it is an element |
| `source_relationship_id` | The source, when it is a relationship (exactly one of the two is set) |
| `target_element_id` | The target, when it is an element |
| `target_relationship_id` | The target, when it is a relationship (exactly one of the two is set) |
| `name_folded` | `casefold(name)` |
| `documentation_folded` | `casefold(documentation)` |

### `model_metadata`

| Column | Meaning |
| --- | --- |
| `id` | The block's id |
| `model_id` | Its model |
| `schema_name` | The metadata schema, e.g. `Dublin Core` |
| `schema_version` | Its version |
| `content` | The block's XML, as text |
| `sort_order` | Order of the blocks |

## Views (diagrams)

### `views`

| Column | Meaning |
| --- | --- |
| `id` | The view's id |
| `model_id` | Its model |
| `xmi_identifier` | Its identifier in the exchange file |
| `type` | Always `Diagram` today |
| `name` | Its name |
| `documentation` | Its documentation |
| `viewpoint` | The ArchiMate viewpoint, e.g. `Layered`; may be NULL |
| `viewpoint_ref` | A reference to a viewpoint definition; rarely set |
| `sort_order` | Order of the views in the file |
| `name_folded` | `casefold(name)` |
| `documentation_folded` | `casefold(documentation)` |
| `origin` | `source` (came with the model's file; never changed by the tools) or `created` (made in the Browser or through the API) |
| `based_on` | A created view: the xmi_identifier of the view it was made from, if any |
| `lost` | A created view: JSON list of what an update from the file took out of it; NULL when nothing |
| `created_by` | A created view: who made it |
| `created_at` | A created view: when |
| `content_revision` | A created view: counts changes of its content |
| `recipe` | A created view that is a *recipe* (3.22.0): the parameters of an ArchiMate Browser link to a generated diagram (`d=…&f=…`), instead of nodes and connections; NULL for every other view. Recipes have no rows in `nodes` and `connections` |
| `script` | A recipe made by a *recipe script* (3.24.0): the script's name; NULL for every other view |
| `script_key` | Which diagram of its script the recipe is: the diagram's name template, and for `for each` a unit separator (`CHAR(31)`) and the element's link token (its escaped xmi_identifier) |

### `nodes`

The boxes of a view. Nested boxes have `parent_node_id`.

| Column | Meaning |
| --- | --- |
| `id` | The node's id |
| `model_id` | Its model |
| `view_id` | Its view |
| `parent_node_id` | The node it is drawn inside; NULL at the top level of the view |
| `xmi_identifier` | Its identifier in the exchange file |
| `type` | `Element` (shows an element), `Container` (a visual group, not an ArchiMate element), `Label` (a note, or a drill-down link to another view) |
| `x` | Left edge, relative to the view |
| `y` | Top edge |
| `w` | Width |
| `h` | Height |
| `element_ref_id` | `Element` nodes: the element shown |
| `concept_ref_element_id` | `Label` nodes: an element the label's text refers to |
| `concept_ref_relationship_id` | `Label` nodes: a relationship the label's text refers to |
| `xpath_part` | `Label` nodes: the expression of the label's text |
| `label` | The text of a `Label` or `Container` |
| `documentation` | Its documentation |
| `view_ref_id` | A drill-down link: the view it opens |
| `sort_order` | Drawing order among its siblings |
| `line_color_r` | Line colour, red |
| `line_color_g` | Line colour, green |
| `line_color_b` | Line colour, blue |
| `line_color_a` | Line colour, alpha |
| `fill_color_r` | Fill colour, red |
| `fill_color_g` | Fill colour, green |
| `fill_color_b` | Fill colour, blue |
| `fill_color_a` | Fill colour, alpha |
| `font_name` | Font |
| `font_size` | Font size (decimal) |
| `font_style` | e.g. `bold italic` |
| `font_color_r` | Font colour, red |
| `font_color_g` | Font colour, green |
| `font_color_b` | Font colour, blue |
| `font_color_a` | Font colour, alpha |
| `line_width` | Line width |

### `connections`

The lines of a view.

| Column | Meaning |
| --- | --- |
| `id` | The connection's id |
| `model_id` | Its model |
| `view_id` | Its view |
| `xmi_identifier` | Its identifier in the exchange file |
| `type` | `Relationship` (shows a relationship), `NestingRelationship`, or `Line` (a plain line, no relationship) |
| `source_node_id` | The node it starts at |
| `target_node_id` | The node it ends at |
| `relationship_ref_id` | The relationship shown (NULL for a `Line`) |
| `label` | Its text |
| `documentation` | Its documentation |
| `source_attachment_x` | Where it leaves the source, if fixed |
| `source_attachment_y` | |
| `target_attachment_x` | Where it reaches the target, if fixed |
| `target_attachment_y` | |
| `view_ref_id` | A drill-down link: the view it opens |
| `sort_order` | Drawing order |
| `line_color_r` | Line colour, red |
| `line_color_g` | Line colour, green |
| `line_color_b` | Line colour, blue |
| `line_color_a` | Line colour, alpha |
| `fill_color_r` | Fill colour, red |
| `fill_color_g` | Fill colour, green |
| `fill_color_b` | Fill colour, blue |
| `fill_color_a` | Fill colour, alpha |
| `font_name` | Font |
| `font_size` | Font size |
| `font_style` | Font style |
| `font_color_r` | Font colour, red |
| `font_color_g` | Font colour, green |
| `font_color_b` | Font colour, blue |
| `font_color_a` | Font colour, alpha |
| `line_width` | Line width |
| `source_connection_id` | The connection it starts at, when it starts on another line (instead of a node) |
| `target_connection_id` | The connection it ends at, when it ends on another line |

### `bendpoints`

| Column | Meaning |
| --- | --- |
| `id` | The bendpoint's id |
| `connection_id` | Its connection |
| `x` | Position |
| `y` | Position |
| `sort_order` | Order along the line |

### `recipe_scripts`

The text of a *recipe script* as it was last run (3.25.0), kept with the model. The recipes it made are the
`views` whose `script` is its `name`; there is no foreign key between them (a script may have recipes and no
kept text, made before 3.25.0, or kept text and no recipes).

| Column | Meaning |
| --- | --- |
| `id` | The script's id |
| `model_id` | Its model |
| `name` | The name of `script "…"`, unique within the model; `views.script` holds it |
| `text` | The whole script as run (or as kept without running) |
| `live` | 1 for a *live template* (3.26.0): it made no views; its diagrams are worked out by the API whenever asked for. 0 for a script whose runs make recipes |
| `created_by` | Who ran it first (a user name; NULL without users) |
| `created_at` | When (UTC) |
| `updated_by` | Who ran it last |
| `updated_at` | When (UTC) |

## Folders

### `organizations`

One tree per model: folders, and the items filed in them.

| Column | Meaning |
| --- | --- |
| `id` | The row's id |
| `model_id` | Its model |
| `parent_id` | The folder it is in; NULL at the top level |
| `xmi_identifier` | The folder's identifier in the exchange file; often NULL for item rows |
| `label` | A folder's name (`Business`, `Application`, `Relations`, `Views`, ... at the top, as Archi names them) |
| `sort_order` | Order within the parent |
| `ref_element_id` | An item row: the element filed here |
| `ref_relationship_id` | An item row: the relationship filed here |
| `ref_view_id` | An item row: the view filed here |
| `documentation` | A folder's documentation |

A **folder** is a row with all three `ref_*` NULL. An **item row** has exactly one
set, and its `parent_id` is the folder it is filed in. Created views are not filed.

## Properties

### `property_definitions`

| Column | Meaning |
| --- | --- |
| `id` | The definition's id |
| `model_id` | Its model |
| `xmi_identifier` | Its identifier in the exchange file |
| `name` | The property's name, e.g. `Owner`; unique within the model |
| `data_type` | `string`, `boolean`, `currency`, `date`, `time` or `number` - a declaration only: values are text |

### `properties`

The values.

| Column | Meaning |
| --- | --- |
| `id` | The value's id |
| `property_definition_id` | Which property |
| `value` | The value, always text (`'1200'`, `'2021-03-01'`, `'true'`, or anything the author typed, like `'n/a'`) |
| `model_id` | Set **only** when the value belongs to the model itself |
| `element_id` | Set when it belongs to an element |
| `relationship_id` | Set when it belongs to a relationship |
| `lang` | Its language (`en`, `cs`, ...) or NULL |
| `view_id` | Set when it belongs to a view |
| `value_folded` | `casefold(value)` |

Exactly one of `model_id`, `element_id`, `relationship_id`, `view_id` is set. The
model of an element's value is `elements.model_id`.

## Outside a model's content

### `model_links`

A model linked to a file on the server and updated from it (then read-only).

| Column | Meaning |
| --- | --- |
| `model_id` | The model (the key) |
| `path` | The file on the server |
| `interval_minutes` | How often it is checked; NULL by hand only |
| `file_sha256` | Digest of the file last read |
| `last_checked_at` | When it was last checked |
| `last_updated_at` | When the model was last updated from it |
| `last_status` | Outcome of the last check: `updated`, `unchanged` or `failed` |
| `last_message` | Its message |

### `change_log`

The record of changes: one row per changed item (an import or replace is one row
for the model).

| Column | Meaning |
| --- | --- |
| `id` | The entry's id; grows with time |
| `time` | When (UTC) |
| `model_id` | The model (no foreign key: stays after the model is deleted) |
| `model_name` | The model's name at the time |
| `revision` | The model's revision after the change |
| `user_name` | Who: the user, or the fixed key's name |
| `key_label` | Which of their keys, e.g. `Browser` |
| `client` | The program: `ArchiMate Browser 2.27.2`, `ArchiMate MCP 1.11.0`, a script... |
| `request_id` | The API request, as in the API's log |
| `op` | `create`, `update`, `delete`, `import`, `replace`, `unlink`, `deleteModel` |
| `kind` | `model`, `element`, `relationship`, `view`, `node`, `connection`, `folder`, `property`, `propertyDefinition`, `metadata` |
| `item_id` | The item's id at the time |
| `xmi_identifier` | The item's identifier |
| `name` | The item's name at the time |
| `before` | JSON object of the changed fields before (camelCase keys: `name`, `documentation`, `type`, ...); NULL for `create` |
| `after` | JSON object after; NULL for `delete`. An `update` holds only the fields that changed |

`before` and `after` are reserved words: quote them, `` `before` `` (works in both
engines).

### `users`

| Column | Meaning |
| --- | --- |
| `id` | The user's id |
| `name` | Login-like name, as `change_log.user_name` shows it |
| `display_name` | Full name |
| `role` | `reader`, `editor` or `admin` |
| `disabled` | `1` when locked out |
| `created_at` | When made |

### `api_keys`

Keys of the users. Only digests are stored; never select `sha256` for a report.

| Column | Meaning |
| --- | --- |
| `id` | The key's id |
| `user_id` | Its user |
| `label` | What it is for, e.g. `Browser`, `MCP on laptop` |
| `sha256` | Digest of the key |
| `created_at` | When made |
| `expires_at` | Expiry, or NULL |
| `revoked_at` | When revoked, or NULL |
| `last_used_at` | Last use (updated at most every 5 minutes) |

## Traps

1. **`properties.model_id`** is the owner "model", not the model of the value.
   Filtering element properties by it returns nothing.
2. **Several values per owner and property** (one per language, or repeated):
   `MAX(CASE ...)` silently keeps one. Filter the language in the `JOIN`
   condition, or join the values with `GROUP_CONCAT` (recipe R7).
3. **Filter properties in the `JOIN`, not in `WHERE`**, when every element should
   appear: `LEFT JOIN properties p ON p.element_id = e.id AND p.lang IS NULL`.
   In `WHERE` it drops the elements without the property.
4. **Relationships to relationships**: an end may be a relationship; an inner join
   on `source_element_id` drops those rows. Join both and `COALESCE`.
5. **Items filed twice or nowhere**: a folder-path join gives one row per filing,
   or NULL.
6. **An element shown twice in a view** gives two node rows: `DISTINCT`.
7. **Numbers in properties are text**: `'n/a'` casts to `0` (with a warning in
   MariaDB). Sort or sum only after checking, e.g. keep the raw value next to the
   cast one.
8. **Model names are not unique**: a copy of a model has the same name. Check
   `SELECT id, name, revision FROM models` first, or filter by id.
9. **`name` may be NULL** (junctions, most relationships): `COALESCE(e.name, '')`
   or `COALESCE(e.name, e.type)` for display.
