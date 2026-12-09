# Recipe scripts

*ArchiMate API 3.24.0; editing a recipe and kept scripts 3.25.0; live templates 3.26.0; `{id}` and `{xmi}` 3.27.0; deleting a script's recipes 3.28.0; `only where` with and / or, `none` 3.29.0.*

A **recipe** is a stored diagram that is drawn afresh whenever it is opened:
a created view that holds the link of an ArchiMate Browser diagram instead of
a drawing ([CREATED_VIEWS.md](CREATED_VIEWS.md), *Recipes*). A **recipe
script** makes many recipes at once, in a few readable lines. For example:

```
script "Service reviews"

defaults
  layout readable
  hide Junction

for each BusinessService where @Status = "XY"
  diagram "Service: {name}"
    neighbourhood depth 1
      incoming all
      outgoing Serving, Realization
    colour by @Lifecycle

diagram "ERP landscape"
  neighbourhood of "ERP Core" depth 2
  nesting on
```

This script makes one diagram for each business service whose Status is XY:
the service, every element related to it by an incoming relationship, and the
elements it serves or realizes. It also makes one more diagram around ERP Core.

* **Check** (`POST /api/v2/models/{id}/recipe-scripts/check`) is a dry run.
  It lists every problem with its line, and the recipes the script would make,
  each *new*, *changed* or *unchanged*. Nothing is changed.
* **Run** (`…/recipe-scripts/run`) makes the new recipes and updates the
  changed ones, in one transaction. A script with an error changes nothing.
* **Running it again** updates the recipes it made before rather than making
  them twice, so a script can be kept and run whenever the model changes. A
  service that no longer matches leaves its recipe **obsolete**. Obsolete
  recipes are listed, and deleted only when the run asks (`deleteObsolete`).

## Where to write and run them

* **In the ArchiMate Browser** (2.33.0): *Recipe script…* in the model's
  menu opens an editor with line numbers. *Check* lists the errors (a click
  selects the line) or the recipes, each with *Show*; *Create / update* runs
  the script. The draft is kept in the browser, per model; since 2.34.0 the
  dialog also opens the scripts kept with the model.
* **With Claude** through the ArchiMate MCP server (1.15.0):
  `check_recipe_script` and, with writing on, `run_recipe_script`. Ask for
  the diagrams in your own words ("a diagram for each business service with
  Status XY, with…"); Claude writes the script, checks it, shows what it
  would make and runs it when you agree.
* **Through the API** from any program: the two endpoints above (role reader
  for the check, editor for the run). The script can be kept in a file and
  run whenever the model changes.

## The shape of a script

* One statement per line. What belongs to a statement is indented under it,
  with spaces, the same amount for every line at one level.
* `#` followed by a space starts a comment, as does a line beginning with `#`.
  `#id-…` (no space) names an element by its identifier.
* Keywords are English and their case does not matter: `For Each` is
  `for each`. Element and relationship types are written as in Archi
  (`BusinessService`, `Serving`), in any case. `Junction` stands for both
  `AndJunction` and `OrJunction`.
* Names, values and texts go in quotes: `"ERP Core"`, `"XY"`. Single quotes
  work too; `\"` is a quote inside a quoted text.

A script has, at the top level:

| Statement | |
| --- | --- |
| `script "Name"` | **Required**, once. The name ties the recipes to the script, so that a later run finds them. Two scripts with different names keep to their own recipes |
| `defaults` | Optional, once, before the first diagram. The options indented under it apply to every diagram |
| `diagram "Name"` | One diagram. Under it: what it shows (exactly one line) and its options |
| `for each <selection>` | One diagram for each element the selection matches. Under it: one or more `diagram` blocks |

## What a diagram shows

Exactly one of these lines under `diagram`:

| Line | Draws | Notes |
| --- | --- | --- |
| `neighbourhood [of <elements>] [depth 0–3] [incoming \| outgoing \| both]` | The elements within *depth* steps, and the relationships among them | Depth 1 and both directions by default; depth 0 draws only the elements and what connects them |
| `neighbourhood …` with lines `incoming all \| none \| <types>` and `outgoing all \| none \| <types>` under it | Only the relationship types listed are followed in that direction, at every step; only the directions listed are followed; `none` (3.29.0) says so for a side that is not walked | Every relationship among the elements reached is drawn. Needs the Browser 2.33.0 |
| `impact [of <elements>] [depth 1–10] [via <types>]` | What a change of them affects | Depth 5 and the Browser's default relationship types by default |
| `dependencies [of <elements>] [depth 1–10] [via <types>]` | What they depend on | As `impact` |
| `elements <elements>` | These elements and the relationships among them | |
| `paths [from <element>] to <element>` | The shortest paths between two elements | |
| `all <ElementType>` | Every element of a type | |
| `layer <layer>` | Every element of a layer: `strategy`, `business`, `application`, `technology`, `physical`, `motivation`, `implementation`, `other` | |
| `folder "<path>"` | The elements filed in a folder and below it | The path from the top, `/` between folders: `"Application/ERP domain"`; or `#identifier` |
| `relationships <RelationshipType>` | The ends of every relationship of a type | |
| `whole model` | Every element | |

**Inside `for each`** a diagram is about the current element: `neighbourhood`,
`impact`, `dependencies` and `paths` without `of`/`from` start from it, and
`it` names it in a list (`elements it, "Customer DB"`). Outside `for each`,
`of` and `from` are required.

**Elements** are named by:

* `"ERP Core"`: by name. A name that several elements share is refused, and
  the error lists them.
* `ApplicationComponent "ERP Core"`: by type and name, to tell them apart.
* `#id-4f2a…`: by the identifier in the model file.
* `it`: the current element of `for each`.
* `all <selection>`, alone: every element the selection matches, in one
  diagram. `neighbourhood of all BusinessService where @Status = "XY"` draws one
  diagram around all of them. The list is the one when the script ran; run it
  again to bring it up to date.

Several are separated by commas: `of "ERP", "CRM"`.

## Selections

```
for each <what> [in folder "<path>"] [in layer <layer>] [where <condition>] [max <n>]
```

* **What:** `element` (any type), or one or more types: `BusinessService`,
  `BusinessService, ApplicationService`, `Junction`.
* **Conditions:**

  | Condition | Is true for an element |
  | --- | --- |
  | `@Owner` | that has the property (any value) |
  | `not @Owner` | that does not have it |
  | `@Owner = "Sales"` | with that value |
  | `@Owner != "Sales"` | without that value; elements without the property count |
  | `@Owner contains "Sal"` | whose value contains the text |
  | `name = "…"`, `name != "…"`, `name contains "…"` | by its name |
  | `type = Node`, `type != Node` | by its type |
  | `in folder "<path>"`, `in layer <layer>` | filed in the folder (or below), of the layer |

  Comparisons ignore case. A property with several values (languages)
  matches if any value does. Conditions combine with `and`, `or`, `not` and
  brackets: `where (@Owner = "Sales" or @Owner = "Marketing") and not @Retired`.
  Property names must exist in the model; a misspelt one is an error that
  suggests the right one.
* **The limit:** a `for each` that matches more than **50** elements is an
  error, so that a mistaken condition does not make hundreds of recipes. Write
  `max 300` at its end when that is what you want (at most 1000). A script makes
  at most 1000 recipes.
* The elements are taken in the order of their names.
* **In the search** (3.30.0): the search takes a selection as `select`
  (without `max`), and the Browser's search box does when the text starts
  like one: an element type, `element`, `where`, `in folder`, `in layer`, or
  a condition such as `name contains "Pay"`. There it may start with the
  condition, `where` being implied.

## Options

Under `diagram`, or under `defaults` for every diagram. The defaults come
first, then the diagram's own options, in their order. A later option of the
same kind replaces an earlier one; `hide` adds to what is hidden.

| Option | Example | |
| --- | --- | --- |
| `hide <items>` | `hide Junction, Location, Association, layer motivation` | Element types, relationship types and layers left out of the diagram |
| `hide <RelType\|any> from <Type\|any\|relationship> to <Type\|any\|relationship>` | `hide Flow from Node to Node` | A rule: relationships of a type between elements of these types |
| `show only <items>` | `show only ApplicationComponent, ApplicationService, Serving` | Only these element types (and/or relationship types) |
| `viewpoint "<name>"` | `viewpoint "Application Cooperation"` | The Browser's viewpoint filters |
| `only where <conditions on properties>` | `only where @Status = "Live" and @Owner or not @Cost` | The Browser's property filter: `@P`, `not @P`, `= "…"`, `!= "…"`, `contains "…"`, joined by `and` and `or` (3.29.0; `and` binds tighter, no brackets) |
| `label @Property` | `label @Owner` | The property's value shown in each box |
| `colour by @Property` (`color by`) | `colour by @Lifecycle` | Boxes coloured by the property's value |
| `language <code>` | `language cs` | The language of names and values, where the model has several |
| `nesting off \| on \| on with assignment \| groupings \| groupings with assignment` | `nesting on` | Composition and Aggregation (and Assignment) drawn as boxes in boxes; `groupings`: only Groupings contain others. Off by default |
| `layout compact \| balanced \| readable` | `layout readable` | The Browser's layout presets; balanced by default |
| `lines orthogonal \| polyline \| splines` | `lines splines` | |
| `bundle on \| off` | `bundle off` | Lines bundled at busy elements |
| `spacing 0.4–2.5`, `effort 1–50` | `spacing 1.2` | Fine-tuning the layout |
| `documentation "…"` | `documentation "Made for the {@Owner} review"` | The recipe's documentation (a diagram only) |

## Names and templates

The name of a diagram, and its documentation, may hold placeholders, which
`for each` fills for each element:

| Placeholder | |
| --- | --- |
| `{name}` | The element's name (its type in brackets when it has none) |
| `{type}` | Its type, in words: *Business Service* |
| `{id}` | Its id in the API, e.g. `4711` (3.27.0) |
| `{xmi}` | Its XMI identifier, the one in the model file, e.g. `id-4f2a…`; also written `{xmi identifier}`, `{xmiIdentifier}` or `{identifier}` (3.27.0) |
| `{@Owner}`, `{@'Go live'}` | A property's value (values joined by commas). Empty when the element has none, with a warning. A name with spaces goes in single quotes, since the whole name is in double quotes |
| `{@Owner or 'n/a'}`, `{@Owner or n/a}` | The text after `or` when the element has no value |
| `{{`, `}}` | A brace |

The check warns when two recipes would get the same name, or a new one the
name of a view the script did not make.

## Running a script again

Each recipe a script makes remembers the script's name and which of its
diagrams it is: the name template as written, and for `for each` the element.
The API answers them as `script` and `scriptKey` of the view. A later run of a
script with the same name compares:

* **unchanged**: the same name, documentation and recipe;
* **changed**: a different name (the element was renamed), documentation or
  recipe (an option changed). It is updated in place, so links to it keep
  working;
* **new**: a diagram, or an element, that the last run did not have;
* **obsolete**: made by an earlier run and not by this one, because the element
  no longer matches, was deleted, or the name template was rewritten. It is
  kept unless the run says `deleteObsolete`.

Changing the name template therefore replaces the recipes (new ones and
obsolete ones) rather than renaming them. A recipe renamed or changed by hand
is set back by the next run.

Obsolete means every recipe that carries the script's name and that this run
does not make, whichever earlier run made it.

### Deleting a script's recipes (3.28.0)

A script that made the wrong diagrams is cleaned up at once: `POST
/api/v2/models/{id}/recipe-scripts/delete-recipes` with `{"script": "<its
name>"}` deletes every recipe the script made. A recipe detached from the
script (by saving it as a single recipe with `detach`) is no longer its own
and stays. The kept text stays too, unless `forget: true`. The answer lists
what was deleted. In the Browser: *Delete its diagrams…* in the script dialog
and in the menu of a recipe made by a script; for Claude: the MCP server's
`delete_script_recipes`.

## Kept scripts (3.25.0)

Every run keeps the script's text with the model, under the script's name;
a run that changes no recipe keeps it too. So a script written in one place
(the Browser, Claude, a program) is opened, changed and run again in
another.

* `GET /api/v2/models/{id}/recipe-scripts` lists the scripts: name, how many
  recipes it made, whether its text is kept, who ran it last and when. A
  script that last ran before 3.25.0 has recipes but no kept text.
* `GET …/recipe-scripts/{scriptId}` gives the text; `DELETE` forgets it. The
  recipes stay, and the next run keeps the text again.

The Browser lists them in its script dialog (*Open a kept script…*); the MCP
server's `recipe_scripts` gives them to Claude.

## Live templates (3.26.0)

A script can also be kept **without running it**, as a *live template*. It
makes no views. Its diagrams are worked out from the model as it is whenever
they are asked for, so they are always up to date: a new element that matches
the `for each` appears without a run, one that no longer matches is gone.

* `POST /api/v2/models/{id}/recipe-scripts` with `{"script": "…", "live":
  true}` keeps it (checked first; errors answer 422, `SCRIPT_ERRORS`).
  `live: false` keeps a script to run later instead.
* `GET …/recipe-scripts/{scriptId}/recipes` gives its diagrams now: name,
  recipe, and for `for each` the element. If the model no longer fits the
  script (an element it names was renamed or deleted), the answer has
  `ok: false` and the errors; fix the script and keep it again.
* A live template may not share its name with a script that made recipes:
  it would show their diagrams twice (409, `SCRIPT_HAS_RECIPES`). Running a
  live template makes its recipes, and from then on it is an ordinary script.

Stored recipes or a live template? A recipe is a view of its own: it can be
renamed, documented, edited as a script, shared by its link, and it stays as
it was made until the script runs again. A live template is lighter and never
stale, but its diagrams exist only while it is open.

In the Browser, *Keep as live template* in the script dialog; the template is
listed under *Views* in the model tree (🔁), and opening it lists its
diagrams. With Claude, `keep_recipe_script`; `recipe_images` saves an image of
each of its diagrams.

## Editing a recipe (3.25.0)

Any recipe, also one saved by hand in the Browser, can be edited as the script
of **one diagram**: a `diagram` block alone, without `script` and `for each`.

```
diagram "ERP landscape"
  neighbourhood of "ERP" depth 2
    incoming all
    outgoing Serving, Realization
  hide Junction
  layout readable
  documentation "For the architecture board"
```

* `GET /api/v2/models/{id}/views/{viewId}/recipe-script` writes the recipe
  as such a script. Compiling it gives the same recipe (`sameRecipe`).
  Elements are named by name where the name is unique, by type and name, or
  else by identifier.
* `POST …/recipe-script/check` says what saving it would change: the name,
  the documentation, what it draws. `PUT …/recipe-script` saves it; the view
  keeps its id, so links to it keep working.
* **What a script cannot say** is listed in `gaps`, and saving leaves it
  out: positions moved by hand, notes copied into the diagram, the layering
  and placement chosen in the Browser's Layout panel. An explore diagram
  (elements added by hand, relationships hidden one by one) cannot be written
  as a script at all.
* **Documentation** of one line is the `documentation` line. One of several
  lines stays out of the script and is kept as it is
  (`documentationInScript` false; send `keepDocumentation: true`).
* **A recipe made by a script** is changed in its script: the next run would
  set back a change made to the recipe alone. The GET names the script, its
  kept text and the line of the diagram (`madeBy`); a save answers 409, code
  `MADE_BY_SCRIPT`. With `detach: true` it is saved all the same and taken
  from the script, whose runs then leave it alone.

In the Browser: *Edit as script…* on a recipe (2.34.0). With Claude:
`get_view` gives a recipe's script, `check_recipe_script` with `view` checks
a changed one, and `save_recipe_script` saves it (MCP server 1.16.0).

## Errors

The check reports every problem it finds, each with its line (and column where
it helps), and suggests the nearest right word:

```
line 2: Unknown element type BusinesService (did you mean BusinessService?).
line 4: Unknown line neighbourhod in a diagram (did you mean neighbourhood?); …
line 6: The model has no element "Kafkaa" (did you mean Kafka?).
line 6: "ERP" matches 2 elements: ApplicationComponent "ERP" (app-erp), Node "ERP" (node-erp). Write the type
        before the name (ApplicationComponent "…") or the identifier (#…).
line 9: 'for each' matches 214 elements, more than 50; write 'max 214' at its end if that is right.
```

`…/run` with such a script answers 422, code `SCRIPT_ERRORS`, with the same
report in `details`.

## The recipes it writes

Each diagram becomes the parameters of a Browser link, as the Browser itself
writes them (`d=`, `f=`, `p=`, `lo=`, `n=`; see the Browser's README, *Basket
and shareable diagram links*). Elements are named by their identifiers, so the
recipes survive a replace of the model. For example:

```
d=nb~1~id-svc-12~b~~Serving.Realization&f=xe:AndJunction.OrJunction&lo=s1.6_t20_la_pa_ro_h1&n=0
```
