"""
XMI import service — ArchiMate 3 Open Exchange Format (v3.1).

Public API
----------
import_from_bytes(xml_bytes, db, xsd_dir="", warnings=None, replace=False, ...) -> ArchimateModel
    Parse an XMI byte string and persist all entities in a single transaction.
    Raises fastapi.HTTPException on any parse / validation / integrity error.
    With replace=True, a model with the file's xmiIdentifier is replaced by
    the file's content in the same transaction (BL-33): it keeps its id, its
    revision grows by one, and everything in it is inserted anew (its ids may change).
    With dry_run=True the whole import runs and is then rolled back (BL-34).
    Models may share an identifier (BL-45): model_id says which one to
    replace, as_new imports a separate copy of a model that is already there.

Parse and insert order (FK dependency order)
--------------------------------------------
1. ArchimateModel         — root node; db.flush() to get PK
2. ModelMetadata          — needs model PK only
3. PropertyDefinitions    — needs model PK
4. Elements               — needs model PK
5. Relationships          — needs model PK + element/relationship PKs (source/target
                             may reference another relationship; resolved in
                             passes, order-independent)
6. PropertyValues         — needs propdef / element / relationship PKs
7. Views                  — needs model PK
8. Organizations          — needs model / element / relationship / view PKs
                             (self-referential); after the views, because a
                             folder item may reference a view
9. Nodes                  — needs view PK + element/relationship PKs (self-referential;
                             all views are created first so viewRef/drill-down targets
                             resolve regardless of document order)
10. Connections+Bendpoints — needs node PKs (built while inserting nodes) + relationship PKs;
                             a connection may end on another connection of its view, so
                             they are resolved in passes, order-independent
11. View-level PropertyValues — needs view PKs

Skipped items
-------------
A reference that cannot be resolved (an elementRef to nothing, a folder item
pointing nowhere, ...) does not fail the import: the item is skipped, the
reason is logged, and it is added to the `warnings` list the caller passed
in, so that the API can report what was left out.

Known, documented simplifications (see xmi_basic_db_description.md §4):
  - A full <viewpoints> catalog (concerns, stakeholders, allowed types, modeling
    notes) is not imported; only the resolved viewpoint/viewpointRef strings on
    each <view> are kept.
  - Only the first <viewRef> per node/connection is imported.
"""

from __future__ import annotations

import logging
import pathlib

from fastapi import HTTPException, status
from lxml import etree
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.models.archimate_model import ArchimateModel
from app.models.bendpoint import Bendpoint
from app.models.connection import Connection
from app.models.element import Element
from app.models.model_link import ModelLink
from app.models.model_metadata import ModelMetadata
from app.models.node import Node
from app.models.organization import Organization
from app.models.property_definition import PropertyDefinition
from app.models.property_value import PropertyValue
from app.models.relationship import Relationship
from app.models.view import View
from app.services import change_log, created_views, rules
from app.services.model_identity import IdentifierConflict, describe, models_with_identifier

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# XML namespace constants
# ---------------------------------------------------------------------------

_AM_NS = "http://www.opengroup.org/xsd/archimate/3.0/"
_XSI_NS = "http://www.w3.org/2001/XMLSchema-instance"
_XML_NS = "http://www.w3.org/XML/1998/namespace"
_AM = f"{{{_AM_NS}}}"    # Clark-notation prefix for ArchiMate namespace
_XSI = f"{{{_XSI_NS}}}"  # Clark-notation prefix for xsi namespace
_XML = f"{{{_XML_NS}}}"  # Clark-notation prefix for xml namespace (xml:lang)

# archimate3_Diagram.xsd <xs:include>s archimate3_View.xsd, which in turn
# <xs:include>s archimate3_Model.xsd — so it is a strict superset of the base
# schema and can validate every file, whether or not it declares <views>.
_XSD_FILENAME = "archimate3_Diagram.xsd"
_DC_XSD_FILENAME = "dc.xsd"
_DC_NS = "http://purl.org/dc/elements/1.1/"

# archimate3_Model.xsd and dc.xsd import the xml: namespace (xml:lang) from
# w3.org. A local copy of the W3C schema is served instead, so building the
# schema never needs the network (an offline server would otherwise lose
# validation, silently).
_XML_XSD_FILENAME = "xml.xsd"
_XML_XSD_URLS = frozenset({
    "http://www.w3.org/2001/xml.xsd",
    "https://www.w3.org/2001/xml.xsd",
    "http://www.w3.org/2009/01/xml.xsd",
    "https://www.w3.org/2009/01/xml.xsd",
})


class _LocalXsdResolver(etree.Resolver):
    """Serve the W3C xml.xsd from the XSD directory; refuse any other remote schema."""

    def __init__(self, xsd_dir: pathlib.Path) -> None:
        super().__init__()
        self._xml_xsd = xsd_dir / _XML_XSD_FILENAME

    def resolve(self, system_url, public_id, context):  # noqa: ANN001, ANN201
        if system_url in _XML_XSD_URLS:
            if not self._xml_xsd.is_file():
                raise OSError(f"{self._xml_xsd} not found (the local copy of {system_url})")
            return self.resolve_filename(str(self._xml_xsd), context)
        if system_url and system_url.split(":", 1)[0].lower() in ("http", "https", "ftp"):
            raise OSError(f"remote schema {system_url} is not loaded (no network access)")
        return None


# ---------------------------------------------------------------------------
# XSD schema cache (loaded once per process)
# ---------------------------------------------------------------------------

_xsd_schema: etree.XMLSchema | None = None
_xsd_load_attempted: bool = False


def _get_xsd_schema(xsd_dir: str) -> etree.XMLSchema | None:
    """
    Load (and cache) a combined XSD schema covering the ArchiMate namespace
    (via archimate3_Diagram.xsd, a superset of archimate3_Model.xsd) plus the
    Dublin Core namespace (dc.xsd), so <metadata> blocks using Dublin Core
    validate correctly under the Model.xsd "any" wildcard's
    processContents="strict" rule. Returns None if not available.

    Known limitation: a <metadata> block using a vocabulary OTHER than Dublin
    Core will still fail strict validation, since only dc.xsd is registered
    here. See api/IMPROVEMENTS.md.
    """
    global _xsd_schema, _xsd_load_attempted
    if _xsd_load_attempted:
        return _xsd_schema
    _xsd_load_attempted = True
    if not xsd_dir:
        return None

    diagram_path = pathlib.Path(xsd_dir) / _XSD_FILENAME
    dc_path = pathlib.Path(xsd_dir) / _DC_XSD_FILENAME
    if not diagram_path.is_file():
        logger.warning("XSD file not found at %s — validation disabled.", diagram_path)
        return None

    try:
        diagram_uri = diagram_path.resolve().as_uri()
        combined_xsd = f"""<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema"
            targetNamespace="{_AM_NS}"
            xmlns="{_AM_NS}"
            elementFormDefault="qualified">
            <xs:include schemaLocation="{diagram_uri}"/>
        """
        if dc_path.is_file():
            dc_uri = dc_path.resolve().as_uri()
            combined_xsd += f'<xs:import namespace="{_DC_NS}" schemaLocation="{dc_uri}"/>\n'
        else:
            logger.warning("dc.xsd not found at %s — Dublin Core <metadata> content will fail strict validation.", dc_path)
        combined_xsd += "</xs:schema>"

        parser = etree.XMLParser(no_network=True)
        parser.resolvers.add(_LocalXsdResolver(pathlib.Path(xsd_dir).resolve()))
        schema_doc = etree.fromstring(combined_xsd.encode(), parser)
        _xsd_schema = etree.XMLSchema(schema_doc)
        logger.info("Loaded combined ArchiMate + Dublin Core XSD from %s", xsd_dir)
    except Exception as exc:  # pragma: no cover
        logger.warning("Failed to load XSD from %s: %s — validation disabled.", xsd_dir, exc)
    return _xsd_schema


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _warn(warnings: list[str], message: str, *args: object) -> None:
    """Log something the import left out, and record it for the caller."""
    logger.warning(message, *args)
    warnings.append(message % args if args else message)


def _child_text(elem: etree._Element, local_name: str) -> str | None:
    """Return the text of the first matching child element, or None."""
    child = elem.find(f"{_AM}{local_name}")
    if child is None:
        return None
    text = (child.text or "").strip()
    return text if text else None


def _xsi_type(elem: etree._Element) -> str:
    """
    Extract the xsi:type attribute and strip any namespace prefix.
    e.g. 'archimate:BusinessActor' → 'BusinessActor'
         'BusinessActor'           → 'BusinessActor'
    """
    raw = elem.get(f"{_XSI}type", "")
    return raw.split(":")[-1] if ":" in raw else raw


def _bool_attr(elem: etree._Element, attr: str) -> bool | None:
    val = elem.get(attr)
    if val is None:
        return None
    return val.lower() == "true"


def _int_attr(elem: etree._Element, attr: str, default: int = 0) -> int:
    val = elem.get(attr)
    return int(val) if val is not None else default


def _optional_int_attr(elem: etree._Element, attr: str) -> int | None:
    val = elem.get(attr)
    return int(val) if val is not None else None


# ---------------------------------------------------------------------------
# Section parsers — each returns a list of ORM objects (NOT yet added to db)
# ---------------------------------------------------------------------------

def _parse_model(root: etree._Element) -> dict:
    """Extract model-level scalar fields."""
    return {
        "xmi_identifier": root.get("identifier", ""),
        "version": root.get("version"),
        "name": _child_text(root, "name") or "",
        "documentation": _child_text(root, "documentation"),
    }


def _parse_property_definitions(root: etree._Element) -> list[dict]:
    """
    Parse <propertyDefinitions><propertyDefinition ...> elements.
    Returns list of field-dicts (model_id not yet known).
    """
    result: list[dict] = []
    for pd in root.findall(f"{_AM}propertyDefinitions/{_AM}propertyDefinition"):
        result.append({
            "xmi_identifier": pd.get("identifier", ""),
            "name": _child_text(pd, "name") or pd.get("identifier", ""),
            "data_type": pd.get("type", "string"),
        })
    return result


def _refuse_twin_property_names(propdef_dicts: list[dict]) -> None:
    """T10 (3.12.0): a model's property definitions have different names (the database holds them to it)."""
    seen: dict[str, str] = {}
    for pd in propdef_dicts:
        if pd["name"] in seen:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                f"The file has two property definitions named '{pd['name']}' ({seen[pd['name']]} and "
                f"{pd['xmi_identifier']}); a model's property definitions must have different names.")
        seen[pd["name"]] = pd["xmi_identifier"]


def _parse_elements(root: etree._Element) -> list[dict]:
    """
    Parse <elements><element ...> blocks.
    Returns list of field-dicts (model_id not yet known).
    """
    result: list[dict] = []
    for el in root.findall(f"{_AM}elements/{_AM}element"):
        result.append({
            "xmi_identifier": el.get("identifier", ""),
            "type": _xsi_type(el),
            # Nullable: Grouping, Location, AndJunction, OrJunction don't
            # require <name> per the XSD (see xmi-basic-description.md §2).
            "name": _child_text(el, "name"),
            "documentation": _child_text(el, "documentation"),
            "_props": _parse_props(el),  # inline property values
        })
    return result


def _parse_relationships(root: etree._Element) -> list[dict]:
    """
    Parse <relationships><relationship ...> blocks.
    source/target are XMI identifiers; they are resolved to PKs during insert.
    """
    result: list[dict] = []
    for rel in root.findall(f"{_AM}relationships/{_AM}relationship"):
        result.append({
            "xmi_identifier": rel.get("identifier", ""),
            "type": _xsi_type(rel),
            "source_xmi": rel.get("source", ""),
            "target_xmi": rel.get("target", ""),
            "name": _child_text(rel, "name"),
            "documentation": _child_text(rel, "documentation"),
            # Type-specific optional attributes
            "access_type": rel.get("accessType"),
            "influence_modifier": rel.get("modifier"),
            "is_directed": _bool_attr(rel, "isDirected"),
            "_props": _parse_props(rel),
        })
    return result


def _parse_props(owner: etree._Element) -> list[dict]:
    """
    Parse <properties><property propertyDefinitionRef="..."><value>...</value>...

    A single <property> may contain multiple <value> children — e.g. one per
    language (see xmi-basic-description.md §5.2). Each <value> becomes its
    own dict sharing the same propdef_xmi, carrying its own xml:lang.
    """
    result: list[dict] = []
    for prop in owner.findall(f"{_AM}properties/{_AM}property"):
        propdef_xmi = prop.get("propertyDefinitionRef", "")
        val_els = prop.findall(f"{_AM}value")
        if not val_els:
            result.append({"propdef_xmi": propdef_xmi, "value": "", "lang": None})
            continue
        for val_el in val_els:
            result.append({
                "propdef_xmi": propdef_xmi,
                "value": val_el.text or "",
                "lang": val_el.get(f"{_XML}lang"),
            })
    return result


def _parse_root_props(root: etree._Element) -> list[dict]:
    """Parse the top-level <properties> block (model-level property values)."""
    return _parse_props(root)


# ---------------------------------------------------------------------------
# Metadata parser
# ---------------------------------------------------------------------------

def _serialize_children(elem: etree._Element, exclude_tags: set[str]) -> str:
    """Serialize all child elements of *elem* except those with a tag in
    *exclude_tags*, concatenated as a single XML fragment string."""
    parts = [
        etree.tostring(child, encoding="unicode")
        for child in elem
        if child.tag not in exclude_tags
    ]
    return "".join(parts)


def _parse_metadata(root: etree._Element) -> list[dict]:
    """
    Parse the optional <metadata> element (see xmi-basic-description.md §6).

    Two content models are supported:
      - Inline: <schema>/<schemaversion>/any-namespace content directly
        inside <metadata> — normalized to a single implicit block.
      - Wrapped: one or more <schemaInfo> blocks, each with its own
        <schema>/<schemaversion>/content.
    """
    metadata_el = root.find(f"{_AM}metadata")
    if metadata_el is None:
        return []

    exclude = {f"{_AM}schema", f"{_AM}schemaversion"}
    schema_info_blocks = metadata_el.findall(f"{_AM}schemaInfo")
    blocks = schema_info_blocks if schema_info_blocks else [metadata_el]

    result: list[dict] = []
    for block in blocks:
        result.append({
            "schema_name": _child_text(block, "schema"),
            "schema_version": _child_text(block, "schemaversion"),
            "content": _serialize_children(block, exclude),
        })
    return result


# ---------------------------------------------------------------------------
# Views / nodes / connections parsers
# ---------------------------------------------------------------------------

def _parse_style(style_el: etree._Element | None) -> dict:
    """Parse <style> into the flat column dict shared by Node and Connection.
    Returns {} if style_el is None (leaves all style columns at their default)."""
    if style_el is None:
        return {}
    cols: dict = {}

    line_color = style_el.find(f"{_AM}lineColor")
    if line_color is not None:
        cols["line_color_r"] = _int_attr(line_color, "r")
        cols["line_color_g"] = _int_attr(line_color, "g")
        cols["line_color_b"] = _int_attr(line_color, "b")
        cols["line_color_a"] = _optional_int_attr(line_color, "a")

    fill_color = style_el.find(f"{_AM}fillColor")
    if fill_color is not None:
        cols["fill_color_r"] = _int_attr(fill_color, "r")
        cols["fill_color_g"] = _int_attr(fill_color, "g")
        cols["fill_color_b"] = _int_attr(fill_color, "b")
        cols["fill_color_a"] = _optional_int_attr(fill_color, "a")

    font = style_el.find(f"{_AM}font")
    if font is not None:
        cols["font_name"] = font.get("name")
        size = font.get("size")
        cols["font_size"] = float(size) if size is not None else None
        cols["font_style"] = font.get("style")
        font_color = font.find(f"{_AM}color")
        if font_color is not None:
            cols["font_color_r"] = _int_attr(font_color, "r")
            cols["font_color_g"] = _int_attr(font_color, "g")
            cols["font_color_b"] = _int_attr(font_color, "b")
            cols["font_color_a"] = _optional_int_attr(font_color, "a")

    line_width = style_el.get("lineWidth")
    if line_width is not None:
        cols["line_width"] = int(line_width)

    return cols


def _parse_node(node_el: etree._Element) -> dict:
    """Parse one <node> (does not recurse — caller handles nested <node> children)."""
    label_el = node_el.find(f"{_AM}label")
    doc_el = node_el.find(f"{_AM}documentation")
    view_ref_el = node_el.find(f"{_AM}viewRef")

    return {
        "xmi_identifier": node_el.get("identifier", ""),
        "type": _xsi_type(node_el),
        "x": _int_attr(node_el, "x"),
        "y": _int_attr(node_el, "y"),
        "w": _int_attr(node_el, "w"),
        "h": _int_attr(node_el, "h"),
        "element_ref_xmi": node_el.get("elementRef"),
        "concept_ref_xmi": node_el.get("conceptRef"),
        "xpath_part": node_el.get("xpathPart"),
        "label": (label_el.text or "").strip() if label_el is not None else None,
        "documentation": (doc_el.text or "").strip() if doc_el is not None else None,
        # Only the first <viewRef> is imported (see module docstring).
        "view_ref_xmi": view_ref_el.get("ref") if view_ref_el is not None else None,
        "style": _parse_style(node_el.find(f"{_AM}style")),
        "_children": node_el.findall(f"{_AM}node"),
    }


def _parse_connection(conn_el: etree._Element) -> dict:
    """Parse one <connection>, including its ordered <bendpoint> waypoints."""
    label_el = conn_el.find(f"{_AM}label")
    doc_el = conn_el.find(f"{_AM}documentation")
    view_ref_el = conn_el.find(f"{_AM}viewRef")
    source_att_el = conn_el.find(f"{_AM}sourceAttachment")
    target_att_el = conn_el.find(f"{_AM}targetAttachment")

    return {
        "xmi_identifier": conn_el.get("identifier", ""),
        "type": _xsi_type(conn_el),
        "source_xmi": conn_el.get("source"),
        "target_xmi": conn_el.get("target"),
        "relationship_ref_xmi": conn_el.get("relationshipRef"),
        "label": (label_el.text or "").strip() if label_el is not None else None,
        "documentation": (doc_el.text or "").strip() if doc_el is not None else None,
        "source_attachment": (
            (_int_attr(source_att_el, "x"), _int_attr(source_att_el, "y"))
            if source_att_el is not None else None
        ),
        "target_attachment": (
            (_int_attr(target_att_el, "x"), _int_attr(target_att_el, "y"))
            if target_att_el is not None else None
        ),
        "view_ref_xmi": view_ref_el.get("ref") if view_ref_el is not None else None,
        "style": _parse_style(conn_el.find(f"{_AM}style")),
        "bendpoints": [
            (_int_attr(bp, "x"), _int_attr(bp, "y"))
            for bp in conn_el.findall(f"{_AM}bendpoint")
        ],
    }


def _parse_views(root: etree._Element, warnings: list[str]) -> list[dict]:
    """
    Parse <views><diagrams><view>...</view></diagrams></views>.

    A <viewpoints> catalog, if present, is intentionally NOT imported (see
    module docstring) — a warning is logged so the omission is visible.
    """
    views_el = root.find(f"{_AM}views")
    if views_el is None:
        return []

    if views_el.find(f"{_AM}viewpoints") is not None:
        _warn(
            warnings,
            "Model declares a <viewpoints> catalog; full viewpoint definitions "
            "(concerns, stakeholders, allowed element/relationship types, modeling "
            "notes) are not imported — only the resolved viewpoint/viewpointRef "
            "strings on each <view> are kept."
        )

    diagrams_el = views_el.find(f"{_AM}diagrams")
    if diagrams_el is None:
        return []

    result: list[dict] = []
    for view_el in diagrams_el.findall(f"{_AM}view"):
        result.append({
            "xmi_identifier": view_el.get("identifier", ""),
            "type": _xsi_type(view_el) or "Diagram",
            "name": _child_text(view_el, "name") or view_el.get("identifier", ""),
            "documentation": _child_text(view_el, "documentation"),
            "viewpoint": view_el.get("viewpoint"),
            "viewpoint_ref": view_el.get("viewpointRef"),
            "_props": _parse_props(view_el),
            "_nodes": view_el.findall(f"{_AM}node"),
            "_connections": view_el.findall(f"{_AM}connection"),
        })
    return result


# ---------------------------------------------------------------------------
# Organization tree parser
# ---------------------------------------------------------------------------

def _collect_org_items(
    items: list[etree._Element],
    model_id: int,
    parent_id: int | None,
    xmi_to_element: dict[str, int],
    xmi_to_relationship: dict[str, int],
    xmi_to_view: dict[str, int],
    sort_start: int,
    db: Session,
    warnings: list[str],
) -> None:
    """
    Recursively insert Organization rows from <item> elements.
    Uses db.flush() after each row to obtain the PK for child nesting.
    """
    for i, item in enumerate(items):
        identifier = item.get("identifier")
        identifier_ref = item.get("identifierRef")

        label = (_child_text(item, "label") or "").strip() or None
        documentation = _child_text(item, "documentation")

        # Resolve reference (leaf node): an element, a relationship or a view.
        ref_element_id: int | None = None
        ref_relationship_id: int | None = None
        ref_view_id: int | None = None
        if identifier_ref:
            if identifier_ref in xmi_to_element:
                ref_element_id = xmi_to_element[identifier_ref]
            elif identifier_ref in xmi_to_relationship:
                ref_relationship_id = xmi_to_relationship[identifier_ref]
            elif identifier_ref in xmi_to_view:
                ref_view_id = xmi_to_view[identifier_ref]
            else:
                _warn(
                    warnings,
                    "Organization identifierRef '%s' not found in elements, relationships or views — skipped.",
                    identifier_ref,
                )
                continue  # Skip dangling reference

        org = Organization(
            model_id=model_id,
            parent_id=parent_id,
            xmi_identifier=identifier or identifier_ref,
            label=label,
            documentation=documentation,
            sort_order=sort_start + i,
            ref_element_id=ref_element_id,
            ref_relationship_id=ref_relationship_id,
            ref_view_id=ref_view_id,
        )
        db.add(org)
        db.flush()  # get org.id before recursing into children

        # Recurse for child items
        child_items = item.findall(f"{_AM}item")
        if child_items:
            _collect_org_items(
                child_items,
                model_id=model_id,
                parent_id=org.id,
                xmi_to_element=xmi_to_element,
                xmi_to_relationship=xmi_to_relationship,
                xmi_to_view=xmi_to_view,
                sort_start=0,
                db=db,
                warnings=warnings,
            )


# ---------------------------------------------------------------------------
# Node / connection tree insertion
# ---------------------------------------------------------------------------

def _insert_nodes(
    node_elems: list[etree._Element],
    *,
    model_id: int,
    view_id: int,
    parent_node_id: int | None,
    xmi_to_element: dict[str, int],
    xmi_to_relationship: dict[str, int],
    xmi_to_view: dict[str, int],
    xmi_to_node: dict[str, int],
    sort_start: int,
    db: Session,
    warnings: list[str],
) -> None:
    """Recursively insert Node rows, mirroring _collect_org_items' pattern."""
    for i, node_el in enumerate(node_elems):
        parsed = _parse_node(node_el)

        element_ref_id = None
        if parsed["element_ref_xmi"]:
            element_ref_id = xmi_to_element.get(parsed["element_ref_xmi"])
            if element_ref_id is None:
                _warn(
                    warnings,
                    "Node '%s' elementRef '%s' not found among imported elements — skipped.",
                    parsed["xmi_identifier"], parsed["element_ref_xmi"],
                )
                continue

        concept_ref_element_id = None
        concept_ref_relationship_id = None
        if parsed["concept_ref_xmi"]:
            if parsed["concept_ref_xmi"] in xmi_to_element:
                concept_ref_element_id = xmi_to_element[parsed["concept_ref_xmi"]]
            elif parsed["concept_ref_xmi"] in xmi_to_relationship:
                concept_ref_relationship_id = xmi_to_relationship[parsed["concept_ref_xmi"]]
            else:
                _warn(
                    warnings,
                    "Node '%s' conceptRef '%s' not found in elements or relationships — reference dropped.",
                    parsed["xmi_identifier"], parsed["concept_ref_xmi"],
                )

        view_ref_id = xmi_to_view.get(parsed["view_ref_xmi"]) if parsed["view_ref_xmi"] else None
        if parsed["view_ref_xmi"] and view_ref_id is None:
            _warn(
                warnings,
                "Node '%s' viewRef '%s' not found among imported views — reference dropped.",
                parsed["xmi_identifier"], parsed["view_ref_xmi"],
            )

        node_obj = Node(
            model_id=model_id,
            view_id=view_id,
            parent_node_id=parent_node_id,
            xmi_identifier=parsed["xmi_identifier"],
            type=parsed["type"],
            x=parsed["x"], y=parsed["y"], w=parsed["w"], h=parsed["h"],
            element_ref_id=element_ref_id,
            concept_ref_element_id=concept_ref_element_id,
            concept_ref_relationship_id=concept_ref_relationship_id,
            xpath_part=parsed["xpath_part"],
            label=parsed["label"],
            documentation=parsed["documentation"],
            view_ref_id=view_ref_id,
            sort_order=sort_start + i,
            **parsed["style"],
        )
        db.add(node_obj)
        db.flush()
        xmi_to_node[parsed["xmi_identifier"]] = node_obj.id

        if parsed["_children"]:
            _insert_nodes(
                parsed["_children"],
                model_id=model_id,
                view_id=view_id,
                parent_node_id=node_obj.id,
                xmi_to_element=xmi_to_element,
                xmi_to_relationship=xmi_to_relationship,
                xmi_to_view=xmi_to_view,
                xmi_to_node=xmi_to_node,
                sort_start=0,
                db=db,
                warnings=warnings,
            )


def _insert_connections(
    conn_elems: list[etree._Element],
    *,
    model_id: int,
    view_id: int,
    xmi_to_node: dict[str, int],
    xmi_to_relationship: dict[str, int],
    relationship_ends: dict[int, tuple[int | None, int | None]],
    xmi_to_view: dict[str, int],
    db: Session,
    warnings: list[str],
) -> None:
    """
    Insert the connections of one view.

    A connection's source/target is a node or another connection of the same
    view (the XSD's key scope is the view). A connection that ends on another
    one may be declared before or after it, so they are resolved in passes,
    like relationships: each pass inserts what is resolvable now, until a pass
    makes no progress. What is left has a dangling end or is part of a cycle.

    `relationship_ends` maps a relationship PK to the PKs of the relationships
    at its (source, target), None where that end is an element. It is used to
    check that an attached connection draws a relationship that is attached to
    the referenced connection's relationship.
    """
    xmi_to_connection: dict[str, int] = {}
    connection_relationship: dict[int, int | None] = {}

    pending: list[tuple[int, dict]] = []
    for i, conn_el in enumerate(conn_elems):
        parsed = _parse_connection(conn_el)

        relationship_ref_id = None
        if parsed["relationship_ref_xmi"]:
            relationship_ref_id = xmi_to_relationship.get(parsed["relationship_ref_xmi"])
            if relationship_ref_id is None:
                _warn(
                    warnings,
                    "Connection '%s' relationshipRef '%s' not found — skipped.",
                    parsed["xmi_identifier"], parsed["relationship_ref_xmi"],
                )
                continue
        parsed["relationship_ref_id"] = relationship_ref_id

        if parsed["type"] != "Line" and (
            not parsed["source_xmi"] or not parsed["target_xmi"] or relationship_ref_id is None
        ):
            _warn(
                warnings,
                "Connection '%s' (type=%s) is missing source/target/relationshipRef — skipped.",
                parsed["xmi_identifier"], parsed["type"],
            )
            continue
        pending.append((i, parsed))

    def resolve(xmi: str | None) -> tuple[bool, int | None, int | None]:
        """(resolved, node PK, connection PK) for one end."""
        if not xmi:
            return True, None, None
        if xmi in xmi_to_node:
            return True, xmi_to_node[xmi], None
        if xmi in xmi_to_connection:
            return True, None, xmi_to_connection[xmi]
        return False, None, None

    progressed = True
    while pending and progressed:
        progressed = False
        still_pending: list[tuple[int, dict]] = []
        for i, parsed in pending:
            source_ok, source_node_id, source_connection_id = resolve(parsed["source_xmi"])
            target_ok, target_node_id, target_connection_id = resolve(parsed["target_xmi"])
            if not (source_ok and target_ok):
                still_pending.append((i, parsed))
                continue

            relationship_ref_id = parsed["relationship_ref_id"]
            if relationship_ref_id is not None:
                ends = relationship_ends.get(relationship_ref_id, (None, None))
                for end, attached_to, expected in (
                    ("source", source_connection_id, ends[0]),
                    ("target", target_connection_id, ends[1]),
                ):
                    if attached_to is not None and connection_relationship.get(attached_to) != expected:
                        _warn(
                            warnings,
                            "Connection '%s' is attached at its %s to a connection that does not draw "
                            "the %s of relationship '%s' — kept as drawn.",
                            parsed["xmi_identifier"], end, end, parsed["relationship_ref_xmi"],
                        )

            view_ref_id = xmi_to_view.get(parsed["view_ref_xmi"]) if parsed["view_ref_xmi"] else None
            if parsed["view_ref_xmi"] and view_ref_id is None:
                _warn(
                    warnings,
                    "Connection '%s' viewRef '%s' not found among imported views — reference dropped.",
                    parsed["xmi_identifier"], parsed["view_ref_xmi"],
                )

            conn_obj = Connection(
                model_id=model_id,
                view_id=view_id,
                xmi_identifier=parsed["xmi_identifier"],
                type=parsed["type"],
                source_node_id=source_node_id,
                target_node_id=target_node_id,
                source_connection_id=source_connection_id,
                target_connection_id=target_connection_id,
                relationship_ref_id=relationship_ref_id,
                label=parsed["label"],
                documentation=parsed["documentation"],
                source_attachment_x=parsed["source_attachment"][0] if parsed["source_attachment"] else None,
                source_attachment_y=parsed["source_attachment"][1] if parsed["source_attachment"] else None,
                target_attachment_x=parsed["target_attachment"][0] if parsed["target_attachment"] else None,
                target_attachment_y=parsed["target_attachment"][1] if parsed["target_attachment"] else None,
                view_ref_id=view_ref_id,
                # The position in the document, not the order of insertion, so
                # that the export writes the connections in their original order.
                sort_order=i,
                **parsed["style"],
            )
            conn_obj.bendpoints = [
                Bendpoint(x=bx, y=by, sort_order=j)
                for j, (bx, by) in enumerate(parsed["bendpoints"])
            ]
            db.add(conn_obj)
            db.flush()
            xmi_to_connection[parsed["xmi_identifier"]] = conn_obj.id
            connection_relationship[conn_obj.id] = relationship_ref_id
            progressed = True
        pending = still_pending

    for _, parsed in pending:
        _warn(
            warnings,
            "Connection '%s': source '%s' or target '%s' not found among the nodes and connections "
            "of its view, or the connections form a cycle — skipped.",
            parsed["xmi_identifier"], parsed["source_xmi"], parsed["target_xmi"],
        )


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def _plain(value):
    return getattr(value, "value", value)


def _snapshot(db: Session, model_id: int) -> dict[str, dict[str, dict]]:
    """BL-36: what a replace compares, by kind and XMI identifier."""
    props: dict[tuple[str, int], dict[str, str]] = {}
    rows = (db.query(PropertyValue, PropertyDefinition.name)
            .join(PropertyDefinition, PropertyValue.property_definition_id == PropertyDefinition.id)
            .filter(PropertyDefinition.model_id == model_id))
    for value, name in rows:
        for kind, column in (("element", "element_id"), ("relationship", "relationship_id"), ("view", "view_id")):
            owner = getattr(value, column)
            if owner is not None:
                key = f"{name} ({value.lang})" if value.lang else name
                props.setdefault((kind, owner), {})[key] = value.value
    elements = db.query(Element).filter(Element.model_id == model_id).all()
    relationships = db.query(Relationship).filter(Relationship.model_id == model_id).all()
    element_xmi = {e.id: e.xmi_identifier for e in elements}
    relationship_xmi = {r.id: r.xmi_identifier for r in relationships}

    def end(element_id, relationship_id):
        return element_xmi.get(element_id) if element_id is not None else relationship_xmi.get(relationship_id)

    return {
        "elements": {e.xmi_identifier: {"type": _plain(e.type), "name": e.name, "documentation": e.documentation,
                                        "properties": props.get(("element", e.id), {})} for e in elements},
        "relationships": {r.xmi_identifier: {
            "type": _plain(r.type), "name": r.name, "documentation": r.documentation,
            "source": end(r.source_element_id, r.source_relationship_id),
            "target": end(r.target_element_id, r.target_relationship_id),
            "properties": props.get(("relationship", r.id), {})} for r in relationships},
        # The source's views only: created views are kept apart (BL-56, changes["createdViews"])
        "views": {v.xmi_identifier: {"name": v.name, "documentation": v.documentation,
                                     "properties": props.get(("view", v.id), {})}
                  for v in db.query(View).filter(View.model_id == model_id, View.origin == created_views.SOURCE)},
    }


def _compare(old: dict[str, dict[str, dict]], new: dict[str, dict[str, dict]]) -> dict[str, dict]:
    """BL-36: added, removed and kept by XMI identifier, with types and names, and what differs in the kept ones."""
    def item(xmi: str, d: dict) -> dict:
        return {"xmiIdentifier": xmi, "type": d.get("type"), "name": d.get("name")}

    out = {}
    for kind in old:
        o, n = old[kind], new[kind]
        changed = []
        for xmi in sorted(o.keys() & n.keys()):
            fields = {}
            for field in o[xmi]:
                before, after = o[xmi][field], n[xmi].get(field)
                if field == "properties":
                    names = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
                    if names:
                        fields[field] = {"before": {k: before[k] for k in names if k in before},
                                         "after": {k: after[k] for k in names if k in after}}
                elif before != after:
                    fields[field] = {"before": before, "after": after}
            if fields:
                changed.append({**item(xmi, n[xmi]), "fields": fields})
        added, removed = sorted(n.keys() - o.keys()), sorted(o.keys() - n.keys())
        out[kind] = {"added": added, "removed": removed, "kept": len(o.keys() & n.keys()),
                     "addedItems": [item(x, n[x]) for x in added], "removedItems": [item(x, o[x]) for x in removed],
                     "changed": changed}
    return out


class EditsWouldBeUndone(HTTPException):
    """BL-57 (3.16.0): 409 for a replace that would undo edits made through the API; `undoes` says which."""

    def __init__(self, model: ArchimateModel, undoes: dict) -> None:
        who = ", ".join(undoes["users"]) or "someone"
        super().__init__(
            status.HTTP_409_CONFLICT,
            f"Model {model.id} '{model.name}' was changed {undoes['count']} time(s) through the API since its last "
            f"import (by {who}); replacing it from the file undoes those changes. Export it first if they matter, "
            "and send overwriteChanges=true to replace it anyway.",
        )
        self.undoes = undoes


def import_from_bytes(xml_bytes: bytes, db: Session, *args, **kwargs) -> ArchimateModel:
    """
    See _import_from_bytes. MU-16 (3.11.0): the import is one entry of the record of changes, not one per
    concept it inserts or deletes.
    """
    with change_log.quiet(db):
        return _import_from_bytes(xml_bytes, db, *args, **kwargs)


def _import_from_bytes(
    xml_bytes: bytes,
    db: Session,
    xsd_dir: str = "",
    warnings: list[str] | None = None,
    replace: bool = False,
    expected_revision: int | None = None,
    changes: dict | None = None,
    dry_run: bool = False,
    allow_linked: bool = False,
    model_id: int | None = None,
    as_new: bool = False,
    overwrite_changes: bool = False,
) -> ArchimateModel:
    """
    Parse *xml_bytes* as an ArchiMate 3 XMI document and persist all entities
    to the database in a single transaction.

    Parameters
    ----------
    xml_bytes : bytes
        Raw XML content of the uploaded file.
    db : Session
        An open SQLAlchemy session.  The caller is responsible for rollback
        on failure.
    xsd_dir : str
        Directory that contains archimate3_Model.xsd.
        Pass empty string (default) to skip XSD validation.
    allow_linked : bool
        Whether *replace* may replace a model linked to an .archimate file
        (BL-42): only the update from that file may; the link is kept.
    warnings : list[str] | None
        If given, a message is appended for every item the import skipped or
        every reference it dropped. They are logged in any case.
    replace : bool
        Replace the model that has the file's xmiIdentifier, if there is one:
        its content is deleted and the file's content imported in the same
        transaction, so a failure leaves the old version as it was. The model
        keeps its id and its revision grows by one. Without such a model the
        file is imported as a new one. When several models have the
        identifier, *model_id* must say which one (else 409 with candidates).
    model_id : int | None
        With *replace* or *expected_revision*: the model to replace. It must
        have the file's identifier (else 409).
    as_new : bool
        Import the file as a separate model even when models with its
        identifier exist; without it such a plain import is refused (409,
        with the models as candidates). Not with *replace*.
    expected_revision : int | None
        With *replace*: refuse (412) unless the model exists and is at this
        revision, so that changes made since the caller last looked are not
        overwritten unnoticed.
    changes : dict | None
        If given and a model was replaced, filled with what changed: for
        "elements", "relationships" and "views", the XMI identifiers that were
        "added" and "removed" (sorted) and the number "kept"; since 3.10.0
        (BL-36) also "addedItems" and "removedItems" with types and names,
        and "changed": the kept ones whose type, name, documentation,
        properties or ends differ.
    overwrite_changes : bool
        BL-57 (3.16.0): with *replace*, a model that is not linked and was changed through the API since its
        last import is replaced only with this; else 409 (EditsWouldBeUndone) with what would be undone. A
        dry run reports it in *changes* ("undoes") either way. The update of a linked model is not concerned.
    dry_run : bool
        Run the whole import, checks and warnings included, then roll it back
        instead of committing: nothing is stored. Returns a model that is not
        in the session: the one that would be stored, with the id of the
        model it would replace, or id None for a new model.

    Returns
    -------
    ArchimateModel
        The newly created (and committed) model ORM object.

    Raises
    ------
    fastapi.HTTPException
        - 422 for XML parse errors or XSD validation failures.
        - 409 when models with the file's identifier exist (without *replace*
          or *as_new*), or several do and *model_id* does not say which one.
        - 412 when *expected_revision* does not match.
        - 400 for logical errors (missing source/target element references).
    """

    if warnings is None:
        warnings = []

    # ------------------------------------------------------------------ parse XML
    try:
        root = etree.fromstring(xml_bytes)
    except etree.XMLSyntaxError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"XML parse error: {exc}",
        ) from exc

    # Verify root element namespace
    if not root.tag.startswith(_AM):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"Root element namespace must be '{_AM_NS}', "
                f"got '{root.tag}'."
            ),
        )

    # ------------------------------------------------------------------ XSD validation
    if xsd_dir:
        schema = _get_xsd_schema(xsd_dir)
        if schema is not None:
            if not schema.validate(root):
                errors = [str(e) for e in schema.error_log]
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"XSD validation failed: {'; '.join(errors[:5])}",
                )

    # ------------------------------------------------------------------ extract data
    model_fields = _parse_model(root)
    metadata_dicts = _parse_metadata(root)
    propdef_dicts = _parse_property_definitions(root)
    _refuse_twin_property_names(propdef_dicts)
    element_dicts = _parse_elements(root)
    relationship_dicts = _parse_relationships(root)
    root_prop_dicts = _parse_root_props(root)
    org_items = root.findall(f"{_AM}organizations/{_AM}item")
    view_dicts = _parse_views(root, warnings)

    # ------------------------------------------------------------------ the models with the identifier
    identifier = model_fields["xmi_identifier"]
    replacing = replace or expected_revision is not None
    if as_new and replacing:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "asNew imports a separate model; it cannot be combined with replace or expectedRevision.",
        )
    if model_id is not None and not replacing:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, "modelId says which model to replace; it needs replace=true.",
        )
    if model_id is not None:
        target = db.query(ArchimateModel).filter(ArchimateModel.id == model_id).with_for_update().one_or_none()
        if target is None:
            db.rollback()
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"Model {model_id} not found.")
        if target.xmi_identifier != identifier:
            db.rollback()
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"The file holds the model '{identifier}', not '{target.xmi_identifier}' (model {model_id}).",
            )
        candidates = [target]
    else:
        candidates = models_with_identifier(db, identifier, lock=replacing)
    if len(candidates) > 1 and replacing:
        db.rollback()
        raise IdentifierConflict(
            f"{len(candidates)} models have xmiIdentifier '{identifier}': {describe(candidates)}. "
            "Say which one to replace with modelId.",
            candidates, model_fields["name"],
        )
    if candidates and not replace and not as_new:
        db.rollback()
        raise IdentifierConflict(
            f"A model with xmiIdentifier '{identifier}' already exists: {describe(candidates)}. "
            "Replace it (replace=true) or import the file as a separate model (asNew=true).",
            candidates, model_fields["name"],
        )

    # ------------------------------------------------------------------ replace: the old version
    old_ids: dict[str, dict[str, dict]] | None = None  # BL-36: the snapshot of the model replaced
    kept_views: list[dict] = []  # BL-56: the created views of the model replaced
    keep: dict = {}
    kept_link: dict | None = None
    if replacing:
        existing = candidates[0] if candidates else None
        if expected_revision is not None and (existing is None or existing.revision != expected_revision):
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_412_PRECONDITION_FAILED,
                detail=(
                    f"No model with xmiIdentifier '{model_fields['xmi_identifier']}' exists."
                    if existing is None else
                    f"Model {existing.id} is at revision {existing.revision}, not {expected_revision}."
                ),
            )
        if replace and existing is not None:
            old_ids = _snapshot(db, existing.id)
            kept_views = created_views.keep(db, existing.id)
            keep = {"id": existing.id, "revision": existing.revision + 1}
            link = db.get(ModelLink, existing.id)
            if link is not None and not allow_linked:
                db.rollback()
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"Model {existing.id} is linked to '{link.path}' and is updated from that file; "
                        "unlink it first to replace it with another one."
                    ),
                )
            if link is None:
                # BL-57: a model mastered here is not overwritten by a file unasked
                undoes = change_log.edits_since_import(db, existing.id)
                if undoes["count"]:
                    if changes is not None:
                        changes["undoes"] = undoes
                    if not overwrite_changes and not dry_run:
                        db.rollback()
                        raise EditsWouldBeUndone(existing, undoes)
            if link is not None:
                # The link goes with the model; it is inserted again below.
                kept_link = {c.name: getattr(link, c.name) for c in ModelLink.__table__.columns}
                db.expunge(link)
            # Everything the model owns goes with it (ON DELETE CASCADE). The
            # new version is inserted under the same id, in the same transaction.
            db.expunge(existing)
            db.execute(delete(ArchimateModel).where(ArchimateModel.id == keep["id"]))

    # ------------------------------------------------------------------ insert: model
    model_obj = ArchimateModel(**model_fields, **keep)
    db.add(model_obj)
    db.flush()  # populate model_obj.id

    model_id = model_obj.id  # from here on: the model being imported
    if kept_link is not None:
        db.add(ModelLink(**kept_link))
    # BL-56: the created views first, under their old ids; their content once the source's is in
    adopted = created_views.restore_views(db, model_id, kept_views, {d["xmi_identifier"] for d in view_dicts})

    # ------------------------------------------------------------------ insert: metadata
    for i, md in enumerate(metadata_dicts):
        db.add(ModelMetadata(
            model_id=model_id,
            schema_name=md["schema_name"],
            schema_version=md["schema_version"],
            content=md["content"],
            sort_order=i,
        ))

    # ------------------------------------------------------------------ insert: property definitions
    # Build xmi_id → DB id map for later FK resolution.
    xmi_to_propdef: dict[str, int] = {}
    for pd_dict in propdef_dicts:
        pd_obj = PropertyDefinition(
            model_id=model_id,
            xmi_identifier=pd_dict["xmi_identifier"],
            name=pd_dict["name"],
            data_type=pd_dict["data_type"],
        )
        db.add(pd_obj)
        db.flush()
        xmi_to_propdef[pd_dict["xmi_identifier"]] = pd_obj.id

    # ------------------------------------------------------------------ insert: elements
    xmi_to_element: dict[str, int] = {}
    elem_prop_queue: list[tuple[int, list[dict]]] = []  # (element_id, prop_dicts)

    for el_dict in element_dicts:
        el_obj = Element(
            model_id=model_id,
            xmi_identifier=el_dict["xmi_identifier"],
            type=el_dict["type"],
            name=el_dict["name"],
            documentation=el_dict["documentation"],
        )
        db.add(el_obj)
        db.flush()
        xmi_to_element[el_dict["xmi_identifier"]] = el_obj.id
        if el_dict["_props"]:
            elem_prop_queue.append((el_obj.id, el_dict["_props"]))

    # ------------------------------------------------------------------ insert: relationships
    #
    # source/target are plain xs:IDREF in the XSD — a relationship may point to
    # another relationship, not just an element (see xmi-basic-description.md
    # §3). Resolve in passes rather than one top-to-bottom loop: a relationship
    # referencing another relationship as its source/target may appear before
    # or after it in the document, so repeatedly insert whatever is currently
    # resolvable until a full pass makes no progress. What's left after that is
    # either a genuinely missing reference or a source/target cycle.
    xmi_to_relationship: dict[str, int] = {}
    rel_prop_queue: list[tuple[int, list[dict]]] = []

    pending = list(relationship_dicts)
    progressed = True
    while pending and progressed:
        progressed = False
        still_pending = []
        for rel_dict in pending:
            source_element_id = xmi_to_element.get(rel_dict["source_xmi"])
            source_relationship_id = xmi_to_relationship.get(rel_dict["source_xmi"])
            target_element_id = xmi_to_element.get(rel_dict["target_xmi"])
            target_relationship_id = xmi_to_relationship.get(rel_dict["target_xmi"])
            if (source_element_id is None and source_relationship_id is None) or (
                target_element_id is None and target_relationship_id is None
            ):
                still_pending.append(rel_dict)
                continue
            rel_obj = Relationship(
                model_id=model_id,
                xmi_identifier=rel_dict["xmi_identifier"],
                type=rel_dict["type"],
                source_element_id=source_element_id,
                source_relationship_id=source_relationship_id,
                target_element_id=target_element_id,
                target_relationship_id=target_relationship_id,
                name=rel_dict["name"],
                documentation=rel_dict["documentation"],
                access_type=rel_dict["access_type"],
                influence_modifier=rel_dict["influence_modifier"],
                is_directed=rel_dict["is_directed"],
            )
            db.add(rel_obj)
            db.flush()
            xmi_to_relationship[rel_dict["xmi_identifier"]] = rel_obj.id
            if rel_dict["_props"]:
                rel_prop_queue.append((rel_obj.id, rel_dict["_props"]))
            progressed = True
        pending = still_pending

    if pending:
        bad = pending[0]
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Relationship '{bad['xmi_identifier']}': "
                f"source '{bad['source_xmi']}' or target '{bad['target_xmi']}' "
                "not found among imported elements/relationships, or forms a "
                "source/target reference cycle."
            ),
        )

    # BL-51: relationships ArchiMate does not allow between the types of their ends, as
    # RELATIONSHIP_RULES says: the import is refused (strict), or each gives a warning.
    element_type = {d["xmi_identifier"]: d["type"] for d in element_dicts}

    def end(xmi: str) -> str:
        return element_type.get(xmi, rules.RELATIONSHIP)  # every end is inserted by now: an element or a relationship

    rules.judge_import(settings.relationship_rules, [
        rules.violation(d["type"], end(d["source_xmi"]), end(d["target_xmi"]), d["xmi_identifier"])
        for d in relationship_dicts if not rules.is_allowed(d["type"], end(d["source_xmi"]), end(d["target_xmi"]))
    ], warnings)

    # ------------------------------------------------------------------ insert: property values

    def _insert_props(
        prop_dicts: list[dict],
        *,
        model_id: int | None = None,
        element_id: int | None = None,
        relationship_id: int | None = None,
        view_id: int | None = None,
    ) -> None:
        for pd in prop_dicts:
            propdef_id = xmi_to_propdef.get(pd["propdef_xmi"])
            if propdef_id is None:
                _warn(
                    warnings,
                    "Property references unknown propertyDefinitionRef '%s' — skipped.",
                    pd["propdef_xmi"],
                )
                continue
            db.add(PropertyValue(
                property_definition_id=propdef_id,
                value=pd["value"],
                lang=pd.get("lang"),
                model_id=model_id,
                element_id=element_id,
                relationship_id=relationship_id,
                view_id=view_id,
            ))

    # Model-level properties
    _insert_props(root_prop_dicts, model_id=model_id)

    # Element properties
    for el_id, props in elem_prop_queue:
        _insert_props(props, element_id=el_id)

    # Relationship properties
    for rel_id, props in rel_prop_queue:
        _insert_props(props, relationship_id=rel_id)

    if root_prop_dicts or elem_prop_queue or rel_prop_queue:
        db.flush()

    # ------------------------------------------------------------------ insert: views
    # Pass 1: create all views first, so node/connection viewRef (drill-down)
    # targets resolve regardless of document order or cross-view references.
    xmi_to_view: dict[str, int] = {}
    view_prop_queue: list[tuple[int, list[dict]]] = []
    for i, view_dict in enumerate(view_dicts):
        view_obj = View(
            model_id=model_id,
            xmi_identifier=view_dict["xmi_identifier"],
            type=view_dict["type"],
            name=view_dict["name"],
            documentation=view_dict["documentation"],
            viewpoint=view_dict["viewpoint"],
            viewpoint_ref=view_dict["viewpoint_ref"],
            sort_order=i,
        )
        db.add(view_obj)
        db.flush()
        xmi_to_view[view_dict["xmi_identifier"]] = view_obj.id
        if view_dict["_props"]:
            view_prop_queue.append((view_obj.id, view_dict["_props"]))

    # ------------------------------------------------------------------ insert: organizations
    # After the views exist: a folder item may reference a view.
    if org_items:
        _collect_org_items(
            org_items,
            model_id=model_id,
            parent_id=None,
            xmi_to_element=xmi_to_element,
            xmi_to_relationship=xmi_to_relationship,
            xmi_to_view=xmi_to_view,
            sort_start=0,
            db=db,
            warnings=warnings,
        )

    # Pass 2: nodes for every view (builds the global xmi_to_node map used by
    # connections in pass 3, including any theoretical cross-view references).
    xmi_to_node: dict[str, int] = {}
    for view_dict in view_dicts:
        view_id = xmi_to_view[view_dict["xmi_identifier"]]
        _insert_nodes(
            view_dict["_nodes"],
            model_id=model_id,
            view_id=view_id,
            parent_node_id=None,
            xmi_to_element=xmi_to_element,
            xmi_to_relationship=xmi_to_relationship,
            xmi_to_view=xmi_to_view,
            xmi_to_node=xmi_to_node,
            sort_start=0,
            db=db,
            warnings=warnings,
        )

    # Pass 3: connections + bendpoints for every view.
    relationship_ends = {
        xmi_to_relationship[d["xmi_identifier"]]: (
            xmi_to_relationship.get(d["source_xmi"]),
            xmi_to_relationship.get(d["target_xmi"]),
        )
        for d in relationship_dicts
        if d["xmi_identifier"] in xmi_to_relationship
    }
    for view_dict in view_dicts:
        view_id = xmi_to_view[view_dict["xmi_identifier"]]
        _insert_connections(
            view_dict["_connections"],
            model_id=model_id,
            view_id=view_id,
            xmi_to_node=xmi_to_node,
            xmi_to_relationship=xmi_to_relationship,
            relationship_ends=relationship_ends,
            xmi_to_view=xmi_to_view,
            db=db,
            warnings=warnings,
        )

    # Pass 4: view-level properties.
    for view_pk, props in view_prop_queue:
        _insert_props(props, view_id=view_pk)

    if view_prop_queue:
        db.flush()

    # ------------------------------------------------------------------ the created views (BL-56)
    affected = created_views.restore_content(db, model_id, kept_views, adopted)
    created_report = created_views.report(kept_views, adopted, affected) if old_ids is not None else None
    warnings.extend(created_views.warnings_of(adopted, affected))

    # ------------------------------------------------------------------ dry run: roll back
    if dry_run:
        if old_ids is not None and changes is not None:
            changes.update(_compare(old_ids, _snapshot(db, model_obj.id)))
            changes["createdViews"] = created_report
        would_be = ArchimateModel(
            id=keep.get("id"), revision=keep.get("revision", 0),
            **{k: getattr(model_obj, k) for k in ("xmi_identifier", "version", "name", "documentation")},
        )
        would_be.__dict__["dry_run_master"] = "file" if kept_link is not None else "api"  # BL-58
        db.rollback()
        logger.info(
            "Dry run of %s model '%s': %d elements, %d relationships, %d views, %d warnings; rolled back.",
            "replacing" if old_ids is not None else "importing", would_be.name,
            len(xmi_to_element), len(xmi_to_relationship), len(xmi_to_view), len(warnings),
        )
        return would_be

    # ------------------------------------------------------------------ commit
    new_snapshot = _snapshot(db, model_obj.id) if old_ids is not None and changes is not None else None
    compared = _compare(old_ids, new_snapshot) if new_snapshot is not None else None
    counts = {"elements": len(xmi_to_element), "relationships": len(xmi_to_relationship), "views": len(xmi_to_view)}
    if old_ids is not None:
        summary = {kind: {"added": len(c["added"]), "removed": len(c["removed"]), "changed": len(c["changed"])}
                   for kind, c in compared.items()} if compared else {}
        change_log.note(db, "replace", model_obj, after={**counts, **({"changes": summary} if summary else {}),
                                                         **({"undid": changes["undoes"]["count"]}
                                                            if changes and changes.get("undoes") else {}),
                                                         "createdViews": {"kept": created_report["kept"],
                                                                          "adopted": len(adopted),
                                                                          "affected": len(affected)},
                                                         "warnings": len(warnings or [])})
    else:
        change_log.note(db, "import", model_obj, after={**counts, "warnings": len(warnings or [])})
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Database integrity error during import: {exc.orig}",
        ) from exc

    db.refresh(model_obj)
    if compared is not None:
        changes.update(compared)
        changes["createdViews"] = created_report
    logger.info(
        "%s model '%s' (id=%d): %d elements, %d relationships, %d propdefs, "
        "%d metadata blocks, %d views, %d warnings.",
        "Replaced" if old_ids is not None else "Imported",
        model_obj.name,
        model_obj.id,
        len(xmi_to_element),
        len(xmi_to_relationship),
        len(xmi_to_propdef),
        len(metadata_dicts),
        len(xmi_to_view),
        len(warnings),
    )
    return model_obj
