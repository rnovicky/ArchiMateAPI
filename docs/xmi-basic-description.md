# ArchiMate 3 XMI Exchange Format — Basic Description

This document describes the structure of the ArchiMate 3 model exchange format as defined by The Open Group, based on analysis of five example files: `Basic_Model.xml`, `Basic_Model_Properties.xml`, `Basic_Model_Organization.xml`, `Basic_Model_Metadata.xml`, and `Basic_Model_View.xml`.

---

## 1. Root Element — `<model>`

Every file has a single root element `<model>` with the following fixed attributes:

```xml
<model xmlns="http://www.opengroup.org/xsd/archimate/3.0/"
    xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
    xsi:schemaLocation="http://www.opengroup.org/xsd/archimate/3.0/ http://www.opengroup.org/xsd/archimate/3.1/archimate3_Model.xsd"
    identifier="model-1"
    version="1.0">
```

| Attribute | Purpose |
| --- | --- |
| `xmlns` | Default namespace — always `http://www.opengroup.org/xsd/archimate/3.0/` |
| `xmlns:xsi` | XML Schema Instance namespace — required for `xsi:type` and `xsi:schemaLocation` |
| `xsi:schemaLocation` | Points to the validating XSD (see below) |
| `identifier` | Unique string ID for this model (e.g. `"model-1"`) |
| `version` | Model version string (e.g. `"1.0"`) |

### 1.1 Schema Location Variants

`xsi:schemaLocation` points to whichever XSD is sufficient to validate the file's content — since each Open Group schema `<xs:include>`s the ones below it in the stack, the choice of schema is driven by the most advanced feature the file uses:

| File uses | Points to | Reason |
| --- | --- | --- |
| Elements, relationships, organizations, properties only | `archimate3_Model.xsd` | Base schema; no diagrams |
| `<views>` / `<view>` diagrams | `archimate3_Diagram.xsd` | Includes `archimate3_View.xsd`, which itself includes `archimate3_Model.xsd` |

A file with `<metadata>` adds a **second** namespace/schema pair to `xsi:schemaLocation` for whichever external metadata vocabulary is used (see §6):

```xml
<model xmlns="http://www.opengroup.org/xsd/archimate/3.0/"
    xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
    xmlns:dc="http://purl.org/dc/elements/1.1/"
    xsi:schemaLocation="http://www.opengroup.org/xsd/archimate/3.0/ http://www.opengroup.org/xsd/archimate/3.1/archimate3_Model.xsd
    http://purl.org/dc/elements/1.1/ http://dublincore.org/schemas/xmls/qdc/2008/02/11/dc.xsd"
    identifier="model-1"
    version="1.0">
```

`xsi:schemaLocation` is a whitespace-separated list of `namespace location` pairs, repeated for each extra namespace in use.

### 1.2 Model Name & Documentation

Directly inside `<model>`, before any structural sections:

```xml
<name xml:lang="en">Basic Model</name>
<documentation xml:lang="en">Human-readable description of the model</documentation>
```

- Both `<name>` and `<documentation>` support the `xml:lang` attribute for multi-language content.
- `<documentation>` is optional; `<name>` should always be present.

---

## 2. Elements — `<elements>`

The `<elements>` section is a flat list of all ArchiMate elements in the model.

```xml
<elements>
    <element identifier="ba1" xsi:type="BusinessActor">
        <name xml:lang="en">A Business Actor</name>
    </element>
    <element identifier="br1" xsi:type="BusinessRole">
        <name xml:lang="en">A Business Role</name>
    </element>
</elements>
```

### `<element>` attributes

| Attribute | Purpose |
| --- | --- |
| `identifier` | Unique ID within the model; used as a reference target by other sections |
| `xsi:type` | ArchiMate element type (see §2.1) |

### `<element>` children

| Child element | Required | Purpose |
| --- | --- | --- |
| `<name>` | Yes\* | Display name; supports `xml:lang` |
| `<documentation>` | No | Free-text description; supports `xml:lang` |
| `<properties>` | No | Element-level custom properties (see §5) |

\* All standard Business/Application/Technology/Physical/Motivation/Strategy/Implementation & Migration element types require at least one `<name>` (they extend the XSD's `RealElementType`, which forces `NameGroup minOccurs="1"`). The four exceptions are `Grouping`, `Location` (composites) and `AndJunction`, `OrJunction` (relationship connectors) — these extend `ElementType`/`CompositeType`/`RelationshipConnectorType` directly, where `<name>` remains optional (`minOccurs="0"`, inherited from `ReferenceableType`). See the footnote in Appendix A.

### 2.1 Element Types (`xsi:type`)

The `xsi:type` attribute identifies the ArchiMate element type. All standard ArchiMate 3 concept names are valid. Examples from the files:

| `xsi:type` value | ArchiMate layer | Aspect |
| --- | --- | --- |
| `BusinessActor` | Business | Active Structure |
| `BusinessRole` | Business | Active Structure |

Other valid types include elements from all six ArchiMate layers (Motivation, Strategy, Business, Application, Technology, Implementation & Migration) and all three aspects (Active Structure, Behavior, Passive Structure), such as `ApplicationComponent`, `BusinessProcess`, `DataObject`, `Node`, `WorkPackage`, etc.

---

## 3. Relationships — `<relationships>`

The `<relationships>` section is a flat list of all ArchiMate relationships in the model.

```xml
<relationships>
    <relationship identifier="relation-1" source="ba1" target="br1" xsi:type="Assignment">
        <name xml:lang="en">Assignment Relationship</name>
    </relationship>
</relationships>
```

### `<relationship>` attributes

| Attribute | Purpose |
| --- | --- |
| `identifier` | Unique ID within the model |
| `source` | `identifier` of the source concept |
| `target` | `identifier` of the target concept |
| `xsi:type` | ArchiMate relationship type (see §3.1) |

**`source`/`target` may reference another relationship, not just an
element.** `RelationshipType` declares `source`/`target` as plain `xs:IDREF`
(see `archimate3_Model.xsd`, `RelationshipType`), unconstrained to any
particular concept kind — and both `ElementType` and `RelationshipType`
derive their `identifier` from the same `xs:ID`-typed `ReferenceableType`
base, so a `source`/`target` value may legally resolve to either. This is
used, for example, to attach a derived relationship (e.g. `Association`,
`Influence`) to another relationship rather than to one of its endpoint
elements directly:

```xml
<relationships>
    <relationship identifier="base-rel" source="app1" target="app2" xsi:type="Serving"/>
    <relationship identifier="derived-rel" source="base-rel" target="req1" xsi:type="Association"/>
</relationships>
```

Here `derived-rel`'s `source` is `base-rel` — another relationship — not an
element identifier.

### `<relationship>` children

| Child element | Required | Purpose |
| --- | --- | --- |
| `<name>` | No | Display name; supports `xml:lang` |
| `<documentation>` | No | Free-text description; supports `xml:lang` |
| `<properties>` | No | Relationship-level custom properties (see §5) |

Unlike elements, `<name>` is optional on **every** relationship type, with no exceptions: `RelationshipType` extends `ConceptType` → `ReferenceableType` directly, without the name-requiring `RealElementType` restriction that most concrete element types use (see §2).

### 3.1 Relationship Types (`xsi:type`)

All 11 standard ArchiMate relationship types are valid values:

| Type | Typical use |
| --- | --- |
| `Assignment` | Links an actor/role to behavior or role to actor |
| `Realization` | Logical concept realized by a more concrete one |
| `Serving` | Element provides a service to another |
| `Composition` | Whole–part; part cannot exist without whole |
| `Aggregation` | Whole–part; part can exist independently |
| `Association` | Generic, undirected or directed link |
| `Triggering` | Causal/temporal ordering between behaviors |
| `Flow` | Transfer of information/resources between behaviors |
| `Access` | Element accesses a passive structure element |
| `Influence` | Motivation-layer soft relationship |
| `Specialization` | Subtype of a concept |

---

## 4. Organizations — `<organizations>`

The optional `<organizations>` section provides a hierarchical folder structure (navigation tree) over the elements and relationships. It does **not** change the semantics of the model — it is purely organizational.

```xml
<organizations>
    <item identifier="folder1">
        <label xml:lang="en">Business Layer</label>
        <item identifierRef="ba1"/>
        <item identifierRef="br1"/>
    </item>
    <item identifier="folder2">
        <label>Relations</label>
        <item identifierRef="relation-1"/>
    </item>
</organizations>
```

### `<item>` — folder node

A folder has its own `identifier` and contains a `<label>` plus child `<item>` elements.

| Attribute | Purpose |
| --- | --- |
| `identifier` | Unique ID for the folder itself |

| Child element | Purpose |
| --- | --- |
| `<label>` | Display name of the folder; supports `xml:lang` (note: uses `label`, not `name`) |
| `<documentation>` | Free-text description of the folder; supports `xml:lang` |
| `<item identifierRef="...">` | Reference to an element, relationship or view (leaf node) |
| `<item identifier="...">` | Nested sub-folder |

### `<item>` — leaf node (reference)

A leaf `<item>` uses `identifierRef` to point to an existing element, relationship or view by its `identifier`. Tools such as Archi file every view in a folder this way.

| Attribute | Purpose |
| --- | --- |
| `identifierRef` | References the `identifier` of an element, relationship, or view defined elsewhere |

Folders can be nested to any depth. A single element or relationship may appear in multiple folders.

> **Note:** `<organizations>` itself may occur **more than once** directly inside `<model>` (`maxOccurs="unbounded"`) — a file may declare several independent top-level organization forests side by side. All sample files use only one `<organizations>` block, but a conforming importer should not assume there is at most one.

---

## 5. Properties — `<properties>` and `<propertyDefinitions>`

Custom key-value metadata can be attached to the model itself and to individual elements and relationships. Property definitions are declared once and referenced by value entries.

### 5.1 Property Definitions — `<propertyDefinitions>`

Declared at the bottom of `<model>` (after all other sections):

```xml
<propertyDefinitions>
    <propertyDefinition identifier="propdef-1" type="number">
        <name>Cost</name>
    </propertyDefinition>
    <propertyDefinition identifier="propdef-2" type="string">
        <name>User Property</name>
    </propertyDefinition>
</propertyDefinitions>
```

| Attribute | Purpose |
| --- | --- |
| `identifier` | Unique ID referenced by `<property>` entries |
| `type` | Data type of the property value — `"string"` or `"number"` |

The `<name>` child holds the human-readable property name. `xml:lang` is optional here.

### 5.2 Property Values — `<properties>`

A `<properties>` block containing one or more `<property>` entries may appear:

- At **model level** (directly inside `<model>`, before `<elements>`)
- Inside any **`<element>`**
- Inside any **`<relationship>`**

```xml
<properties>
    <property propertyDefinitionRef="propdef-1">
        <value>4000</value>
    </property>
</properties>
```

| Attribute | Purpose |
| --- | --- |
| `propertyDefinitionRef` | References the `identifier` of a `<propertyDefinition>` |

The `<value>` child holds the string or number value for this instance.

> **Important — multi-value / multi-language properties:** In the XSD, `<property>` may contain **more than one** `<value>` child (`maxOccurs="unbounded"`), and each `<value>` is a `LangStringType`, so it independently supports `xml:lang`. This means a single `<property>` instance can legally carry several values — most commonly the same property translated into multiple languages, but a genuinely multi-valued property is also valid:
>
> ```xml
> <property propertyDefinitionRef="propdef-2">
>     <value xml:lang="en">Approved</value>
>     <value xml:lang="fr">Approuvé</value>
> </property>
> ```
>
> All sample files use exactly one `<value>` per `<property>`, but a conforming importer must not assume this — it should read all `<value>` children and, if round-tripping without loss is required, persist each one as a separate record.

---

## 6. Metadata — `<metadata>`

The optional `<metadata>` element attaches descriptive meta-data to the model as a whole, expressed using an external metadata vocabulary (typically Dublin Core). It is the only place in the format where content from a second XML namespace is commonly mixed in.

```xml
<metadata>
    <schema>Dublin Core</schema>
    <schemaversion>1.1</schemaversion>
    <dc:title>Basic Model example with Metadata</dc:title>
    <dc:creator>Phil Beauvoir</dc:creator>
</metadata>
```

`<metadata>` is declared directly inside `<model>`, immediately after `<properties>` and before `<elements>` (see §8 for the full canonical order).

### 6.1 `<metadata>` structure

| Child | Cardinality | Purpose |
| --- | --- | --- |
| `<schema>` | 0..1 | Free-text name of the metadata vocabulary in use (e.g. `"Dublin Core"`) |
| `<schemaversion>` | 0..1 | Version string of that vocabulary (e.g. `"1.1"`) |
| *any element from another namespace* | 0..unbounded | The actual metadata fields, imported from an external schema |

`<schema>` / `<schemaversion>` are just a descriptive hint about which vocabulary follows — the XSD does not cross-check them against the elements actually present. The real metadata content is any well-formed XML from a different namespace; if that namespace's schema is declared via `xsi:schemaLocation`, its content must validate against it.

> **Note:** The sample file contains a typo — `<schema>>Dublin Core</schema>` has a stray extra `>` character. This is a data quality issue in the sample, not a schema requirement; a conforming file should write `<schema>Dublin Core</schema>`.

### 6.1a Two valid content models for `<metadata>`

The XSD defines `<metadata>` as an `xs:choice` between two equivalent shapes — the sample file uses the first (inline) form, but the second is equally valid and needed when more than one metadata vocabulary must be recorded:

**A. Inline form** (one metadata set, fields directly inside `<metadata>`) — used by the sample file:

```xml
<metadata>
    <schema>Dublin Core</schema>
    <schemaversion>1.1</schemaversion>
    <dc:title>...</dc:title>
</metadata>
```

**B. Wrapped form** (`<schemaInfo>`, repeatable — needed for multiple metadata sets):

```xml
<metadata>
    <schemaInfo>
        <schema>Dublin Core</schema>
        <schemaversion>1.1</schemaversion>
        <dc:title>...</dc:title>
    </schemaInfo>
    <schemaInfo>
        <schema>My Company Vocabulary</schema>
        <schemaversion>2.0</schemaversion>
        <corp:department>Enterprise Architecture</corp:department>
    </schemaInfo>
</metadata>
```

A conforming importer must handle both forms — normalize the inline form to a single implicit "schema info block" so it can be processed the same way as an explicit `<schemaInfo>` wrapper.

### 6.2 Dublin Core example

The sample file uses the [Dublin Core Metadata Element Set](https://www.dublincore.org/specifications/dublin-core/dces/) (`xmlns:dc="http://purl.org/dc/elements/1.1/"`), declared via a second namespace/schema pair on `xsi:schemaLocation` (see §1.1). Any of the 15 standard DC elements may appear as a child of `<metadata>`:

| `dc:` element | Purpose |
| --- | --- |
| `title` | Title of the resource |
| `creator` | Entity primarily responsible for making the resource |
| `subject` | Topic of the resource |
| `description` | An account of the resource |
| `publisher` | Entity responsible for making the resource available |
| `contributor` | Entity responsible for contributions |
| `date` | A point or period of time associated with an event |
| `type` | Nature or genre of the resource |
| `format` | File format, physical medium, or dimensions |
| `identifier` | Unambiguous reference to the resource |
| `source` | Related resource from which this one is derived |
| `language` | Language of the resource |
| `relation` | Related resource |
| `coverage` | Spatial or temporal topic |
| `rights` | Information about rights held in and over the resource |

All Dublin Core elements accept plain text content plus an optional `xml:lang` attribute. Because `<metadata>` accepts content from any external namespace, other vocabularies (e.g. a custom company schema) are equally valid — Dublin Core is simply the example used in the sample file.

---

## 7. Views (Diagrams) — `<views>`

The optional `<views>` element holds one or more graphical diagrams — visual layouts of a subset of the model's elements and relationships. A view adds **no new semantics**: every node and connection on a view references an element or relationship already declared in `<elements>` / `<relationships>`.

Files that contain views typically point `xsi:schemaLocation` at `archimate3_Diagram.xsd` (see §1.1):

```xml
<model xmlns="http://www.opengroup.org/xsd/archimate/3.0/"
    xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
    xsi:schemaLocation="http://www.opengroup.org/xsd/archimate/3.0/ http://www.opengroup.org/xsd/archimate/3.1/archimate3_Diagram.xsd"
    identifier="model-5"
    version="1.0">
```

### 7.1 Structure overview

```xml
<views>
    <viewpoints>                                <!-- optional; not in the sample file -->
        <viewpoint identifier="..."> ... </viewpoint>
    </viewpoints>
    <diagrams>
        <view identifier="view1" viewpoint="Organization" xsi:type="Diagram">
            <name xml:lang="en">Basic View</name>
            <documentation xml:lang="en">Basic Documentation</documentation>

            <node identifier="node1" x="36" y="10" w="120" h="55"
                  xsi:type="Element" elementRef="ba1">
                <style>
                    <lineColor r="45" g="45" b="45"/>
                    <fillColor r="123" g="123" b="223"/>
                    <font name="Arial" size="12" style="italic"/>
                </style>
            </node>
            <node identifier="node2" x="430" y="10" w="120" h="55"
                  xsi:type="Element" elementRef="br1"/>

            <connection identifier="conn1" source="node1" target="node2"
                        xsi:type="Relationship" relationshipRef="relation-1">
                <style>
                    <lineColor r="45" g="45" b="255"/>
                    <fillColor r="23" g="23" b="23"/>
                    <font name="Arial" size="12" style="italic"/>
                </style>
            </connection>
        </view>
    </diagrams>
</views>
```

`<views>` contains:

| Child | Cardinality | Purpose |
| --- | --- | --- |
| `<viewpoints>` | 0..1 | Optional container declaring reusable, custom viewpoint definitions (see §7.6) |
| `<diagrams>` | 0..1 | Container for one or more `<view>` elements |

### 7.2 `<view>` — a single diagram

| Attribute | Purpose |
| --- | --- |
| `identifier` | Unique ID for the view; can be referenced by a `viewRef` elsewhere for drill-down navigation |
| `xsi:type` | Fixed to `"Diagram"` — the only concrete view type in the current XSD |
| `viewpoint` | Optional. Free text, or one of the predefined ArchiMate viewpoint names (see Appendix D) |
| `viewpointRef` | Optional alternative to `viewpoint` — points to a `<viewpoint>` declared under `<viewpoints>` |

| Child | Required | Purpose |
| --- | --- | --- |
| `<name>` | Yes | Display name of the view; supports `xml:lang` |
| `<documentation>` | No | Free-text description; supports `xml:lang` |
| `<properties>` | No | Custom properties, same mechanism as §5 |
| `<node>` | No (0..unbounded) | A graphical node on the canvas (see §7.3) |
| `<connection>` | No (0..unbounded) | A graphical connection between two nodes (see §7.4) |

### 7.3 `<node>` — a graphical box

A `<node>` places a box on the canvas. Its `xsi:type` determines what it represents:

| `xsi:type` | Meaning |
| --- | --- |
| `Element` | Represents an existing ArchiMate element; requires `elementRef` |
| `Container` | A purely visual grouping box with no model meaning; may hold nested `<node>` children |
| `Label` | A free-floating text note, or a reference to a specific attribute of a concept via `conceptRef` / `xpathPart` |

#### Common `<node>` attributes

| Attribute | Purpose |
| --- | --- |
| `identifier` | Unique ID for this node; used as a `source` / `target` reference by `<connection>` |
| `x`, `y` | Position (pixels) of the top-left corner of the bounding box, relative to the **view's origin** |
| `w`, `h` | Width and height (pixels) of the bounding box |
| `elementRef` | *(xsi:type="Element" only)* — `identifier` of the referenced `<element>` |

#### Common `<node>` children

| Child | Purpose |
| --- | --- |
| `<label>` / `<documentation>` | Optional overrides for the underlying element's name/documentation, shown only on this diagram |
| `<style>` | Optional visual styling — colors and font (see §7.5) |
| `<viewRef>` | Optional (0..unbounded) reference to another `<view>`, enabling drill-down navigation from this node |
| `<node>` | Nested child nodes — used to visually group elements inside another node. **Only `Container` and `Element` node types support nesting** — `Label` nodes cannot contain child `<node>` elements |

Nesting example from the sample file — a `Grouping` element (`node4`) visually contains a `BusinessActor` (`node5`) as a nested `<node>`:

```xml
<node identifier="node4" x="396" y="168" w="200" h="155" xsi:type="Element" elementRef="grouping1">
    <node identifier="node5" x="406" y="188" w="100" h="55" xsi:type="Element" elementRef="ba2"/>
</node>
```

The nested node's `x`/`y` remain **relative to the view's origin**, not to the parent node's origin — both `node4` and `node5` use view-absolute coordinates.

### 7.4 `<connection>` — a graphical line

A `<connection>` draws a line between two nodes.

| Attribute | Purpose |
| --- | --- |
| `identifier` | Unique ID for this connection |
| `source` | `identifier` of the node (or connection) where the line starts |
| `target` | `identifier` of the node (or connection) where the line ends |
| `xsi:type` | `Relationship`, `NestingRelationship` (both reference an ArchiMate relationship), or `Line` (a purely visual connector with no model meaning) — see below |
| `relationshipRef` | *(xsi:type="Relationship"/"NestingRelationship" only)* — `identifier` of the referenced `<relationship>` |

| Child | Purpose |
| --- | --- |
| `<label>` / `<documentation>` | Optional overrides for the underlying relationship's name/documentation, shown only on this diagram (also valid on `Line` connections, which have no underlying relationship) |
| `<style>` | Optional visual styling |
| `<viewRef>` | Optional (0..unbounded) reference to another `<view>`, enabling drill-down navigation from this connection |
| `<sourceAttachment>` / `<targetAttachment>` | Optional (x, y) point where the line visually attaches to its endpoint shape |
| `<bendpoint>` | Optional (x, y) waypoint(s), in document order, the line routes through |

#### `Relationship` vs. `NestingRelationship` vs. `Line`

| `xsi:type` | `relationshipRef` | `source` / `target` | Meaning |
| --- | --- | --- | --- |
| `Relationship` | Required | Required | Drawn as a normal connector line between two nodes |
| `NestingRelationship` | Required | Required | Same underlying relationship reference, but rendered as visual containment (the target node nested inside the source node) instead of a drawn line |
| `Line` | Not applicable | Optional | A purely visual connector with no ArchiMate semantics — not tied to any `<relationship>`. Because it inherits directly from the abstract `ConnectionType` (which leaves `source`/`target` optional) rather than the stricter `SourcedConnectionType`, a `Line` can technically omit `source`/`target`, e.g. when only `<bendpoint>`s are meaningful |

> **Important:** `source` and `target` on a `<connection>` reference **node identifiers**, not element/relationship identifiers. The diagram's visual topology is a separate graph layered over the model-level `source` / `target` already declared on the underlying `<relationship>`.

### 7.5 `<style>` — visual appearance

Applies to both `<node>` and `<connection>`.

```xml
<style>
    <lineColor r="45" g="45" b="45"/>
    <fillColor r="123" g="123" b="223"/>
    <font name="Arial" size="12" style="italic"/>
</style>
```

| Element / Attribute | Purpose |
| --- | --- |
| `<lineColor r g b a?>` | Border/line color. `r`, `g`, `b` range 0–255; optional `a` (0–100) is transparency |
| `<fillColor r g b a?>` | Fill color, same value ranges |
| `<font name size style>` | `name` = font family; `size` = points (e.g. `12`); `style` = space-separated combination of `plain`, `bold`, `italic`, `underline` |
| `<font>/<color>` | Optional nested color applied to the font text itself |
| `lineWidth` *(attribute on `<style>`)* | Optional line thickness in pixels |

### 7.6 Viewpoints — `<viewpoints>` / `viewpoint` attribute

A view's `viewpoint` attribute is a free-text string, but the XSD also lists the standard ArchiMate viewpoint names as suggested values (see Appendix D). Custom viewpoint *definitions* can additionally be declared once under `<viewpoints>` (a direct child of `<views>`, alongside `<diagrams>`) and referenced from a view via `viewpointRef` instead of restating the name on every view. None of the sample files declare a `<viewpoints>` catalog — only the simple `viewpoint="..."` string attribute is exercised — but the full definition is part of the XSD:

```xml
<views>
    <viewpoints>
        <viewpoint identifier="vp1">
            <name xml:lang="en">Custom Organization View</name>
            <documentation xml:lang="en">Restricted to business-layer structural elements.</documentation>
            <viewpointPurpose>Designing Deciding</viewpointPurpose>
            <viewpointContent>Overview</viewpointContent>
            <allowedElementType type="BusinessActor"/>
            <allowedElementType type="BusinessRole"/>
            <allowedRelationshipType type="Assignment"/>
            <concern>
                <label xml:lang="en">Organizational structure</label>
                <stakeholders>
                    <stakeholder>
                        <label xml:lang="en">Enterprise Architect</label>
                    </stakeholder>
                </stakeholders>
            </concern>
            <modelingNote type="OCL">
                <documentation xml:lang="en">Every BusinessRole must be assigned by a BusinessActor.</documentation>
            </modelingNote>
        </viewpoint>
    </viewpoints>
    <diagrams>
        <view identifier="view1" viewpointRef="vp1" xsi:type="Diagram"> ... </view>
    </diagrams>
</views>
```

#### `<viewpoint>` structure

| Child | Cardinality | Purpose |
| --- | --- | --- |
| `<name>` | 1..unbounded | Display name; required (extends `NamedReferenceableType`) |
| `<documentation>` | 0..unbounded | Free-text description |
| `<properties>` | 0..1 | Custom properties, same mechanism as §5 |
| `<concern>` | 0..unbounded | A stakeholder concern this viewpoint addresses — holds `<label>`, optional `<documentation>`, and an optional `<stakeholders>` list |
| `<viewpointPurpose>` | 0..1 | Space-separated combination of `Designing`, `Deciding`, `Informing` |
| `<viewpointContent>` | 0..1 | Space-separated combination of `Details`, `Coherence`, `Overview` |
| `<allowedElementType type="...">` | 0..unbounded | Restricts which element types may appear on views using this viewpoint |
| `<allowedRelationshipType type="...">` | 0..unbounded | Restricts which relationship types may appear |
| `<modelingNote type="...">` | 0..unbounded | Free-text modeling guidance/constraints; optional `type` attribute (e.g. `"OCL"`) |

> **Scope note:** Because no sample file exercises a `<viewpoints>` catalog, the relational database design in `xmi_basic_db_description.md` deliberately stores only the resolved `viewpoint` / `viewpointRef` values on each view as plain strings, without modeling the full `<viewpoint>` definition (concerns, stakeholders, allowed types, modeling notes). This is a known, intentional simplification — see that document's Design Decisions section.

---

## 8. Overall Document Structure

The complete canonical order of sections inside `<model>`:

```xml
<model identifier="..." version="...">
    <name>                          <!-- model display name -->
    <documentation>                 <!-- optional free-text description -->
    <properties>                    <!-- optional model-level custom properties -->
    <metadata>                      <!-- optional external meta-data, e.g. Dublin Core -->
    <elements>                      <!-- flat list of all elements -->
    <relationships>                 <!-- flat list of all relationships -->
    <organizations>                 <!-- optional folder hierarchy -->
    <propertyDefinitions>           <!-- optional property type declarations -->
    <views>                         <!-- optional diagrams -->
        <viewpoints>                <!--   optional custom viewpoint declarations -->
        <diagrams>                  <!--   container for <view> elements -->
</model>
```

---

## 9. Identifier Reference Summary

Several distinct referencing mechanisms are used. All `identifier` attributes are XSD `xs:ID` — meaning uniqueness is enforced **document-wide**, not just within a section: element, relationship, organization-folder, property-definition, view, node, connection, and viewpoint identifiers all share one global ID namespace within a single file.

| Attribute | Where it appears | Points to |
| --- | --- | --- |
| `identifier` | `<model>`, `<element>`, `<relationship>`, folder `<item>`, `<propertyDefinition>`, `<view>`, `<node>`, `<connection>`, `<viewpoint>` | Declares a unique ID |
| `identifierRef` | Leaf `<item>` inside `<organizations>` | References an element, relationship, or view by its `identifier` |
| `propertyDefinitionRef` | `<property>` | References a `<propertyDefinition>` by its `identifier` |
| `elementRef` | `<node xsi:type="Element">` | References an `<element>` by its `identifier` |
| `relationshipRef` | `<connection xsi:type="Relationship"\|"NestingRelationship">` | References a `<relationship>` by its `identifier` |
| `source` / `target` | `<connection>` | References a `<node>` (or another `<connection>`) by its `identifier` — **not** the underlying element/relationship |
| `viewpointRef` | `<view>` | References a `<viewpoint>` by its `identifier` |
| `<viewRef ref="...">` | `<node>`, `<connection>` | References another `<view>` by its `identifier`, for drill-down navigation |
| `conceptRef` | `<node xsi:type="Label">` | References an element **or** relationship by its `identifier` (whichever the label displays a part of) |

> **Reserved but unspecified:** `stereotypeRef` and an `./extensions/stereotypes/...` key structure are referenced by the XSD's key/keyref machinery in `archimate3_Model.xsd`, but no `<stereotype>` or `<extensions>` element type is actually defined in any of the four schema files reviewed here. This is a forward-looking extension hook for a companion "Profiles" schema, not part of the current format — it is not modeled in the database.

---

## 10. Language Support

All human-readable text elements (`<name>`, `<documentation>`, `<label>`) — on the model, elements, relationships, organizations, views, and nodes alike — support the standard `xml:lang` attribute. When omitted, no specific language is assumed. Multiple `<name>` or `<label>` children with different `xml:lang` values may be present on the same element to provide translations. Dublin Core metadata elements (§6.2) support the same `xml:lang` attribute.

---

## Appendix A — Element Types (`xsi:type` on `<element>`)

Source: `ElementTypeEnum` + `CompositeTypeEnum` + `RelationshipConnectorEnum` in `archimate3_Model.xsd`.

### Business Layer

| `xsi:type` | Aspect |
| --- | --- |
| `BusinessActor` | Active Structure |
| `BusinessRole` | Active Structure |
| `BusinessCollaboration` | Active Structure |
| `BusinessInterface` | Active Structure |
| `BusinessProcess` | Behavior |
| `BusinessFunction` | Behavior |
| `BusinessInteraction` | Behavior |
| `BusinessEvent` | Behavior |
| `BusinessService` | Behavior |
| `BusinessObject` | Passive Structure |
| `Contract` | Passive Structure |
| `Representation` | Passive Structure |
| `Product` | Composite |

### Application Layer

| `xsi:type` | Aspect |
| --- | --- |
| `ApplicationComponent` | Active Structure |
| `ApplicationCollaboration` | Active Structure |
| `ApplicationInterface` | Active Structure |
| `ApplicationFunction` | Behavior |
| `ApplicationInteraction` | Behavior |
| `ApplicationProcess` | Behavior |
| `ApplicationEvent` | Behavior |
| `ApplicationService` | Behavior |
| `DataObject` | Passive Structure |

### Technology Layer

| `xsi:type` | Aspect |
| --- | --- |
| `Node` | Active Structure |
| `Device` | Active Structure |
| `SystemSoftware` | Active Structure |
| `TechnologyCollaboration` | Active Structure |
| `TechnologyInterface` | Active Structure |
| `Path` | Active Structure |
| `CommunicationNetwork` | Active Structure |
| `TechnologyFunction` | Behavior |
| `TechnologyProcess` | Behavior |
| `TechnologyInteraction` | Behavior |
| `TechnologyEvent` | Behavior |
| `TechnologyService` | Behavior |
| `Artifact` | Passive Structure |

### Physical Layer

| `xsi:type` | Aspect |
| --- | --- |
| `Equipment` | Active Structure |
| `Facility` | Active Structure |
| `DistributionNetwork` | Active Structure |
| `Material` | Passive Structure |

### Motivation Layer

| `xsi:type` | Aspect |
| --- | --- |
| `Stakeholder` | Active Structure |
| `Driver` | Passive Structure |
| `Assessment` | Passive Structure |
| `Goal` | Passive Structure |
| `Outcome` | Passive Structure |
| `Principle` | Passive Structure |
| `Requirement` | Passive Structure |
| `Constraint` | Passive Structure |
| `Meaning` | Passive Structure |
| `Value` | Passive Structure |

### Strategy Layer

| `xsi:type` | Aspect |
| --- | --- |
| `Resource` | Active Structure |
| `Capability` | Behavior |
| `CourseOfAction` | Behavior |
| `ValueStream` | Behavior |

### Implementation & Migration Layer

| `xsi:type` | Aspect |
| --- | --- |
| `WorkPackage` | Behavior |
| `Deliverable` | Passive Structure |
| `ImplementationEvent` | Behavior |
| `Plateau` | Composite |
| `Gap` | Passive Structure |

### Cross-Layer Composites

| `xsi:type` | Notes |
| --- | --- |
| `Grouping` | Groups arbitrary elements; no layer restriction. `<name>` is optional\* |
| `Location` | Represents a physical or conceptual location. `<name>` is optional\* |

### Relationship Connectors (used as elements)

| `xsi:type` | Notes |
| --- | --- |
| `AndJunction` | All incoming relationships must hold. `<name>` is optional\* |
| `OrJunction` | At least one incoming relationship must hold. `<name>` is optional\* |

\* These four types are the only element types where `<name>` is not required — see the footnote in §2.

---

## Appendix B — Relationship Types (`xsi:type` on `<relationship>`)

Source: `RelationshipTypeEnum` in `archimate3_Model.xsd`.

| `xsi:type` | Direction | Extra attribute | Notes |
| --- | --- | --- | --- |
| `Composition` | source → target | — | Whole–part; part cannot exist without whole |
| `Aggregation` | source → target | — | Whole–part; part can exist independently |
| `Assignment` | source → target | — | Links an active structure element to a behavior element, or role to actor |
| `Realization` | source → target | — | Source realizes (implements) the target logical concept |
| `Serving` | source → target | — | Source provides a service to target |
| `Access` | source → target | `accessType` | Source accesses a passive structure element; see §B.1 |
| `Influence` | source → target | `modifier` | Soft causal relationship; mainly in Motivation layer; see §B.2 |
| `Triggering` | source → target | — | Source triggers (causally precedes) target behavior |
| `Flow` | source → target | — | Transfer of information or resources between behaviors |
| `Specialization` | source → target | — | Source is a specialization (subtype) of target |
| `Association` | source ↔ target | `isDirected` | Generic undirected (default) or directed link |

### B.1 `Access` — `accessType` attribute

Optional attribute on `Access` relationships. Valid values (`AccessTypeEnum`):

| Value | Meaning |
| --- | --- |
| `Access` | Generic access (default) |
| `Read` | Source reads target |
| `Write` | Source writes target |
| `ReadWrite` | Source reads and writes target |

### B.2 `Influence` — `modifier` attribute

Optional attribute on `Influence` relationships indicating strength or direction. Predefined values (`InfluenceStrengthEnum`), but any string is also accepted:

| Value | Meaning |
| --- | --- |
| `+` | Positive influence |
| `++` | Strong positive influence |
| `-` | Negative influence |
| `--` | Strong negative influence |
| `0` – `10` | Numeric strength scale |

---

## Appendix C — Property Definition Data Types

Source: `DataType` enum in `archimate3_Model.xsd`. Used as the `type` attribute on `<propertyDefinition>`.

| Value | Description |
| --- | --- |
| `string` | Free text |
| `boolean` | True/false value |
| `currency` | Monetary value |
| `date` | Calendar date |
| `time` | Time value |
| `number` | Numeric value (integer or decimal) |

---

## Appendix D — Viewpoint Types (`viewpoint` attribute on `<view>`)

Source: `ViewpointsEnum` in `archimate3_View.xsd` (informative — any string is technically accepted).

### Composition Viewpoints

Define internal compositions and aggregations of elements.

| Value |
| --- |
| `Organization` |
| `Application Platform` |
| `Application Structure` |
| `Information Structure` |
| `Technology` |
| `Layered` |
| `Physical` |

### Support Viewpoints

Elements supported by other elements, typically from one layer upward to the layer above.

| Value |
| --- |
| `Product` |
| `Application Usage` |
| `Technology Usage` |

### Cooperation Viewpoints

Peer elements cooperating with each other, typically across aspects.

| Value |
| --- |
| `Business Process Cooperation` |
| `Application Cooperation` |

### Realization Viewpoints

Elements that realize other elements, typically from one layer downward to the layer below.

| Value |
| --- |
| `Service Realization` |
| `Implementation and Deployment` |
| `Goal Realization` |
| `Goal Contribution` |
| `Principles` |
| `Requirements Realization` |
| `Motivation` |

### Strategy Viewpoints

| Value |
| --- |
| `Strategy` |
| `Capability Map` |
| `Outcome Realization` |
| `Resource Map` |
| `Value Stream` |

### Implementation & Migration Viewpoints

| Value |
| --- |
| `Project` |
| `Migration` |
| `Implementation and Migration` |

### Other Viewpoints

| Value |
| --- |
| `Stakeholder` |
