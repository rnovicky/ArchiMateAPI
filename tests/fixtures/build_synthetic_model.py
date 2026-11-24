"""
Generates tests/fixtures/Synthetic_Model.xml.

    python tests/fixtures/build_synthetic_model.py [--archimate]

With --archimate, Archi also writes Synthetic_Model.archimate, the same model
in Archi's own format, for the tests of .archimate files (BL-42).

A small invented model (a web shop, its ERP and a message broker) that
contains one case for each rule the API relies on. It replaces the real,
non-public model in the committed test suite; see "Test models" in PLAN.md.
The output is deterministic, and the generated file is committed. A test
asserts that the committed file equals what this script produces, so change
the model here, run the script, and commit both.

Cases, and where to find them:

* junction chain             proc-order -> junc-and -> proc-invoice, and
                             junc-and -> junc-or -> proc-ship
* relationship on a          r-assoc-req-flow targets r-flow-shop-kafka and is
  relationship               declared before it; r-infl-goal-assoc targets
                             r-assoc-req-flow (a chain of two)
* connection on a            in v-overview, c-ov-req-flow targets
  connection                 c-ov-shop-kafka and is declared before it;
                             c-ov-goal-assoc targets c-ov-req-flow
* views in folders           Views/Overviews, Views/Details/Process, Views;
                             v-empty is in no folder
* items in no folder         app-orphan, and most relationships
* drill-down links           node n-ov-link -> v-order, node n-or-back ->
                             v-overview, connection c-ov-kafka-erp -> v-tech
* element in several views   app-shop (v-overview once, v-order twice),
                             app-erp (v-overview, v-tech)
* element in no view         app-orphan, app-discount, app-legacy, and others
* element with no            app-orphan
  relationships
* Label with conceptRef      n-ov-note -> app-erp, n-ov-relnote ->
                             r-flow-kafka-erp
* nesting                    Composition erp -> billing, Aggregation erp ->
                             stock; nodes nested three deep in v-tech
* every layer of the spec's  see ELEMENTS
  appendix A
* search                     non-ASCII names (proc-invoice, loc-prague), "%"
                             and "_" in names (app-discount, app-legacy),
                             the same word in several names (Kafka)
* properties                 several values with languages (proc-invoice),
                             the same value in different case (Finance /
                             finance), number and date types, properties on
                             the model, an element, a relationship and a view
* type-specific attributes   accessType, influence modifier, isDirected
* an empty view, an empty    v-empty, folder "Archive"
  folder
"""

from __future__ import annotations

import sys
from pathlib import Path

from lxml import etree

AM = "http://www.opengroup.org/xsd/archimate/3.0/"
XSI = "http://www.w3.org/2001/XMLSchema-instance"
DC = "http://purl.org/dc/elements/1.1/"
XML = "http://www.w3.org/XML/1998/namespace"

OUTPUT = Path(__file__).resolve().parent / "Synthetic_Model.xml"

# (identifier, type, name, properties) — grouped by the layers of appendix A.
# A property is (definition identifier, [(language or None, value), ...]).
ELEMENTS = [
    # Strategy
    ("cap-ordering", "Capability", "Order Handling", []),
    # Business
    ("actor-customer", "BusinessActor", "Customer", []),
    ("role-clerk", "BusinessRole", "Sales Clerk", []),
    ("proc-order", "BusinessProcess", "Create Order", [("pd-owner", [(None, "Sales")])]),
    ("proc-invoice", "BusinessProcess", "Účtování objednávky",
     [("pd-owner", [("en", "Finance"), ("cs", "Finance CZ")])]),
    ("proc-ship", "BusinessProcess", "Ship Order", []),
    ("svc-ordering", "BusinessService", "Ordering", []),
    ("obj-order", "BusinessObject", "Order", []),
    # Application
    ("app-shop", "ApplicationComponent", "Web Shop",
     [("pd-owner", [(None, "Sales")]), ("pd-cost", [(None, "300")])]),
    ("app-erp", "ApplicationComponent", "ERP",
     [("pd-owner", [(None, "Finance")]), ("pd-cost", [(None, "1200")]),
      ("pd-golive", [(None, "2021-03-01")])]),
    ("app-erp-billing", "ApplicationComponent", "ERP Billing", [("pd-owner", [(None, "Finance")])]),
    ("app-erp-stock", "ApplicationComponent", "ERP Stock", []),
    ("app-kafka", "ApplicationComponent", "Kafka",
     [("pd-owner", [(None, "finance")]), ("pd-cost", [(None, "90.5")])]),
    ("app-kafka-connect", "ApplicationComponent", "Kafka Connect", []),
    ("svc-order-api", "ApplicationService", "Order API", []),
    ("data-order", "DataObject", "Order Record", []),
    ("app-discount", "ApplicationComponent", "Discount 50% Engine", []),
    ("app-legacy", "ApplicationComponent", "legacy_batch", [("pd-cost", [(None, "n/a")])]),
    ("app-orphan", "ApplicationComponent", "Unused Component", []),
    # Technology
    ("node-srv", "Node", "App Server", []),
    ("sw-db", "SystemSoftware", "Database", []),
    ("art-jar", "Artifact", "erp.jar", []),
    # Physical
    ("fac-dc", "Facility", "Data Centre", []),
    # Motivation
    ("goal-fast", "Goal", "Fast Delivery", []),
    ("req-trace", "Requirement", "Traceable orders", []),
    # Implementation and migration
    ("wp-migrate", "WorkPackage", "Migrate ERP", []),
    # Other
    ("grp-core", "Grouping", "Core Systems", []),
    ("loc-prague", "Location", "Praha – centrála", []),
    ("junc-and", "AndJunction", None, []),
    ("junc-or", "OrJunction", None, []),
]

ELEMENT_DOCUMENTATION = {
    "app-kafka": "Message broker. Carries order events from the shop to the ERP.",
    "app-erp": "System of record for orders and invoices.",
    "app-orphan": "Not used anywhere: no relationships, no view, no folder.",
}

# (identifier, type, source, target, name, extra attributes, properties)
RELATIONSHIPS = [
    # Declared before the relationships they attach to, on purpose.
    ("r-infl-goal-assoc", "Influence", "goal-fast", "r-assoc-req-flow", None, {"modifier": "+"}, []),
    ("r-assoc-req-flow", "Association", "req-trace", "r-flow-shop-kafka", "traces", {}, []),
    ("r-flow-shop-kafka", "Flow", "app-shop", "app-kafka", "order events", {},
     [("pd-owner", [(None, "Integration")])]),
    ("r-flow-kafka-erp", "Flow", "app-kafka", "app-erp", "order events", {}, []),
    ("r-comp-erp-billing", "Composition", "app-erp", "app-erp-billing", None, {}, []),
    ("r-agg-erp-stock", "Aggregation", "app-erp", "app-erp-stock", None, {}, []),
    ("r-real-erp-api", "Realization", "app-erp", "svc-order-api", None, {}, []),
    ("r-serv-api-shop", "Serving", "svc-order-api", "app-shop", None, {}, []),
    ("r-spec-connect-kafka", "Specialization", "app-kafka-connect", "app-kafka", None, {}, []),
    ("r-access-erp-data", "Access", "app-erp", "data-order", None, {"accessType": "ReadWrite"}, []),
    ("r-real-data-obj", "Realization", "data-order", "obj-order", None, {}, []),
    ("r-assoc-legacy-erp", "Association", "app-legacy", "app-erp", "nightly export",
     {"isDirected": "true"}, []),
    ("r-assign-clerk-order", "Assignment", "role-clerk", "proc-order", None, {}, []),
    ("r-trig-order-and", "Triggering", "proc-order", "junc-and", None, {}, []),
    ("r-trig-and-invoice", "Triggering", "junc-and", "proc-invoice", None, {}, []),
    ("r-trig-and-or", "Triggering", "junc-and", "junc-or", None, {}, []),
    ("r-trig-or-ship", "Triggering", "junc-or", "proc-ship", None, {}, []),
    ("r-real-order-svc", "Realization", "proc-order", "svc-ordering", None, {}, []),
    ("r-serv-ordering-customer", "Serving", "svc-ordering", "actor-customer", None, {}, []),
    ("r-access-order-obj", "Access", "proc-order", "obj-order", None, {"accessType": "Write"}, []),
    ("r-serv-shop-order", "Serving", "app-shop", "proc-order", None, {}, []),
    ("r-real-order-cap", "Realization", "proc-order", "cap-ordering", None, {}, []),
    ("r-assign-srv-db", "Assignment", "node-srv", "sw-db", None, {}, []),
    ("r-serv-db-erp", "Serving", "sw-db", "app-erp", None, {}, []),
    ("r-real-jar-erp", "Realization", "art-jar", "app-erp", None, {}, []),
    ("r-agg-dc-srv", "Aggregation", "fac-dc", "node-srv", None, {}, []),
    ("r-assoc-loc-dc", "Association", "loc-prague", "fac-dc", None, {}, []),
    ("r-agg-grp-erp", "Aggregation", "grp-core", "app-erp", None, {}, []),
    ("r-agg-grp-kafka", "Aggregation", "grp-core", "app-kafka", None, {}, []),
    ("r-infl-req-goal", "Influence", "req-trace", "goal-fast", None, {"modifier": "++"}, []),
    ("r-assoc-wp-erp", "Association", "wp-migrate", "app-erp", None, {}, []),
]

PROPERTY_DEFINITIONS = [
    ("pd-owner", "string", "Owner"),
    ("pd-cost", "number", "Cost"),
    ("pd-golive", "date", "Go-live"),
]

MODEL_PROPERTIES = [("pd-owner", [(None, "Architecture team")])]


# ---------------------------------------------------------------- views
#
# A node is a dict: id, type ("Element" | "Container" | "Label"), box
# (x, y, w, h) and, as needed, element, concept, label, view_ref, style,
# children. A connection is a dict: id, type ("Relationship" | "Line") and, as
# needed, source, target, relationship, label, view_ref, style, bendpoints.

def _el(node_id, element, x, y, w=120, h=55, **extra):
    return {"id": node_id, "type": "Element", "element": element, "box": (x, y, w, h), **extra}


def _rel(conn_id, relationship, source, target, **extra):
    return {"id": conn_id, "type": "Relationship", "relationship": relationship,
            "source": source, "target": target, **extra}


_STYLE = {"line": (45, 45, 45), "fill": (181, 255, 255, 80), "font": ("Arial", "10", "bold", (0, 0, 0)),
          "line_width": 2}

VIEWS = [
    {
        "id": "v-overview", "name": "Overview", "viewpoint": "Layered",
        "documentation": "Shop, broker and ERP, with the requirement that traces the order flow.",
        "properties": [("pd-owner", [(None, "Architecture team")])],
        "nodes": [
            _el("n-ov-shop", "app-shop", 20, 20, style=_STYLE),
            _el("n-ov-kafka", "app-kafka", 220, 20),
            _el("n-ov-erp", "app-erp", 420, 20, 300, 160, children=[
                _el("n-ov-billing", "app-erp-billing", 440, 80),
                _el("n-ov-stock", "app-erp-stock", 580, 80),
            ]),
            _el("n-ov-req", "req-trace", 220, 160),
            _el("n-ov-goal", "goal-fast", 20, 160),
            {"id": "n-ov-zone", "type": "Container", "label": "Integration zone",
             "box": (200, 260, 200, 120), "children": [
                 _el("n-ov-connect", "app-kafka-connect", 240, 300),
             ]},
            {"id": "n-ov-link", "type": "Label", "label": "Order process ↗",
             "box": (20, 280, 150, 30), "view_ref": "v-order"},
            {"id": "n-ov-note", "type": "Label", "label": "System of record",
             "box": (440, 200, 150, 30), "concept": "app-erp"},
            {"id": "n-ov-relnote", "type": "Label", "label": "Asynchronous",
             "box": (300, 90, 100, 30), "concept": "r-flow-kafka-erp"},
        ],
        "connections": [
            # Declared before the connections they attach to, on purpose.
            _rel("c-ov-goal-assoc", "r-infl-goal-assoc", "n-ov-goal", "c-ov-req-flow"),
            _rel("c-ov-req-flow", "r-assoc-req-flow", "n-ov-req", "c-ov-shop-kafka"),
            _rel("c-ov-shop-kafka", "r-flow-shop-kafka", "n-ov-shop", "n-ov-kafka",
                 bendpoints=[(160, 30), (200, 30)]),
            _rel("c-ov-kafka-erp", "r-flow-kafka-erp", "n-ov-kafka", "n-ov-erp",
                 label="order events", view_ref="v-tech", style=_STYLE),
            _rel("c-ov-spec", "r-spec-connect-kafka", "n-ov-connect", "n-ov-kafka"),
            # A Line needs both ends: Archi refuses a connection without a source.
            {"id": "c-ov-bent", "type": "Line", "source": "n-ov-link", "target": "n-ov-note",
             "bendpoints": [(95, 400), (515, 400)]},
            {"id": "c-ov-line", "type": "Line", "source": "n-ov-link", "target": "n-ov-shop"},
        ],
    },
    {
        "id": "v-order", "name": "Order Process", "viewpoint": "Business Process Cooperation",
        "documentation": None,
        "properties": [("pd-owner", [(None, "Sales")])],
        "nodes": [
            _el("n-or-clerk", "role-clerk", 20, 20),
            _el("n-or-order", "proc-order", 20, 120),
            _el("n-or-and", "junc-and", 200, 138, 15, 15),
            _el("n-or-invoice", "proc-invoice", 280, 60),
            _el("n-or-or", "junc-or", 280, 200, 15, 15),
            _el("n-or-ship", "proc-ship", 360, 180),
            _el("n-or-shop", "app-shop", 20, 240),
            _el("n-or-shop2", "app-shop", 360, 300),
            _el("n-or-obj", "obj-order", 180, 240),
            {"id": "n-or-back", "type": "Label", "label": "Back to overview",
             "box": (520, 20, 150, 30), "view_ref": "v-overview"},
        ],
        "connections": [
            _rel("c-or-assign", "r-assign-clerk-order", "n-or-clerk", "n-or-order"),
            _rel("c-or-trig1", "r-trig-order-and", "n-or-order", "n-or-and"),
            _rel("c-or-trig2", "r-trig-and-invoice", "n-or-and", "n-or-invoice"),
            _rel("c-or-trig3", "r-trig-and-or", "n-or-and", "n-or-or"),
            _rel("c-or-trig4", "r-trig-or-ship", "n-or-or", "n-or-ship"),
            _rel("c-or-serv", "r-serv-shop-order", "n-or-shop", "n-or-order"),
            _rel("c-or-access", "r-access-order-obj", "n-or-order", "n-or-obj"),
        ],
    },
    {
        "id": "v-tech", "name": "Technology", "viewpoint": None,
        "documentation": "Where the ERP runs.", "properties": [],
        "nodes": [
            _el("n-te-dc", "fac-dc", 20, 20, 320, 240, children=[
                _el("n-te-srv", "node-srv", 40, 60, 280, 180, children=[
                    _el("n-te-db", "sw-db", 60, 120),
                ]),
            ]),
            _el("n-te-jar", "art-jar", 400, 180),
            _el("n-te-erp", "app-erp", 400, 40),
        ],
        "connections": [
            _rel("c-te-serv", "r-serv-db-erp", "n-te-db", "n-te-erp"),
            _rel("c-te-real", "r-real-jar-erp", "n-te-jar", "n-te-erp"),
        ],
    },
    {"id": "v-empty", "name": "Empty View", "viewpoint": None, "documentation": None,
     "properties": [], "nodes": [], "connections": []},
]

# ---------------------------------------------------------------- folders
#
# A folder is (label, documentation, [children]); a child is another folder
# or the identifier of an element, relationship or view.

ORGANIZATIONS = [
    ("Strategy and Motivation", None, ["cap-ordering", "goal-fast", "req-trace"]),
    ("Business", None, [
        "actor-customer", "role-clerk", "proc-order", "proc-invoice", "proc-ship",
        "svc-ordering", "obj-order",
        ("Junctions", None, ["junc-and", "junc-or"]),
    ]),
    ("Application", None, [
        "app-shop", "app-kafka", "app-kafka-connect", "svc-order-api", "data-order",
        "app-discount", "app-legacy",
        ("ERP domain", "Everything that belongs to the ERP.", [
            "app-erp", "app-erp-billing", "app-erp-stock",
        ]),
    ]),
    ("Technology", None, ["node-srv", "sw-db", "art-jar", "fac-dc"]),
    ("Other", None, ["grp-core", "loc-prague", "wp-migrate"]),
    ("Relations", None, [
        ("Flows", None, ["r-flow-shop-kafka", "r-flow-kafka-erp", "r-assoc-req-flow"]),
    ]),
    ("Views", None, [
        ("Overviews", None, ["v-overview"]),
        ("Details", None, [
            ("Process", None, ["v-order"]),
        ]),
        "v-tech",
    ]),
    ("Archive", None, []),
]


# ---------------------------------------------------------------- XML

def _q(tag: str) -> str:
    return f"{{{AM}}}{tag}"


def _text(parent, tag, text, lang="en"):
    if text is None:
        return
    child = etree.SubElement(parent, _q(tag))
    if lang:
        child.set(f"{{{XML}}}lang", lang)
    child.text = text


def _properties(parent, properties):
    if not properties:
        return
    container = etree.SubElement(parent, _q("properties"))
    for definition, values in properties:
        prop = etree.SubElement(container, _q("property"), propertyDefinitionRef=definition)
        for lang, value in values:
            _text(prop, "value", value, lang)


def _color(parent, tag, rgba):
    attrs = dict(zip(("r", "g", "b", "a"), (str(v) for v in rgba)))
    etree.SubElement(parent, _q(tag), **attrs)


def _style(parent, style):
    if not style:
        return
    node = etree.SubElement(parent, _q("style"))
    if "line_width" in style:
        node.set("lineWidth", str(style["line_width"]))
    _color(node, "lineColor", style["line"])
    _color(node, "fillColor", style["fill"])
    name, size, font_style, color = style["font"]
    font = etree.SubElement(node, _q("font"), name=name, size=size, style=font_style)
    _color(font, "color", color)


def _view_ref(parent, view_id):
    if view_id:
        etree.SubElement(parent, _q("viewRef"), ref=view_id)


def _node(parent, spec):
    x, y, w, h = spec["box"]
    node = etree.SubElement(parent, _q("node"), identifier=spec["id"],
                            x=str(x), y=str(y), w=str(w), h=str(h))
    node.set(f"{{{XSI}}}type", spec["type"])
    if spec["type"] == "Element":
        node.set("elementRef", spec["element"])
    if spec.get("concept"):
        node.set("conceptRef", spec["concept"])
    _text(node, "label", spec.get("label"))
    _style(node, spec.get("style"))
    _view_ref(node, spec.get("view_ref"))
    for child in spec.get("children", []):
        _node(node, child)


def _connection(parent, spec):
    conn = etree.SubElement(parent, _q("connection"), identifier=spec["id"])
    conn.set(f"{{{XSI}}}type", spec["type"])
    for attr, key in (("relationshipRef", "relationship"), ("source", "source"), ("target", "target")):
        if spec.get(key):
            conn.set(attr, spec[key])
    _text(conn, "label", spec.get("label"))
    _style(conn, spec.get("style"))
    _view_ref(conn, spec.get("view_ref"))
    for x, y in spec.get("bendpoints", []):
        etree.SubElement(conn, _q("bendpoint"), x=str(x), y=str(y))


def _organization(parent, entry):
    if isinstance(entry, str):
        etree.SubElement(parent, _q("item"), identifierRef=entry)
        return
    label, documentation, children = entry
    item = etree.SubElement(parent, _q("item"))
    _text(item, "label", label)
    _text(item, "documentation", documentation)
    for child in children:
        _organization(item, child)


def build() -> bytes:
    root = etree.Element(_q("model"), nsmap={None: AM, "xsi": XSI, "dc": DC})
    root.set(
        f"{{{XSI}}}schemaLocation",
        f"{AM} http://www.opengroup.org/xsd/archimate/3.1/archimate3_Diagram.xsd "
        f"{DC} http://dublincore.org/schemas/xmls/qdc/2008/02/11/dc.xsd",
    )
    root.set("identifier", "synthetic-model")
    root.set("version", "1.0")

    _text(root, "name", "Synthetic Test Model")
    _text(root, "documentation",
          "Invented model for the automated tests. Generated by build_synthetic_model.py.")
    _properties(root, MODEL_PROPERTIES)

    metadata = etree.SubElement(root, _q("metadata"))
    etree.SubElement(metadata, _q("schema")).text = "Dublin Core"
    etree.SubElement(metadata, _q("schemaversion")).text = "1.1"
    etree.SubElement(metadata, f"{{{DC}}}title").text = "Synthetic Test Model"
    etree.SubElement(metadata, f"{{{DC}}}creator").text = "build_synthetic_model.py"

    elements = etree.SubElement(root, _q("elements"))
    for identifier, type_, name, properties in ELEMENTS:
        element = etree.SubElement(elements, _q("element"), identifier=identifier)
        element.set(f"{{{XSI}}}type", type_)
        _text(element, "name", name)
        _text(element, "documentation", ELEMENT_DOCUMENTATION.get(identifier))
        _properties(element, properties)

    relationships = etree.SubElement(root, _q("relationships"))
    for identifier, type_, source, target, name, extra, properties in RELATIONSHIPS:
        relationship = etree.SubElement(relationships, _q("relationship"),
                                        identifier=identifier, source=source, target=target)
        relationship.set(f"{{{XSI}}}type", type_)
        for attr, value in extra.items():
            relationship.set(attr, value)
        _text(relationship, "name", name)
        _properties(relationship, properties)

    organizations = etree.SubElement(root, _q("organizations"))
    for entry in ORGANIZATIONS:
        _organization(organizations, entry)

    definitions = etree.SubElement(root, _q("propertyDefinitions"))
    for identifier, type_, name in PROPERTY_DEFINITIONS:
        definition = etree.SubElement(definitions, _q("propertyDefinition"),
                                      identifier=identifier, type=type_)
        _text(definition, "name", name, lang=None)

    diagrams = etree.SubElement(etree.SubElement(root, _q("views")), _q("diagrams"))
    for spec in VIEWS:
        view = etree.SubElement(diagrams, _q("view"), identifier=spec["id"])
        view.set(f"{{{XSI}}}type", "Diagram")
        if spec["viewpoint"]:
            view.set("viewpoint", spec["viewpoint"])
        _text(view, "name", spec["name"])
        _text(view, "documentation", spec["documentation"])
        _properties(view, spec["properties"])
        for node in spec["nodes"]:
            _node(view, node)
        for connection in spec["connections"]:
            _connection(view, connection)

    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", pretty_print=True)


def build_archimate() -> None:
    """Synthetic_Model.archimate: the same model in Archi's own format, made by Archi (BL-42)."""
    sys.path.insert(0, str(OUTPUT.parent.parent.parent))
    from app.services.archi_cli import exchange_to_archimate

    OUTPUT.with_suffix(".archimate").write_bytes(exchange_to_archimate(OUTPUT.read_bytes()))
    print(f"Wrote {OUTPUT.with_suffix('.archimate')}")


if __name__ == "__main__":
    OUTPUT.write_bytes(build())
    print(f"Wrote {OUTPUT}")
    if "--archimate" in sys.argv:
        build_archimate()
