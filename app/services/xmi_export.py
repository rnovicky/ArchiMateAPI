"""
XMI export service — ArchiMate 3 Open Exchange Format (v3.1).

Public API
----------
export_to_bytes(model_id, db, omit_open_lines=False, open_lines=None) -> bytes
    Build and return a well-formed ArchiMate 3 XMI byte string for the given model.
open_lines_report(model_id, db) -> dict
    The lines without ends in the model's views (see is_open_line).

Output structure mirrors the Open Exchange Format XSD:
  <model identifier version>
    <name>
    <documentation>          (omitted when NULL)
    <properties>             (model-level, omitted when empty)
    <metadata>               (omitted when empty)
    <elements>
    <relationships>
    <organizations>          (omitted when empty)
    <propertyDefinitions>    (omitted when empty)
    <views>                  (omitted when empty)
      <diagrams>
        <view>
          <node>... (recursive)
          <connection>... (incl. <bendpoint>s)
  </model>

Known, documented simplifications (see xmi_basic_db_description.md §4):
  - The full <viewpoints> catalog is not modeled/exported; only the resolved
    viewpoint/viewpointRef strings on each <view> are re-emitted.
  - Only a single <viewRef> per node/connection is re-emitted.

Lines without ends: the XSD lets a connection of type Line leave out its
`source` and `target` (only Relationship connections require them), but
Archi refuses to import a file with such a line ("Source concept not found
for id: null"). The export writes them by default and counts them; with
omit_open_lines it leaves them out, together with the connections that end on
one of them, which would otherwise point at nothing.
"""

from __future__ import annotations

from sqlalchemy.orm import Session, selectinload

from app.models.archimate_model import ArchimateModel
from app.models.connection import Connection
from app.models.element import Element
from app.models.model_metadata import ModelMetadata
from app.models.node import Node
from app.models.organization import Organization
from app.models.property_definition import PropertyDefinition
from app.models.property_value import PropertyValue
from app.models.relationship import Relationship
from app.models.view import View

try:
    from lxml import etree as ET
except ImportError as exc:  # pragma: no cover
    raise RuntimeError("lxml is required for XMI export. Install it with: pip install lxml") from exc

# ---------------------------------------------------------------------------
# Namespace constants
# ---------------------------------------------------------------------------

_AM_NS = "http://www.opengroup.org/xsd/archimate/3.0/"
_XSI_NS = "http://www.w3.org/2001/XMLSchema-instance"
_XML_NS = "http://www.w3.org/XML/1998/namespace"

_NSMAP = {
    None: _AM_NS,           # default namespace
    "xsi": _XSI_NS,
}

_XSI_TYPE = f"{{{_XSI_NS}}}type"
_XSI_SCHEMA_LOCATION = f"{{{_XSI_NS}}}schemaLocation"
_XML_LANG = f"{{{_XML_NS}}}lang"

_SCHEMA_LOCATION_MODEL = (
    "http://www.opengroup.org/xsd/archimate/3.0/ "
    "http://www.opengroup.org/xsd/archimate/3.1/archimate3_Model.xsd"
)
_SCHEMA_LOCATION_DIAGRAM = (
    "http://www.opengroup.org/xsd/archimate/3.0/ "
    "http://www.opengroup.org/xsd/archimate/3.1/archimate3_Diagram.xsd"
)

_DEFAULT_LANG = "en"


# ---------------------------------------------------------------------------
# Lines without ends
# ---------------------------------------------------------------------------

def is_open_line(conn: Connection) -> bool:
    """A Line that lacks its source or its target: valid by the XSD, refused by Archi."""
    return conn.type == "Line" and (
        (conn.source_node_id is None and conn.source_connection_id is None)
        or (conn.target_node_id is None and conn.target_connection_id is None)
    )


def connections_to_omit(connections: list[Connection]) -> set[int]:
    """Ids of the open lines, and of the connections that end on an omitted one (repeatedly)."""
    omit = {c.id for c in connections if is_open_line(c)}
    added = omit
    while added:
        added = {
            c.id for c in connections
            if c.id not in omit and (c.source_connection_id in added or c.target_connection_id in added)
        }
        omit |= added
    return omit


def open_lines_report(model_id: int, db: Session) -> dict:
    """
    The open lines of a model's views, in view and document order, and how
    many connections an export with omit_open_lines leaves out (the lines
    and the connections that end on them).
    """
    from fastapi import HTTPException, status

    if db.query(ArchimateModel.id).filter_by(id=model_id).first() is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found.")
    views = db.query(View).filter_by(model_id=model_id).order_by(View.sort_order, View.id).all()
    connections = db.query(Connection).filter_by(model_id=model_id).order_by(Connection.sort_order, Connection.id).all()
    by_view: dict[int, list[Connection]] = {}
    for c in connections:
        by_view.setdefault(c.view_id, []).append(c)
    lines, omitted = [], 0
    for view in views:
        own = by_view.get(view.id, [])
        omitted += len(connections_to_omit(own))
        for c in own:
            if is_open_line(c):
                missing = [
                    end for end, node, conn in (
                        ("source", c.source_node_id, c.source_connection_id),
                        ("target", c.target_node_id, c.target_connection_id),
                    ) if node is None and conn is None
                ]
                lines.append({
                    "id": c.id, "xmi_identifier": c.xmi_identifier, "missing": missing,
                    "view_id": view.id, "view_xmi_identifier": view.xmi_identifier, "view_name": view.name,
                })
    warnings = [
        f"View '{line['view_name']}': line {line['xmi_identifier']} has no {' and no '.join(line['missing'])}; "
        "the file is valid, but Archi cannot import it."
        for line in lines
    ]
    return {"open_lines": lines, "omitted": omitted, "warnings": warnings}


# ---------------------------------------------------------------------------
# Element-builder helpers
# ---------------------------------------------------------------------------

def _el(parent: ET._Element, local_name: str, **attrs) -> ET._Element:
    """Append a new child element in the ArchiMate namespace."""
    child = ET.SubElement(parent, f"{{{_AM_NS}}}{local_name}", **attrs)
    return child


def _lang_string(parent: ET._Element, local_name: str, text: str | None) -> None:
    """Append a <local_name xml:lang="en">text</local_name> child, if text is not None."""
    if text is None:
        return
    child = _el(parent, local_name)
    child.set(_XML_LANG, _DEFAULT_LANG)
    child.text = text


def _add_properties(parent: ET._Element, prop_values: list[PropertyValue]) -> None:
    """
    Append <properties><property ...><value>…</value>…</property>…</properties>.

    PropertyValue rows sharing the same property_definition_id are grouped
    back into a single <property> with multiple <value> children (mirroring
    the multi-value/multi-language shape described in
    xmi-basic-description.md §5.2), rather than one <property> per row.
    """
    if not prop_values:
        return
    props_el = _el(parent, "properties")

    groups: dict[int, list[PropertyValue]] = {}
    order: list[int] = []
    for pv in prop_values:
        key = pv.property_definition_id
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(pv)

    for key in order:
        values = groups[key]
        prop_el = _el(props_el, "property", propertyDefinitionRef=values[0].property_definition.xmi_identifier)
        for pv in values:
            val_el = _el(prop_el, "value")
            if pv.lang:
                val_el.set(_XML_LANG, pv.lang)
            val_el.text = pv.value


# ---------------------------------------------------------------------------
# Metadata builder
# ---------------------------------------------------------------------------

def _parse_xml_fragment(content: str) -> list[ET._Element]:
    """Parse a raw XML fragment string (produced by the import side's
    `_serialize_children`) back into a list of standalone elements."""
    if not content.strip():
        return []
    wrapper = ET.fromstring(f"<_root>{content}</_root>")
    return list(wrapper)


def _build_metadata(parent: ET._Element, metadata_rows: list[ModelMetadata]) -> None:
    """
    Build <metadata>. A single block is emitted inline (matching the sample
    file's shape); multiple blocks are each wrapped in <schemaInfo> (see
    xmi-basic-description.md §6.1a).
    """
    if not metadata_rows:
        return
    metadata_el = _el(parent, "metadata")

    if len(metadata_rows) == 1:
        block_els = [metadata_el]
    else:
        block_els = [_el(metadata_el, "schemaInfo") for _ in metadata_rows]

    for row, block_el in zip(metadata_rows, block_els):
        if row.schema_name is not None:
            schema_el = _el(block_el, "schema")
            schema_el.text = row.schema_name
        if row.schema_version is not None:
            version_el = _el(block_el, "schemaversion")
            version_el.text = row.schema_version
        for child in _parse_xml_fragment(row.content):
            block_el.append(child)


# ---------------------------------------------------------------------------
# Section builders
# ---------------------------------------------------------------------------

def _build_elements(parent: ET._Element, elements: list[Element]) -> None:
    if not elements:
        return
    elements_el = _el(parent, "elements")
    for el in elements:
        el_node = _el(elements_el, "element", identifier=el.xmi_identifier)
        el_node.set(_XSI_TYPE, el.type)
        _lang_string(el_node, "name", el.name)
        _lang_string(el_node, "documentation", el.documentation)
        _add_properties(el_node, el.property_values)


def _build_relationships(
    parent: ET._Element, relationships: list[Relationship], xmi_id_map: dict[tuple, str]
) -> None:
    if not relationships:
        return
    rels_el = _el(parent, "relationships")
    for rel in relationships:
        # source/target may reference an element or another relationship
        # (see xmi-basic-description.md §3); xmi_id_map covers both kinds.
        if rel.source_element_id is not None:
            source_xmi = xmi_id_map.get(("element", rel.source_element_id), "")
        else:
            source_xmi = xmi_id_map.get(("relationship", rel.source_relationship_id), "")
        if rel.target_element_id is not None:
            target_xmi = xmi_id_map.get(("element", rel.target_element_id), "")
        else:
            target_xmi = xmi_id_map.get(("relationship", rel.target_relationship_id), "")
        attrs: dict[str, str] = {
            "identifier": rel.xmi_identifier,
            "source": source_xmi,
            "target": target_xmi,
        }
        if rel.access_type is not None:
            attrs["accessType"] = rel.access_type
        if rel.influence_modifier is not None:
            attrs["modifier"] = rel.influence_modifier
        if rel.is_directed is not None:
            attrs["isDirected"] = "true" if rel.is_directed else "false"
        rel_node = _el(rels_el, "relationship", **attrs)
        rel_node.set(_XSI_TYPE, rel.type)
        _lang_string(rel_node, "name", rel.name)
        _lang_string(rel_node, "documentation", rel.documentation)
        _add_properties(rel_node, rel.property_values)


def _build_property_definitions(
    parent: ET._Element, propdefs: list[PropertyDefinition]
) -> None:
    if not propdefs:
        return
    defs_el = _el(parent, "propertyDefinitions")
    for pd in propdefs:
        pd_node = _el(defs_el, "propertyDefinition",
                      identifier=pd.xmi_identifier, type=pd.data_type)
        name_el = _el(pd_node, "name")
        name_el.text = pd.name


def _build_org_items(
    parent: ET._Element,
    children: list[Organization],
    xmi_id_map: dict[tuple, str],   # (kind, DB id) → xmi_identifier
) -> None:
    """Recursively build <item> elements under *parent*."""
    for org in sorted(children, key=lambda o: o.sort_order):
        if org.ref_element_id is not None:
            # Leaf referencing an element
            ref_xmi = xmi_id_map.get(("element", org.ref_element_id), "")
            _el(parent, "item", identifierRef=ref_xmi)
        elif org.ref_relationship_id is not None:
            # Leaf referencing a relationship
            ref_xmi = xmi_id_map.get(("relationship", org.ref_relationship_id), "")
            _el(parent, "item", identifierRef=ref_xmi)
        elif org.ref_view_id is not None:
            # Leaf referencing a view
            ref_xmi = xmi_id_map.get(("view", org.ref_view_id), "")
            _el(parent, "item", identifierRef=ref_xmi)
        else:
            # Folder node
            attrs: dict[str, str] = {}
            if org.xmi_identifier:
                attrs["identifier"] = org.xmi_identifier
            item_el = _el(parent, "item", **attrs)
            _lang_string(item_el, "label", org.label)
            _lang_string(item_el, "documentation", org.documentation)
            if org.children:
                _build_org_items(item_el, org.children, xmi_id_map)


def _build_organizations(
    parent: ET._Element,
    organizations: list[Organization],
    xmi_id_map: dict[tuple, str],
) -> None:
    # Only top-level nodes (no parent) belong directly under <organizations>.
    roots = [o for o in organizations if o.parent_id is None]
    if not roots:
        return
    orgs_el = _el(parent, "organizations")
    _build_org_items(orgs_el, roots, xmi_id_map)


# ---------------------------------------------------------------------------
# Style / views / nodes / connections builders
# ---------------------------------------------------------------------------

def _has_style(obj) -> bool:
    return any(
        getattr(obj, attr, None) is not None
        for attr in (
            "line_color_r", "fill_color_r", "font_name", "font_size",
            "font_style", "font_color_r", "line_width",
        )
    )


def _build_style(parent: ET._Element, obj) -> None:
    """Build <style> for a Node or Connection ORM row with flat style columns."""
    if not _has_style(obj):
        return

    attrs: dict[str, str] = {}
    if obj.line_width is not None:
        attrs["lineWidth"] = str(obj.line_width)
    style_el = _el(parent, "style", **attrs)

    if obj.line_color_r is not None:
        color_attrs = {"r": str(obj.line_color_r), "g": str(obj.line_color_g), "b": str(obj.line_color_b)}
        if obj.line_color_a is not None:
            color_attrs["a"] = str(obj.line_color_a)
        _el(style_el, "lineColor", **color_attrs)

    if obj.fill_color_r is not None:
        color_attrs = {"r": str(obj.fill_color_r), "g": str(obj.fill_color_g), "b": str(obj.fill_color_b)}
        if obj.fill_color_a is not None:
            color_attrs["a"] = str(obj.fill_color_a)
        _el(style_el, "fillColor", **color_attrs)

    if obj.font_name is not None or obj.font_size is not None or obj.font_style is not None or obj.font_color_r is not None:
        font_attrs: dict[str, str] = {}
        if obj.font_name is not None:
            font_attrs["name"] = obj.font_name
        if obj.font_size is not None:
            font_attrs["size"] = str(obj.font_size)
        if obj.font_style is not None:
            font_attrs["style"] = obj.font_style
        font_el = _el(style_el, "font", **font_attrs)
        if obj.font_color_r is not None:
            fc_attrs = {"r": str(obj.font_color_r), "g": str(obj.font_color_g), "b": str(obj.font_color_b)}
            if obj.font_color_a is not None:
                fc_attrs["a"] = str(obj.font_color_a)
            _el(font_el, "color", **fc_attrs)


def _build_node(parent: ET._Element, node: Node, xmi_id_map: dict[tuple, str], view_xmi_map: dict[int, str]) -> None:
    """Recursively build a <node> and its nested <node> children."""
    attrs = {
        "identifier": node.xmi_identifier,
        "x": str(node.x), "y": str(node.y), "w": str(node.w), "h": str(node.h),
    }
    if node.type == "Element" and node.element_ref_id is not None:
        attrs["elementRef"] = xmi_id_map.get(("element", node.element_ref_id), "")
    if node.concept_ref_element_id is not None:
        attrs["conceptRef"] = xmi_id_map.get(("element", node.concept_ref_element_id), "")
    elif node.concept_ref_relationship_id is not None:
        attrs["conceptRef"] = xmi_id_map.get(("relationship", node.concept_ref_relationship_id), "")
    if node.xpath_part is not None:
        attrs["xpathPart"] = node.xpath_part

    node_el = _el(parent, "node", **attrs)
    node_el.set(_XSI_TYPE, node.type)

    _lang_string(node_el, "label", node.label)
    _lang_string(node_el, "documentation", node.documentation)
    _build_style(node_el, node)
    if node.view_ref_id is not None and node.view_ref_id in view_xmi_map:
        _el(node_el, "viewRef", ref=view_xmi_map[node.view_ref_id])

    for child in sorted(node.children, key=lambda n: n.sort_order):
        _build_node(node_el, child, xmi_id_map, view_xmi_map)


def _build_connection(
    parent: ET._Element,
    conn: Connection,
    xmi_id_map: dict[tuple, str],
    node_xmi_map: dict[int, str],
    connection_xmi_map: dict[int, str],
    view_xmi_map: dict[int, str],
) -> None:
    attrs: dict[str, str] = {"identifier": conn.xmi_identifier}
    # Each end is a node or another connection of the view.
    if conn.source_node_id is not None:
        attrs["source"] = node_xmi_map.get(conn.source_node_id, "")
    elif conn.source_connection_id is not None:
        attrs["source"] = connection_xmi_map.get(conn.source_connection_id, "")
    if conn.target_node_id is not None:
        attrs["target"] = node_xmi_map.get(conn.target_node_id, "")
    elif conn.target_connection_id is not None:
        attrs["target"] = connection_xmi_map.get(conn.target_connection_id, "")
    if conn.relationship_ref_id is not None:
        attrs["relationshipRef"] = xmi_id_map.get(("relationship", conn.relationship_ref_id), "")

    conn_el = _el(parent, "connection", **attrs)
    conn_el.set(_XSI_TYPE, conn.type)

    _lang_string(conn_el, "label", conn.label)
    _lang_string(conn_el, "documentation", conn.documentation)
    _build_style(conn_el, conn)
    if conn.view_ref_id is not None and conn.view_ref_id in view_xmi_map:
        _el(conn_el, "viewRef", ref=view_xmi_map[conn.view_ref_id])

    if conn.source_attachment_x is not None:
        _el(conn_el, "sourceAttachment", x=str(conn.source_attachment_x), y=str(conn.source_attachment_y))
    for bp in sorted(conn.bendpoints, key=lambda b: b.sort_order):
        _el(conn_el, "bendpoint", x=str(bp.x), y=str(bp.y))
    if conn.target_attachment_x is not None:
        _el(conn_el, "targetAttachment", x=str(conn.target_attachment_x), y=str(conn.target_attachment_y))


# BL-56 (3.15.0): how an export with include=created marks the created views
CREATED_FOLDER = "Views created in ArchiMate Tools"
ORIGIN_PROPERTY = "ArchiMate Tools origin"
_ORIGIN_PROPERTY_ID = "propid-archimate-tools-origin"


def _build_created_folder(root: ET._Element, created: list[View]) -> None:
    """The created views in a folder of their own: inside the top-level folder 'Views' when there is one."""
    orgs_el = root.find(f"{{{_AM_NS}}}organizations")
    if orgs_el is None:
        orgs_el = _el(root, "organizations")
    parent = orgs_el
    for item in orgs_el.findall(f"{{{_AM_NS}}}item"):
        label = item.find(f"{{{_AM_NS}}}label")
        if label is not None and (label.text or "").strip().casefold() == "views":
            parent = item
            break
    folder = _el(parent, "item")
    _lang_string(folder, "label", CREATED_FOLDER)
    for v in created:
        _el(folder, "item", identifierRef=v.xmi_identifier)


def _build_views(
    parent: ET._Element,
    views: list[View],
    xmi_id_map: dict[tuple, str],
    view_xmi_map: dict[int, str],
    omit_open_lines: bool = False,
    open_lines: list[Connection] | None = None,
    origin_ref: str | None = None,
) -> None:
    if not views:
        return
    views_el = _el(parent, "views")
    diagrams_el = _el(views_el, "diagrams")

    # The created views (BL-56) after the source's
    for view in sorted(views, key=lambda v: (v.origin == "created", v.sort_order)):
        attrs: dict[str, str] = {"identifier": view.xmi_identifier}
        if view.viewpoint is not None:
            attrs["viewpoint"] = view.viewpoint
        if view.viewpoint_ref is not None:
            attrs["viewpointRef"] = view.viewpoint_ref
        view_el = _el(diagrams_el, "view", **attrs)
        view_el.set(_XSI_TYPE, view.type)

        _lang_string(view_el, "name", view.name)
        _lang_string(view_el, "documentation", view.documentation)
        _add_properties(view_el, view.property_values)
        if origin_ref is not None and view.origin == "created":
            props_el = view_el.find(f"{{{_AM_NS}}}properties")
            if props_el is None:
                props_el = _el(view_el, "properties")
            _el(_el(props_el, "property", propertyDefinitionRef=origin_ref), "value").text = "created"

        node_xmi_map: dict[int, str] = {}

        def _index_nodes(nodes: list[Node]) -> None:
            for n in nodes:
                node_xmi_map[n.id] = n.xmi_identifier
                _index_nodes(n.children)

        top_level_nodes = [n for n in view.nodes if n.parent_node_id is None]
        _index_nodes(view.nodes)

        for node in sorted(top_level_nodes, key=lambda n: n.sort_order):
            _build_node(view_el, node, xmi_id_map, view_xmi_map)

        connection_xmi_map = {c.id: c.xmi_identifier for c in view.connections}
        omitted = connections_to_omit(view.connections) if omit_open_lines else set()
        for conn in sorted(view.connections, key=lambda c: (c.sort_order, c.id)):
            if open_lines is not None and is_open_line(conn):
                open_lines.append(conn)
            if conn.id in omitted:
                continue
            _build_connection(view_el, conn, xmi_id_map, node_xmi_map, connection_xmi_map, view_xmi_map)


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def export_to_bytes(
    model_id: int,
    db: Session,
    omit_open_lines: bool = False,
    open_lines: list[Connection] | None = None,
    include_created: bool = False,
) -> bytes:
    """
    Build an ArchiMate 3 XMI document for *model_id* and return its UTF-8
    byte representation.

    BL-56 (3.15.0): the views of the model's source only, unless
    *include_created*: then the created views too, in a folder of their own
    (CREATED_FOLDER) and with the property ORIGIN_PROPERTY = created.

    *open_lines*, when given, receives the lines without ends of the model's
    views, whether written or left out (*omit_open_lines*).

    All related entities are loaded with a single round of eager queries to
    avoid N+1 issues.

    Raises
    ------
    fastapi.HTTPException (404)
        If no model with *model_id* exists.
    """
    from fastapi import HTTPException, status

    # ------------------------------------------------------------------ load model
    model_obj: ArchimateModel | None = db.query(ArchimateModel).filter_by(id=model_id).first()
    if model_obj is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found.")

    # ------------------------------------------------------------------ eager-load children
    elements: list[Element] = (
        db.query(Element)
        .options(
            selectinload(Element.property_values).selectinload(PropertyValue.property_definition)
        )
        .filter_by(model_id=model_id)
        .order_by(Element.id)
        .all()
    )

    relationships: list[Relationship] = (
        db.query(Relationship)
        .options(
            selectinload(Relationship.property_values).selectinload(PropertyValue.property_definition),
        )
        .filter_by(model_id=model_id)
        .order_by(Relationship.id)
        .all()
    )

    propdefs: list[PropertyDefinition] = (
        db.query(PropertyDefinition)
        .filter_by(model_id=model_id)
        .order_by(PropertyDefinition.id)
        .all()
    )

    model_props: list[PropertyValue] = (
        db.query(PropertyValue)
        .options(selectinload(PropertyValue.property_definition))
        .filter_by(model_id=model_id)
        .all()
    )

    metadata_rows: list[ModelMetadata] = (
        db.query(ModelMetadata)
        .filter_by(model_id=model_id)
        .order_by(ModelMetadata.sort_order)
        .all()
    )

    # Organizations — load full tree via adjacency list (self-referential).
    organizations: list[Organization] = (
        db.query(Organization)
        .filter_by(model_id=model_id)
        .order_by(Organization.sort_order)
        .all()
    )
    _org_map: dict[int, Organization] = {o.id: o for o in organizations}
    for org in organizations:
        org.children = []  # reset to avoid stale ORM state
    for org in organizations:
        if org.parent_id is not None and org.parent_id in _org_map:
            _org_map[org.parent_id].children.append(org)

    # Views — load full node tree (self-referential) + connections + bendpoints.
    view_query = (
        db.query(View)
        .options(
            selectinload(View.property_values).selectinload(PropertyValue.property_definition),
            selectinload(View.connections).selectinload(Connection.bendpoints),
        )
        .filter_by(model_id=model_id)
    )
    if not include_created:
        view_query = view_query.filter(View.origin == "source")
    # 3.22.0: a recipe has no drawing, and the exchange format no place for its recipe
    view_query = view_query.filter(View.recipe.is_(None))
    views: list[View] = view_query.order_by(View.sort_order, View.id).all()
    created = [v for v in views if v.origin == "created"]
    origin_ref = None
    if created:
        known = next((d for d in propdefs if d.name == ORIGIN_PROPERTY), None)
        if known is None:
            known = PropertyDefinition(xmi_identifier=_ORIGIN_PROPERTY_ID, name=ORIGIN_PROPERTY, data_type="string")
            propdefs = [*propdefs, known]
        origin_ref = known.xmi_identifier
    if views:
        all_nodes: list[Node] = (
            db.query(Node)
            .filter(Node.view_id.in_([v.id for v in views]))
            .all()
        )
        _node_map: dict[int, Node] = {n.id: n for n in all_nodes}
        for n in all_nodes:
            n.children = []  # reset to avoid stale ORM state, same pattern as organizations
        for n in all_nodes:
            if n.parent_node_id is not None and n.parent_node_id in _node_map:
                _node_map[n.parent_node_id].children.append(n)
        # `view.nodes` (the ORM relationship) would issue a fresh, unfiltered
        # query per view; assign the pre-grouped in-memory list instead.
        for v in views:
            v.nodes = [n for n in all_nodes if n.view_id == v.id]

    # xmi_id lookup used by organizations (element, relationship and view
    # leaves), nodes (elementRef/conceptRef), and connections (relationshipRef).
    xmi_id_map: dict[tuple, str] = {}
    for el in elements:
        xmi_id_map[("element", el.id)] = el.xmi_identifier
    for rel in relationships:
        xmi_id_map[("relationship", rel.id)] = rel.xmi_identifier
    for view in views:
        xmi_id_map[("view", view.id)] = view.xmi_identifier

    view_xmi_map: dict[int, str] = {v.id: v.xmi_identifier for v in views}

    # ------------------------------------------------------------------ build XML tree
    root = ET.Element(f"{{{_AM_NS}}}model", nsmap=_NSMAP)
    root.set(
        _XSI_SCHEMA_LOCATION,
        _SCHEMA_LOCATION_DIAGRAM if views else _SCHEMA_LOCATION_MODEL,
    )
    root.set("identifier", model_obj.xmi_identifier)
    if model_obj.version:
        root.set("version", model_obj.version)

    _lang_string(root, "name", model_obj.name)
    _lang_string(root, "documentation", model_obj.documentation)

    # Model-level property values (output before <metadata> per XSD order)
    _add_properties(root, model_props)
    _build_metadata(root, metadata_rows)

    _build_elements(root, elements)
    _build_relationships(root, relationships, xmi_id_map)
    _build_organizations(root, organizations, xmi_id_map)
    if created:
        _build_created_folder(root, created)
    _build_property_definitions(root, propdefs)
    _build_views(root, views, xmi_id_map, view_xmi_map, omit_open_lines, open_lines, origin_ref)

    # ------------------------------------------------------------------ serialise
    return ET.tostring(
        root,
        xml_declaration=True,
        encoding="UTF-8",
        pretty_print=True,
    )
