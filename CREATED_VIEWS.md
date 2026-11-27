# Created views: the first writes of the Browser and the MCP server

Design of 2026-10-29, for the API (BL-56), the ArchiMate Browser (BR-25) and
the ArchiMate MCP server (MCP-28). **Status: decided on 2026-10-29**: the
recommendations (in bold at the end, V1 to V12) were taken. **The API's part
is done in 3.15.0**; what the implementation changed against this text is
marked *3.15.0*. The Browser's part (BR-25) is done in 2.22.0; *Edit view* opens a created view as a generated diagram with each element pinned where the view has it, so that every tool of generated diagrams works on it. The MCP server's part (MCP-28) is done in 1.9.0: all three parts are done.

[Why](#why) · [Principles](#principles) · [Two kinds of views](#two-kinds-of-views) ·
[The API](#the-api-bl-56) · [Updates from the source](#updates-from-the-source-the-one-way-sync) ·
[Export](#export) · [The Browser](#the-browser-br-25) · [The MCP server](#the-mcp-server-mcp-28) ·
[The write epic](#and-the-write-epic-later) · [Releases](#releases-and-order) ·
[Tests](#tests) · [Decisions](#decisions)

## Why

Today the Browser and the MCP server only read views. The API can create a
view (`POST …/views`, then nodes and connections), but every node needs its
position and size, and nothing in the API lays a diagram out. Only the
Browser lays out (ELK, in the page), and what it lays out is never stored: a
generated diagram or an editable copy lives only in the Browser's tab.

MCP-28 was parked on the question of who decides the positions. The answer,
taken on 2026-10-29 (option 1):

* **The layout stays in the Browser.** The Browser stores the diagram it
  drew, with its positions, as a view of the model: *Save as view*.
* **The MCP server proposes the content, not the layout.** It answers a link
  to a generated diagram of the elements and relationships it chose, the user
  arranges it in the Browser and saves it there. The MCP server can also
  rename and delete views, which needs no positions.

These are the first writes of the Browser, and the first that change views.
Two things come with them:

1. Views that came from the source of a model (an imported or linked file)
   and views created here must be told apart, always and by every client.
2. The model's source stays its only master. The file goes to the model,
   never back: **the sync is one-way**, and an update from the file must not
   destroy what was created here.

## Principles

* **P1. Two kinds of views.** A view is either a *source view* (it came
  from the model's file, by import, replace or the link's update) or a
  *created view* (made through the API: by the Browser, the MCP server or a
  script). The kind is stored with the view, answered with it and shown
  wherever a view is listed.
* **P2. Source views are the source's.** No client changes what they show.
  To change that, you save a copy of it, which is a created view. Since 3.23.0
  a source view is renamed (name, documentation, viewpoint) and deleted on a
  model mastered here, like any item there; on a model linked to a file it
  stays the file's.
* **P3. Created views are a layer over the source.** They show the source's
  elements and relationships and never change them. They cannot create
  elements or relationships; that is the later write epic.
* **P4. One-way.** The file updates the model. Nothing goes from the API to
  the file automatically. Created views leave the API only when someone
  exports them deliberately (see [Export](#export)).
* **P5. An update from the source keeps the created views.** It re-attaches
  them to the new version of the concepts they show. What the new version no
  longer has is taken out of them and said, both in the update's answer and
  on the view itself.
* **P6. The same rules as every write.** The `editor` role, item versions
  with `If-Match` (MU-7), and the record of changes (MU-16). Created views
  are the first piece of the multi-user epic's "editing in the Browser"
  (MU-28), so they are built with its mechanics from the start.

## Two kinds of views

| | Source view | Created view |
| --- | --- | --- |
| Comes from | import, replace, the link's update | `POST …/views` (Browser *Save as view*, MCP, scripts) |
| `origin` | `source` | `created` |
| Changed by | the next import or update only | its users through the API (`editor`) |
| On a linked model | read-only, like the whole model | **writable**: the one exception to the linked model's `409` |
| On an update from the source | replaced by the file's version | kept, re-attached, what is gone is listed in `lost` |
| In the folder tree | where the file files it | in the section *Created views*, outside the source's tree (V4) |
| In an export | always | only with `include=created` (V8) |
| Shows | whatever the file has | the model's elements and relationships, notes and visual groups |

## The API (BL-56)

### Data

Migration `0011_view_origin`:

* `views.origin`: `source` or `created`, not null. Every existing view is
  `source`. An import or update writes `source`, and `POST …/views` writes
  `created`.
* `views.based_on`: the XMI identifier of the source view a created view was
  copied from, or null. It is not a foreign key, because the source view may
  go away in an update.
* `views.lost`: JSON, null when nothing is lost. It lists the concepts an
  update took out of a created view (XMI identifier, name, type, and when),
  until a user clears it by saving the view.
* ~~Who created the view, and when, comes from the record of changes.~~
  *3.15.0:* columns `created_by` and `created_at`, since an update from the
  source inserts the view again; and `content_revision`, how often its
  content was saved, which is part of the view's version, so that saving the
  content is a change of the view (`412` for a stale `If-Match`).

### Endpoints

* `GET …/views` and the search: `origin=source|created` as a filter. Every
  view in an answer has `origin`, and a created one also has `basedOn`,
  `createdBy`, `createdAt` and `lost`. `GET …/stats` counts both kinds.
* `POST …/views` with `content`: a new view, its nodes and connections in
  one transaction. The nodes have client refs, so connections and nested
  nodes can point to them. This is how the Browser saves a diagram in one
  request. `basedOn` is optional.
* `PUT …/views/{id}/content` with `If-Match`: replaces the whole content of
  a created view (layout saved again, elements added or removed) in one
  transaction. This is the Browser's *Save*. The existing node and
  connection endpoints stay, for scripts.
* `PUT …/views/{id}` (name, documentation, viewpoint, properties) and
  `DELETE …/views/{id}`: as today, on created views.
* `/changes` (one transaction, `@ref`) gains `createView`, `updateView` and
  `deleteView`, so that the MCP server's `apply_changes` can rename and
  delete views with other changes.

### Rules

* A write to a **source view** or to its nodes and connections is refused
  with `409`: *"View 'X' comes from the model's source; save a copy of it
  to change it."* This holds for every model, not only linked ones (V2).
* On a **linked model**, created views and their content are writable. The
  rest of the model stays read-only.
* A created view's nodes may refer only to elements of the same model, and
  its connections only to relationships whose ends are shown by the nodes
  they join. Notes and visual groups are allowed. *3.15.0:* drill-down links
  (a node that opens another view) are allowed too, and an update keeps
  them while the view they open is there (V11).
* The role is `editor`. Each write is one entry in the record of changes, and
  a view saved again is one entry with its counts, not one per node.
* The MU-7 version applies to a view as a whole. Saving the content raises
  the view's version, so two people saving the same view get the
  `412` of today, with who changed it.

## Updates from the source: the one-way sync

An update (a replace by import, `POST …/link/update`, the link's scheduler)
replaces the source content in one transaction. The new steps are around
that:

1. **Before.** Read each created view's nodes and connections with the XMI
   identifiers of what they show. Ids change in a replace (BL-38); XMI
   identifiers don't.
2. **The replace, as today**, except that created views and their content
   are not deleted.
3. **After.** Point each node back to the element with its XMI identifier,
   and each connection to the relationship with its XMI identifier.
   * An element that is gone: its node goes. Nested nodes move up to its
     parent, and its connections go.
   * A relationship that is gone, or whose ends are no longer the elements
     of the nodes it joined: its connection goes.
   * Each one is added to the view's `lost`.
4. **Adoption.** The new file may hold a view with the same XMI identifier
   as a created view. This happens when someone exported it, took it into
   Archi and the source now carries it. **The source wins**: the created
   view is deleted, the source view takes its place, and the answer reports
   the view as `adopted`. The Browser then says *"this view is now in the
   source"*.
5. **The answer** of the update, and its dry run, report the created views:
   `changes.createdViews: { kept, adopted: [...], affected: [{ view, lost: [...] }] }`.
   The record of changes has one entry per affected view, and the link's
   `lastMessage` names them.

Nothing in these steps writes to the file. Unlinking a model keeps both
kinds as they are. Deleting a model deletes its created views too, and the
Browser's confirmation counts them.

## Export

* **Default: source only.** An exchange file or `.archimate` export holds
  the source views, so a round trip through Archi does not bring created
  views into the source unnoticed.
* **`include=created`** adds them in their own folder, *Views created in
  ArchiMate Tools*, each with the property `ArchiMate Tools origin = created`.
  This is the deliberate way to take a created view into Archi. If the file
  comes back as the source, the view is adopted (step 4 above). The export
  is checked with Archi's command line, which is stricter than the XSD.
* **The snapshot and the offline copy** hold both kinds, marked, read-only
  like everything in the copy.

## Recipes (3.22.0)

A **recipe** is a created view without a drawing. It holds how a generated
diagram is made, as the ArchiMate Browser's links carry it: what the diagram
draws (`d=`) and its filters (`f=`), property options (`p=`), layout options
(`lo=`), nesting (`n=`) and moved elements (`m=`). Opening it draws the
diagram again from the model as it is then, so it follows the model where a
drawn view stays as it was saved.

* **Data:** `views.recipe` (migration 0012), NULL for every other view. A
  recipe has `origin: created` and no nodes or connections.
* **Made** with `POST …/views` or `createView` and `recipe`, not with
  `content` or `basedOn`. A whole link may be given: it is stored as its
  parameters, without `model=` (the recipe belongs to its model), the
  selection and `vn=`. It must draw a generated diagram: `d=v~…` (a stored
  view) is refused, as are a recipe without `d=`, a parameter given twice
  and more than 8000 characters (`422`).
* **Changed** with `PUT …/views/{id}` or `updateView` (`recipe`, and name and
  documentation as for any view). A view that is not a recipe takes no
  recipe, and a recipe no content (`409`).
* **Kept** like any created view: an update from the source keeps it as it
  is (it names items by XMI identifier, so it needs no repointing; what is
  gone is left out when it is drawn). Rename, delete, versions, the history
  and the change events work as for other views.
* **Export:** left out, also with `include=created`; the exchange format has
  no place for a recipe. The snapshot (offline copies) and the SQLite copy
  hold it.
* **The Browser (2.30.0)** saves the generated diagram shown as a recipe
  (*Save as recipe…*), lists recipes in the tree under *Views* (📜, since
  2.31.0; at first under *Recipes*), draws one
  when it is opened, and saves a changed diagram back into the recipe it came
  from. **The MCP server (1.13.0)** lists them with their recipe, and
  `get_view` says that a recipe has no drawing and gives the link that draws
  it; `diagram_image` draws it.
* **Recipe scripts (3.24.0)** make many recipes at once: `POST
  …/recipe-scripts/check` and `…/run`, the language in
  [RECIPE_SCRIPTS.md](RECIPE_SCRIPTS.md). The recipes a script makes carry
  `views.script` and `views.script_key` (migration 0013), by which its next
  run finds and updates them; otherwise they are recipes like any other. The
  Browser (2.33.0) has *Recipe script…* in the model's menu; the MCP server
  (1.15.0) has `check_recipe_script` and `run_recipe_script`.
* **3.25.0:** every run keeps the script's text (`recipe_scripts`, migration
  0014), and any recipe is edited as the script of one diagram (`GET`/`PUT
  …/views/{id}/recipe-script`): *Edit as script…* in the Browser (2.34.0),
  `save_recipe_script` in the MCP server (1.16.0).

## The Browser (BR-25)

* **Telling them apart.**
  * The tree has a section *Created views*, grouped by author, next to the
    source's folders.
  * A created view has its own mark in the tree, the tabs, the palette and
    the search: a view icon with a pencil.
  * Its details say *Created by jnovak on 29 Oct 2026*, or *Copy of view
    'X'* when it is based on a source view. A source view says *From the
    model's source*, with the file name when the model is linked.
* **Save as view…** on a generated diagram or an editable copy.
  * It asks for a name, and optionally documentation.
  * It stores what is drawn: positions after the layout and the user's
    moves, nesting, notes, and the relationships shown.
  * One `POST …/views` with `content`. Then the saved view opens as a stored
    view.
* **Editing a created view.**
  * *Edit layout* turns on dragging and *Tidy*, and adds and removes
    elements: from the basket, from the related elements, and by hiding.
  * *Save* replaces the content (`PUT …/content` with `If-Match`), and
    *Discard* goes back.
  * *Rename*, *Delete* (it asks first), and *Copy*.
  * A `412` says who saved in between and offers to reload.
* **Source views stay read-only.** *Editable copy*, then *Save as view*,
  makes a created view with `basedOn`.
* **Lost concepts.** A created view with `lost` shows a bar: *"The last
  update from the source took out 2 elements: …"*, with *Dismiss*, which
  saves the view without the list.
* **Who sees the actions.** All of this needs an `editor` key. A reader key
  and the offline copy see created views but no writing actions. The
  actions go into the action registry (CM-11), so the menus, the details,
  the keys and the palette offer them alike.

## The MCP server (MCP-28)

* **`propose_view`** (a read tool).
  * It takes the elements, optionally relationships, nesting, and a
    suggested name.
  * It answers a `browserLink` to a generated diagram that offers *Save as
    view* with the name filled in.
  * The answer says that **nothing is stored** until the user saves the
    view in the Browser. The assistant cannot lay a view out or save it.
* **`list_views` and `get_view`.** Both show `origin`, and for a created
  view the author, `basedOn` and `lost`. `list_views` filters by
  `origin`.
* **Write tools, for created views only** (`ALLOW_WRITE` and an `editor`
  key, as D11):
  * `update_view` renames a view and changes its documentation and
    properties.
  * `delete_view` asks first (destructive, as D13 and D14).
  * Both are also in `apply_changes`.
  * A source view is refused with the API's reason, and the tool offers
    `propose_view` instead.
* **Not in MCP-28:** adding or removing elements in a stored view, and
  positions. Those stay with the Browser, according to D12.

## And the write epic later

Created views are the first case of a general pattern: **content created
here, as a layer over a read-only source.** When the write epic comes
(MU-28 and BR-11, writing elements and relationships), the same pieces
carry over:

* an `origin` per item;
* writes allowed on a linked model only to `created` items;
* re-attaching by XMI identifier after an update, `lost` and adoption;
* the source only in a default export, created items on request.

The epic then decides, separately, whether created elements may be shown in
created views. Until then they can't (P3).

## Releases and order

1. **API 3.15.0 (BL-56), done**: migration 0011, `origin`, the rules,
   `content` in create and replace, the update steps, export
   `include=created`, `/changes` view operations.
2. **Browser 2.22.0 (BR-25), done**: the marks and the tree section, *Save as
   view*, *Edit layout*, lost concepts, the actions in the registry.
3. **MCP 1.9.0 (MCP-28), done** (with Browser 2.22.1: the name in a link, `vn=`): `propose_view`, `origin` in the view tools,
   `update_view` and `delete_view`. This needs the Browser's link that
   offers *Save as view*.

## Tests

* **API.**
  * The `409` on source views of every model.
  * Created views written on a linked model.
  * An update keeps created views and re-attaches them to new ids.
  * `lost` for a gone element, a gone relationship and a relationship with
    new ends.
  * Nested nodes moving up.
  * Adoption, and the dry run's report.
  * Export with and without `include=created`, and the round trip back as
    an adoption.
  * The export imported by the local Archi.
  * MariaDB for the migration (on `archimate_scratch`).
* **Browser.** Smoke tests: save a generated diagram, reopen it, the
  positions are kept, edit and save, a `412`, the lost bar, no actions with
  a reader key or in the offline copy.
* **MCP.** `propose_view`'s link, the refused write to a source view, and
  delete asking first.

## Decisions

The recommendation is in bold.

| # | Question | Options |
| --- | --- | --- |
| V1 | Where the layout comes from | **The Browser only** (option 1, decided 2026-10-29) · a layout service in the API · a grid in the MCP server |
| V2 | Source views of a model that is *not* linked | **read-only too** (one rule for every model; an imported model is also a copy of a file that comes again) · writable, as today |
| V3 | Views created through the node endpoints by scripts | **`created`** like any view made through the API · a setting |
| V4 | Where created views are filed | **a section of their own, outside the source's tree**, which an update rebuilds · in the source's folders (lost or misplaced at the next update) · own folders (later, with the write epic) |
| V5 | Who sees a created view | **everyone who can read the model**, with its author shown · only its author (private drafts) · both, a flag per view |
| V6 | Who may change or delete it | **any `editor`** (the record of changes says who) · only its author and `admin` |
| V7 | A concept that an update takes away | **taken out, listed in `lost`, the view kept** · the view marked broken until someone fixes it · the update refused |
| V8 | Export | **source only by default, `include=created` on request** · always both · never created views |
| V9 | A created view that comes back in the source | **adopted: the source wins, the created view is deleted and reported** · both kept |
| V10 | What a created view may show | **the model's elements and relationships, notes, visual groups** · elements and relationships only |
| V11 | Drill-down links (a node that opens another view) in created views | **later** · now, to source and created views. *3.15.0: now*, since refusing them cost more than keeping them: an update re-attaches them by XMI identifier, or lists the view that went in `lost` |
| V12 | The MCP server and stored views | **rename, documentation, delete; content only through `propose_view` and the Browser** · also removing elements from a created view (no positions needed) |
