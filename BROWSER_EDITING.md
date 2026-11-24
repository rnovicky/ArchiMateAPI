# Editing in the ArchiMate Browser

Design of 2026-10-29 for the Browser's BR-11 (the multi-user epic's MU-28),
with what the API needs for it (BL-57, BL-58). **Status: decided on
2026-10-29**: the recommendations (in bold at the end, E1 to E14) were
taken. **Done:** the API's part (BL-57, BL-58) in 3.16.0; the Browser's three steps in 2.23.0 (change), 2.24.0 (create, with the palette of E15) and 2.25.0 (remove, folders); the MCP server's part in 1.10.0.

[Why](#why) · [Where it stands](#where-it-stands) · [Who is the master of a model](#who-is-the-master-of-a-model) ·
[What can be edited](#what-can-be-edited-and-in-which-order) · [How it looks](#how-it-looks) ·
[Rules](#rules-every-edit-follows) · [The API](#the-api) · [Not in this](#not-in-this) ·
[Releases](#releases) · [Tests](#tests) · [Decisions](#decisions)

## Why

So far the Browser changes a model in four places only: import, delete,
linked files, and created views (2.22.0). Everything else (a typo in a name,
missing documentation, a property, a relationship nobody modelled) needs
Archi and a new export, or an assistant with the MCP server. BR-11 lets an
editor make those changes where they see them.

Created views took the hard questions apart: a source that stays the
master, one-way sync, and the first writes with `If-Match`, the record of
changes and the change bar. Editing elements and relationships asks those
questions again, in a harder form. A created view is new and belongs to the
API; an element of an imported file also belongs to the file it came from.

## Where it stands

* **The API takes every edit already.** It offers create, update and delete
  for elements, relationships, properties and folders. `/changes` applies
  many of them in one transaction. Item versions and `If-Match` refuse a
  stale write (412, with who changed what). Every change goes into the
  record of changes (who, when, the client). `RELATIONSHIP_RULES` and
  `GET /metamodel/relationships` say which relationships ArchiMate allows.
* **Linked models are read-only**, apart from created views. An update from
  the file would undo every edit.
* **An imported model that is not linked** can be edited through the API
  today: the MCP server does it. But a later *replace* from a file
  overwrites those edits without a word, unless the caller sends
  `expectedRevision`. Nothing says how many edits it would undo, nor which.
* **The Browser** knows what a key may do (`/auth/me`). It refuses stale
  writes (MU-8). It shows a model's history (MU-17) and notices changes by
  others (MU-13). The action registry (CM-11) puts one action into the
  menus, the details, the keys and the palette.

## Who is the master of a model

Editing needs one answer to *where does the truth of this model live?*
Otherwise an edit made here and a file exported from Archi overwrite each
other in turn. The proposal is that every model has one master:

| | File-mastered | API-mastered |
| --- | --- | --- |
| What it is | linked to a file on the server (`model_links`) | made in the API (`POST /models`, the MCP's `create_model`), or imported once and since kept here |
| Truth | the file; an update from it replaces the model | the API's database |
| Edits of elements, relationships, properties, folders | **none** (409, as today) | yes, with an editor key |
| Created views | yes (BL-56) | yes, though here there is no difference to a source view once the model is edited (E11) |
| Replace from a file | the link's update | **only as an explicit overwrite** that says what it would undo (BL-57) |
| How the Browser says it | "Linked to *Shop.archimate*, read-only: edit it in Archi" | "Edited here: this is the master copy" |

* **One-way stays one-way.** A file-mastered model goes file → API. An
  API-mastered model is edited here, and goes to a file only by an export
  someone starts. Nothing syncs on its own, and nothing writes into the
  linked file.
* **Choosing is one step and can be undone the other way.** *Link to
  file…* makes a model file-mastered, as today. *Unlink* makes it
  API-mastered: the model as it is becomes the master, and later updates
  from the file stop. Both are admin actions and already exist.
* **Imported but never edited** is API-mastered too, with nothing to lose.
  The difference only shows when a replace comes (BL-57).
* **Rejected: an overlay of edited elements on a linked model**, like the
  created views. Created views are new; edits of items the file also
  changes would conflict on every update ("renamed here, retyped there") and
  need merge rules nobody can foresee. Keeping a file-mastered model
  read-only is simpler and honest. E2 keeps the option open for later,
  limited to *new* elements and relationships.

## What can be edited, and in which order

Three steps, each a release of its own:

1. **Change what is there** (Browser 2.23.0): an element's or a
   relationship's name, documentation and type; its properties (add,
   change, remove a value); a relationship's attributes (access type,
   influence, directed). Every other client sees the same item.
2. **Create** (2.24.0):
   * a new element, from the diagram (*New element here…* in a generated
     diagram's menu, or from a type in the tree), filed in the folder of its
     layer;
   * a new relationship between two elements: *Connect to…* on one element,
     then the other, choosing among the types ArchiMate allows;
   * the new items appear in the diagram where they were made;
   * a **palette** beside the diagram (E15, added 2026-10-29): see
     [The palette](#the-palette-e15).
3. **Remove and reorganise** (2.25.0): delete an element or a relationship,
   asking first and listing what goes with it (its relationships, the views
   it is shown in); file an item in a folder, rename, move and delete
   folders.

## How it looks

* **Edit mode**, a switch in the top bar: ✎ *Edit*. It is off by default and
  remembered per browser tab, so that someone who only reads with an
  editor's key changes nothing by a stray click. Only a key that may write,
  on an API-mastered model, online and with API 3.16.0 or later, sees it.
  A file-mastered model shows instead why it is read-only.
* **In the details** (edit mode on), the name, documentation, type and
  attributes become a form with *Save* and *Cancel*. The properties table
  gets an add row and a remove button per value. One *Save* is one request
  (`/changes` when it holds several operations), checked with the version
  the form was opened with.
* **In the diagram**, the menus of elements and of the background get the
  creating and removing actions of steps 2 and 3. They are actions of the
  registry, so the palette (Ctrl+K) offers them too.
* **The palette** (step 2, E15): a strip beside the diagram while editing,
  described below.
* **After a save**, the store updates the item, the tree and the open
  diagrams redraw it, and the page's own change is not reported as a change
  by someone else (as for created views). The details' *History* shows it
  at once.
* **Someone saved in between** (412): the form stays open with your text.
  It shows what they changed, who and when, and offers *Take theirs* (load
  their version) or *Save mine anyway* (send again with their version as
  If-Match). Nothing is overwritten unasked.

## The palette (E15)

Added on 2026-10-29 at the user's request, for step 2 (Browser 2.24.0).

* **Where:** a narrow strip at the left of the diagram, shown only while
  ✎ Edit is on, on a generated diagram, including a created view being
  edited. Never on a view of the source, which is not changed, and never
  in an offline copy.
* **Its icons:** the ArchiMate sprites the Browser already has
  (`img/sprites`, from Archi's set through PlantUML's stdlib). All 62
  element types and all 11 relationship types have one, the same icons the
  tree and the diagrams show. The name is in the tooltip.
* **Elements:** grouped by layer, each layer can be folded, and a filter
  field takes a few letters of a type. Drag a type onto the diagram, or
  click it and then click a place in the diagram. The name is asked for
  there. The element is created (and filed in its layer's folder, E12),
  drawn where it was dropped, and selected. An element with the same type
  and name is named first, and creating it anyway is allowed (E10).
* **Relationships:** the 11 relationship types.
  * *Connect* first, the type then: click the source element, then the
    target. The palette then offers only the types ArchiMate allows
    between the two (asked of the API, as the edit form does).
  * The type first: choose a relationship type, then click its source
    and its target. A pair it may not join is refused with the types that
    would do.
  * Esc ends either.
* **The menus stay:** *New element here…* in the background's menu and
  *Connect to…* in an element's menu do the same without the mouse, and
  the Ctrl+K palette offers them (the action registry).

## Rules every edit follows

* **The API decides.** The Browser offers only what the key may do and only
  the relationship types ArchiMate allows (`/metamodel/relationships`). The
  API checks again; its refusal is shown as it is, and a `lenient` warning
  as a warning.
* **A likely duplicate is a warning, never a refusal.** A new element with
  the type and name of an existing one names the existing one and still
  allows creating it (as the MCP server does, D19).
* **Every edit is recorded** by the API with the user and the client
  ("ArchiMate Browser 2.23.0"). There is no undo button. The history says
  what was before, and the first step offers to copy it back into the form
  (E9).
* **Deleting asks first**, names what goes with it and cannot be undone
  (step 3).
* **Never in an offline copy**, and never with a reader key.

## The API

* **BL-57: what a replace would undo.** A replace of an API-mastered model
  that was edited since its import (the record of changes has entries after
  the import's) is refused with 409. The answer lists those changes (how
  many, by whom, the last ones), unless the caller says
  `overwriteChanges=true`. The dry run reports the same, so the Browser's
  replace dialog can show "this undoes 14 changes by jnovak and the MCP
  server". The link's update is not concerned: a linked model has no edits.
* **BL-58: the master of a model, answered.** `GET /models/{id}` and the
  model list answer `master: "file" | "api"`, and for an API-mastered model
  `editedSinceImport` (the number of changes since the last import or
  replace). The Browser shows it and the MCP server can say it, without
  each client working it out from the link and the record.
* Version 3.16.0. Nothing else is needed: the endpoints for editing exist.

## Not in this

* **Created elements and relationships on a file-mastered model** (an
  overlay, like the created views). Later, if real use asks for it (E2).
* **Editing a source view's layout.** Source views stay as their file has
  them; a copy is a created view (BL-56). In an API-mastered model the
  difference between a source view and a created view may be dropped later
  (E11).
* **Undo** beyond copying a previous value back (MU-18).
* **Several people editing the same form at once**, live. Stale writes are
  refused (412); live co-editing is not planned.

## Releases

| Release | What |
| --- | --- |
| API 3.16.0 | BL-57 (what a replace undoes), BL-58 (`master`, `editedSinceImport`) |
| Browser 2.23.0 | Edit mode; names, documentation, types, attributes and properties of elements and relationships; the 412 form; the master shown in the model's details and the replace dialog |
| Browser 2.24.0 | New elements and relationships from the diagram and the tree |
| Browser 2.25.0 | Delete (asking first), folders |
| MCP 1.10.0 | `master` and `editedSinceImport` in `model_overview` and `list_models`; the write tools explain a refusal on a file-mastered model |

## Tests

* **API:**
  * a replace of an edited model is refused and lists the changes;
  * with `overwriteChanges` it goes ahead;
  * a model never edited is replaced as before;
  * `master` and `editedSinceImport` for created, imported, edited, linked
    and unlinked models;
  * MariaDB on the scratch database.
* **Browser smoke tests:**
  * the switch only for an editor, on an API-mastered model, never offline;
  * a name, documentation and properties saved, and seen in the tree, the
    diagram and the history;
  * a 412 with both choices;
  * a file-mastered model says why it is read-only;
  * steps 2 and 3 as they come.

## Decisions

The recommendation is in bold.

| # | Question | Options |
| --- | --- | --- |
| E1 | Which models can be edited | **API-mastered only; a file-mastered (linked) model stays read-only** · every model, edits lost at the next update · also linked models, with an overlay |
| E2 | Created elements and relationships on a linked model (an overlay like the created views) | **not now; decided again if real use asks for it** · now, with BR-11 |
| E3 | A replace of an edited API-mastered model | **refused unless the caller says overwrite, with what it would undo (BL-57)** · warned only · refused always |
| E4 | Order | **change what is there (2.23.0), create (2.24.0), remove and folders (2.25.0)** · all in one release · create first |
| E5 | How editing is switched on | **an Edit switch in the top bar, off by default, per browser tab** · always on for editors · per item ("Edit" button in the details) |
| E6 | Where things are edited | **the details (forms) and the diagram's menus; the palette via the registry** · also inline in the tree · details only |
| E7 | When a change is sent | **Save and Cancel per form, one request (or one `/changes` call) per save** · every field when it loses the focus · a page-wide "Save all" |
| E8 | Someone saved in between (412) | **show their change, offer *Take theirs* or *Save mine anyway*** · refuse and reload · the last write wins |
| E9 | Undo | **none; the history shows the before, and the form can copy it back** · undo of one's own last change (MU-18) · none |
| E10 | A likely duplicate when creating | **a warning that names it, creating allowed** · refused · no check |
| E11 | Source and created views in an API-mastered model | **kept apart as today (BL-56)** · all views of an edited model become editable in the Browser like created ones |
| E12 | Where new elements go in the folders | **the folder of their layer, as the MCP server does (D17); can be moved in step 3** · no folder · always ask |
| E13 | Element types in the type field | **every type of the element's layer, others behind "more"; a change that would make relationships not allowed shows the API's warning before saving** · any type freely · type not editable in step 1 |
| E15 | A palette for creating (added 2026-10-29) | **a strip beside the diagram while editing, with the sprites the Browser has; elements by drag or click-then-click; relationships by connecting two elements (then the allowed types) or by a type first** · menus only |
| E14 | Which version the switch needs | **API 3.16.0 (BL-57, BL-58), so that a replace cannot undo edits unnoticed** · any API with item versions (3.12.0) |
