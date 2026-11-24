"""
BL-56 (3.15.0): created views, the first writes over a read-only source (CREATED_VIEWS.md).

A view is a *source view* (origin 'source': it came from the model's file, by an import, a replace
or the update of a linked model) or a *created view* (origin 'created': made through the API).

* No client changes what a source view shows; a change to its nodes, connections, content or properties is
  refused with 409 (app/auth.py, the changes service). A copy of it is a created view (`basedOn`).
  3.23.0: on a model mastered here (not linked to a file) a source view may be renamed (name, documentation,
  viewpoint) and deleted: refuse_source_change().
* A created view may be written on a linked model too: the one exception to its read-only rule.
* It shows the model's elements and relationships, notes and groups, and may link to other views
  (drill-down); it is not filed in the folder tree, which an update rebuilds.
* An update from the source keeps the created views (keep() before it, restore_views() and
  restore_content() during it): each is pointed back at the new versions of what it shows, by XMI
  identifier. What the new version no longer has is taken out and listed in the view's `lost`; a view
  the file itself now holds (same XMI identifier) is *adopted*: the source's wins.
* An export holds only source views, unless `include=created` (xmi_export.py).
* 3.22.0: a created view may be a *recipe*: no drawing, but the recipe of a generated diagram as the
  ArchiMate Browser's links carry it (`recipe`); clean_recipe() says what one may hold. It has no
  content, and an export leaves it out (the exchange format has no place for it).
"""

from __future__ import annotations

import datetime
import uuid
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app import context
from app.models.bendpoint import Bendpoint
from app.models.connection import Connection
from app.models.element import Element
from app.models.node import Node
from app.models.property_definition import PropertyDefinition
from app.models.property_value import PropertyValue
from app.models.relationship import Relationship
from app.models.view import View
from app.schemas.enums import ConnectionType, NodeType
from app.schemas.style import style_to_columns
from app.schemas.view import ViewContentIn
from app.services import change_log

SOURCE, CREATED = "source", "created"


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


def new_identifier() -> str:
    """An XMI identifier like the ones Archi makes."""
    return f"id-{uuid.uuid4().hex}"


# ---------------------------------------------------------------------------
# The rules
# ---------------------------------------------------------------------------

def source_message(view: View) -> str:
    return (f"View '{view.name}' ({view.id}) comes from the model's source and cannot be changed here; "
            "save a copy of it (a created view) to change it.")


def refuse_source(view: View) -> None:
    """409 for a change to a source view."""
    if view.origin != CREATED:
        raise HTTPException(status.HTTP_409_CONFLICT, source_message(view))


# 3.23.0: on a model mastered here, a source view is renamed and deleted like any item; what it shows stays
SOURCE_RENAMABLE = {"name", "documentation", "viewpoint"}


def refuse_source_change(db: Session, view: View, fields=None) -> None:
    """
    3.23.0: a source view may be renamed (`fields` within SOURCE_RENAMABLE) or deleted (`fields` None) on a
    model mastered here; on a model linked to a file it comes from that file and is changed there (409). What a
    source view shows (its nodes, connections, content) is never changed: refuse_source().
    """
    if view.origin == CREATED:
        return
    from app.auth import linked_conflict
    from app.models.model_link import ModelLink

    link = db.query(ModelLink.path).filter(ModelLink.model_id == view.model_id).first()
    if link is not None:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"View '{view.name}' ({view.id}) comes from the file model {view.model_id} is linked to "
                            f"('{link.path}'): rename or delete it there. " + linked_conflict(view.model_id, link.path).detail)
    extra = set(fields or ()) - SOURCE_RENAMABLE
    if fields is not None and extra:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"View '{view.name}' ({view.id}) comes from the model's source: its name, documentation "
                            f"and viewpoint may change, not {', '.join(sorted(extra))}.")


def refuse_filing(view: View) -> None:
    """409 for filing a created view in a folder: the folder tree is the source's, rebuilt by every update."""
    if view.origin == CREATED:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"View '{view.name}' ({view.id}) is a created view; created views are not filed in "
                            "the model's folders, which an update from the source rebuilds.")


# 3.22.0: recipes
RECIPE_MAX = 8000
# What a recipe leaves out of a Browser link: the model (the recipe belongs to one) and what is selected
_NOT_IN_RECIPE = {"model", "element", "relationship", "view", "folder", "vn"}


def clean_recipe(text: str | None) -> str:
    """
    A recipe as it is stored: the parameters of a Browser link (a whole link, '#…' or the parameters),
    without model=, the selection and vn=; it must name a generated diagram (d=, not a stored view).
    The parameters are kept as written (their encoding too), in their order. 422 when it is not one.
    """
    raw = (text or "").strip()
    if "#" in raw:
        raw = raw.split("#", 1)[1]
    parts = [p for p in raw.split("&") if p and p.split("=", 1)[0] not in _NOT_IN_RECIPE]
    keys = [p.split("=", 1)[0] for p in parts]
    d = next((p.split("=", 1)[1] for p in parts if p.startswith("d=")), "")
    if not d:
        raise _invalid("A recipe is the link of a generated diagram: it needs d= (what the diagram draws).")
    if d.startswith("v~") or d.startswith("v%7E") or d.startswith("v%7e"):
        raise _invalid("A recipe draws a generated diagram; a stored view (d=v~…) is opened as itself.")
    if len(set(keys)) != len(keys):
        raise _invalid("A recipe names each parameter once.")
    recipe = "&".join(parts)
    if len(recipe) > RECIPE_MAX:
        raise _invalid(f"A recipe is at most {RECIPE_MAX} characters long.")
    return recipe


def recipe_message(view: View) -> str:
    return (f"View '{view.name}' ({view.id}) is a recipe: it has no drawing, only the recipe of a generated "
            "diagram (recipe); change the recipe instead.")


def refuse_recipe(view: View) -> None:
    """409 for content written to a recipe."""
    if view.recipe is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, recipe_message(view))


def check_recipe_change(view: View, recipe) -> str:
    """The new recipe of a view (an update that sets `recipe`): only a recipe has one, and keeps one."""
    if view.recipe is None:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            f"View '{view.name}' ({view.id}) is not a recipe; a recipe is made as one (POST with recipe).")
    return clean_recipe(recipe)


def stamp(view: View) -> None:
    """A view made through the API: created, by whom and when."""
    view.origin = CREATED
    view.created_by = context.current().user
    view.created_at = _now()
    view.content_revision = 0


# ---------------------------------------------------------------------------
# Writing the content of a created view
# ---------------------------------------------------------------------------

def _invalid(message: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, message)


def clear_content(db: Session, view: View) -> None:
    """The view's nodes and connections go (bendpoints with them, by the foreign keys)."""
    db.execute(delete(Connection).where(Connection.view_id == view.id))
    db.execute(delete(Node).where(Node.view_id == view.id))
    db.expire(view, ["nodes", "connections"])


def write_content(db: Session, model_id: int, view: View, content: ViewContentIn) -> dict[str, int]:
    """
    Insert the nodes and connections of `content` into the (empty) created view. Every element and
    relationship must be in the model; a connection drawing a relationship must join what shows the
    relationship's own source and target. 422 for the first that does not.
    """
    element_ids = {n.element_id for n in content.nodes if n.element_id is not None}
    view_ids = {n.view_id for n in content.nodes if n.view_id is not None}
    known_views = set(db.execute(select(View.id).where(
        View.model_id == model_id, View.id.in_(view_ids))).scalars()) if view_ids else set()
    relationship_ids = {c.relationship_id for c in content.connections if c.relationship_id is not None}
    known_elements = set(db.execute(select(Element.id).where(
        Element.model_id == model_id, Element.id.in_(element_ids))).scalars()) if element_ids else set()
    ends: dict[int, tuple] = {r.id: r for r in db.execute(select(
        Relationship.id, Relationship.source_element_id, Relationship.source_relationship_id,
        Relationship.target_element_id, Relationship.target_relationship_id).where(
        Relationship.model_id == model_id, Relationship.id.in_(relationship_ids)))} if relationship_ids else {}

    nodes: dict[str, Node] = {}
    for i, n in enumerate(content.nodes):
        what = f"Node '{n.ref}'"
        if n.ref in nodes:
            raise _invalid(f"{what}: the ref is given twice.")
        if n.parent_ref is not None and n.parent_ref not in nodes:
            raise _invalid(f"{what}: parentRef '{n.parent_ref}' is not a node earlier in the list.")
        if n.type == NodeType.Element:
            if n.element_id is None:
                raise _invalid(f"{what}: elementId is required for an Element node.")
            if n.element_id not in known_elements:
                raise _invalid(f"{what}: the model has no element {n.element_id}.")
        elif n.element_id is not None:
            raise _invalid(f"{what}: elementId is for Element nodes; this one is '{n.type.value}'.")
        if n.view_id is not None and n.view_id not in known_views:
            raise _invalid(f"{what}: the model has no view {n.view_id}.")
        node = Node(model_id=model_id, view_id=view.id, xmi_identifier=n.xmi_identifier or new_identifier(),
                    type=n.type.value, x=n.x, y=n.y, w=n.w, h=n.h, element_ref_id=n.element_id,
                    label=n.label, documentation=n.documentation, view_ref_id=n.view_id, sort_order=i,
                    parent_node_id=nodes[n.parent_ref].id if n.parent_ref is not None else None,
                    **style_to_columns(n.style))
        db.add(node)
        db.flush()
        nodes[n.ref] = node

    connections: dict[str, Connection] = {}
    for i, c in enumerate(content.connections):
        what = f"Connection {i + 1}" + (f" ('{c.ref}')" if c.ref else "")
        if c.ref is not None and (c.ref in connections or c.ref in nodes):
            raise _invalid(f"{what}: the ref is given twice.")
        sides = {}
        for side, ref in (("source", c.source_ref), ("target", c.target_ref)):
            if ref in nodes:
                sides[side] = ("node", nodes[ref])
            elif ref in connections:
                sides[side] = ("connection", connections[ref])
            else:
                raise _invalid(f"{what}: {side}Ref '{ref}' is not a node or a connection earlier in the list.")
        if c.type == ConnectionType.Line:
            if c.relationship_id is not None:
                raise _invalid(f"{what}: a Line draws no relationship.")
        else:
            if c.relationship_id is None:
                raise _invalid(f"{what}: relationshipId is required unless the type is Line.")
            r = ends.get(c.relationship_id)
            if r is None:
                raise _invalid(f"{what}: the model has no relationship {c.relationship_id}.")
            for side, (kind, obj) in sides.items():
                want_element = r.source_element_id if side == "source" else r.target_element_id
                want_relationship = r.source_relationship_id if side == "source" else r.target_relationship_id
                shows = obj.element_ref_id if kind == "node" else obj.relationship_ref_id
                if (kind == "node" and (want_element is None or shows != want_element)) or (
                        kind == "connection" and (want_relationship is None or shows != want_relationship)):
                    want = f"element {want_element}" if want_element is not None else f"relationship {want_relationship}"
                    raise _invalid(f"{what}: the {side} of relationship {c.relationship_id} is {want}; "
                                   f"{side}Ref '{c.source_ref if side == 'source' else c.target_ref}' does not show it.")
        conn = Connection(
            model_id=model_id, view_id=view.id, xmi_identifier=c.xmi_identifier or new_identifier(), type=c.type.value,
            relationship_ref_id=c.relationship_id, label=c.label, documentation=c.documentation, sort_order=i,
            source_node_id=sides["source"][1].id if sides["source"][0] == "node" else None,
            source_connection_id=sides["source"][1].id if sides["source"][0] == "connection" else None,
            target_node_id=sides["target"][1].id if sides["target"][0] == "node" else None,
            target_connection_id=sides["target"][1].id if sides["target"][0] == "connection" else None,
            source_attachment_x=c.source_attachment.x if c.source_attachment else None,
            source_attachment_y=c.source_attachment.y if c.source_attachment else None,
            target_attachment_x=c.target_attachment.x if c.target_attachment else None,
            target_attachment_y=c.target_attachment.y if c.target_attachment else None,
            **style_to_columns(c.style))
        conn.bendpoints = [Bendpoint(x=b.x, y=b.y, sort_order=j) for j, b in enumerate(c.bendpoints)]
        db.add(conn)
        db.flush()
        if c.ref is not None:
            connections[c.ref] = conn
    return {"nodes": len(content.nodes), "connections": len(content.connections)}


def save_content(db: Session, model_id: int, view: View, content: ViewContentIn, op: str = "updateContent") -> dict:
    """
    Replace what a created view shows, as one entry of the record of changes (not one per node), and
    clear its `lost`: whoever saves it has seen what the last update took out.
    """
    refuse_recipe(view)
    with change_log.quiet(db):
        clear_content(db, view)
        counts = write_content(db, model_id, view, content)
        view.lost = None
        view.content_revision = (view.content_revision or 0) + 1
        db.flush()
    change_log.note_item(db, op, view, after=counts)
    return counts


# ---------------------------------------------------------------------------
# Updates from the source: keeping the created views
# ---------------------------------------------------------------------------

def _columns(obj, skip: set[str]) -> dict[str, Any]:
    return {c.name: getattr(obj, c.name) for c in obj.__table__.columns if c.name not in skip}


def keep(db: Session, model_id: int) -> list[dict]:
    """Before an update: each created view with what it shows by XMI identifier, since the ids will change."""
    views = db.query(View).filter(View.model_id == model_id, View.origin == CREATED).order_by(View.id).all()
    if not views:
        return []
    elements = {e.id: e for e in db.query(Element.id, Element.xmi_identifier, Element.type, Element.name).filter(
        Element.model_id == model_id)}
    relationships = {r.id: r for r in db.query(Relationship.id, Relationship.xmi_identifier, Relationship.type,
                                               Relationship.name).filter(Relationship.model_id == model_id)}
    all_views = {v.id: v for v in db.query(View.id, View.xmi_identifier, View.name).filter(View.model_id == model_id)}

    def opens(view_id: int | None) -> dict | None:
        v = all_views.get(view_id) if view_id is not None else None
        return {"kind": "view", "xmiIdentifier": v.xmi_identifier, "type": None, "name": v.name} if v else None

    def concept(kind: str, row) -> dict:
        return {"kind": kind, "xmiIdentifier": row.xmi_identifier, "type": getattr(row.type, "value", row.type),
                "name": row.name}

    kept = []
    loaded: list = list(views)
    for v in views:
        nodes = []
        for n in db.query(Node).filter(Node.view_id == v.id).order_by(Node.id):
            loaded.append(n)
            nodes.append({
                **_columns(n, {"model_id", "view_id", "view_ref_id"}),
                "element": concept("element", elements[n.element_ref_id]) if n.element_ref_id else None,
                "concept": (concept("element", elements[n.concept_ref_element_id]) if n.concept_ref_element_id
                            else concept("relationship", relationships[n.concept_ref_relationship_id])
                            if n.concept_ref_relationship_id else None),
                "opens": opens(n.view_ref_id),
            })
        connections = []
        for c in db.query(Connection).filter(Connection.view_id == v.id).order_by(Connection.id):
            loaded += [c, *c.bendpoints]
            connections.append({
                **_columns(c, {"model_id", "view_id", "view_ref_id"}),
                "relationship": concept("relationship", relationships[c.relationship_ref_id]) if c.relationship_ref_id else None,
                "bendpoints": [(b.x, b.y) for b in sorted(c.bendpoints, key=lambda b: b.sort_order)],
                "opens": opens(c.view_ref_id),
            })
        properties = [(p.property_definition.name, p.property_definition.data_type, p.value, p.lang)
                      for p in v.property_values]
        loaded += v.property_values
        kept.append({"view": _columns(v, {"model_id"}), "nodes": nodes, "connections": connections,
                     "properties": properties})
    # Out of the session: the rows go with the model, and the views come back under the same ids
    for obj in loaded:
        if obj in db:
            db.expunge(obj)
    return kept


def restore_views(db: Session, model_id: int, kept: list[dict], source_views: set[str]) -> list[dict]:
    """
    Right after the model's row is inserted again, before the source's views: the created views under
    their old ids, so that links to them keep working. One the file now holds is adopted, not restored.
    Returns the adopted ones.
    """
    adopted = []
    for k in kept:
        v = k["view"]
        if v["xmi_identifier"] in source_views:
            adopted.append({"id": v["id"], "xmiIdentifier": v["xmi_identifier"], "name": v["name"]})
            continue
        db.add(View(model_id=model_id, **v))
    if kept:
        db.flush()
    return adopted


def restore_content(db: Session, model_id: int, kept: list[dict], adopted: list[dict]) -> list[dict]:
    """
    After the source's content is in: the nodes, connections and properties of the created views,
    pointed at the new ids by XMI identifier. Returns, for each view that lost something, what it lost.
    """
    gone = {a["id"] for a in adopted}
    todo = [k for k in kept if k["view"]["id"] not in gone]
    if not todo:
        return []
    element_of = dict(db.execute(select(Element.xmi_identifier, Element.id).where(Element.model_id == model_id)).all())
    rels = {r.xmi_identifier: r for r in db.execute(select(
        Relationship.xmi_identifier, Relationship.id, Relationship.source_element_id, Relationship.source_relationship_id,
        Relationship.target_element_id, Relationship.target_relationship_id).where(Relationship.model_id == model_id))}
    relationship_of = {x: r.id for x, r in rels.items()}
    ends = {r.id: r for r in rels.values()}
    used_nodes = set(db.execute(select(Node.xmi_identifier).where(Node.model_id == model_id)).scalars())
    used_connections = set(db.execute(select(Connection.xmi_identifier).where(Connection.model_id == model_id)).scalars())
    definitions = {d.name: d for d in db.query(PropertyDefinition).filter(PropertyDefinition.model_id == model_id)}
    view_of = dict(db.execute(select(View.xmi_identifier, View.id).where(View.model_id == model_id)).all())
    when = _now().isoformat(timespec="seconds")
    affected = []
    for k in todo:
        view = db.get(View, k["view"]["id"])
        lost: list[dict] = []

        def lose(item: dict, reason: str) -> None:
            entry = {**item, "reason": reason, "time": when}
            if entry not in lost:
                lost.append(entry)

        # nodes: a node whose element (or label's concept) is gone goes; its children move up to its parent
        old = {n["id"]: n for n in k["nodes"]}
        keep_node: dict[int, dict] = {}
        for n in k["nodes"]:
            if n["element"] is not None and n["element"]["xmiIdentifier"] not in element_of:
                lose(n["element"], "gone")
            elif n["concept"] is not None and n["concept"]["xmiIdentifier"] not in (
                    element_of if n["concept"]["kind"] == "element" else relationship_of):
                lose(n["concept"], "gone")
            else:
                keep_node[n["id"]] = n

        def link(item: dict) -> int | None:
            """The id of the view a node or connection opens, now; a view that went is lost, the node stays."""
            if item["opens"] is None:
                return None
            if item["opens"]["xmiIdentifier"] not in view_of:
                lose(item["opens"], "gone")
                return None
            return view_of[item["opens"]["xmiIdentifier"]]

        def parent(n: dict) -> int | None:
            p = n["parent_node_id"]
            while p is not None and p not in keep_node:
                p = old[p]["parent_node_id"] if p in old else None
            return p

        new_node: dict[int, Node] = {}
        pending = list(keep_node.values())
        while pending:  # parents first
            later = []
            for n in pending:
                p = parent(n)
                if p is not None and p not in new_node:
                    later.append(n)
                    continue
                values = {c: v for c, v in n.items() if c not in ("id", "element", "concept", "opens", "parent_node_id",
                                                                   "element_ref_id", "concept_ref_element_id",
                                                                   "concept_ref_relationship_id")}
                if values["xmi_identifier"] in used_nodes:
                    values["xmi_identifier"] = new_identifier()
                used_nodes.add(values["xmi_identifier"])
                concept = n["concept"]
                node = Node(model_id=model_id, view_id=view.id, **values, view_ref_id=link(n),
                            parent_node_id=new_node[p].id if p is not None else None,
                            element_ref_id=element_of[n["element"]["xmiIdentifier"]] if n["element"] else None,
                            concept_ref_element_id=element_of[concept["xmiIdentifier"]]
                            if concept and concept["kind"] == "element" else None,
                            concept_ref_relationship_id=relationship_of[concept["xmiIdentifier"]]
                            if concept and concept["kind"] == "relationship" else None)
                db.add(node)
                db.flush()
                new_node[n["id"]] = node
            if len(later) == len(pending):
                break
            pending = later

        # connections: one whose relationship is gone, whose relationship now has other ends, or whose end
        # went, goes too; in passes, since a connection may end on another
        new_conn: dict[int, Connection] = {}
        pending = list(k["connections"])
        while pending:
            later = []
            for c in pending:
                waiting = [c[f"{side}_connection_id"] for side in ("source", "target")
                           if c[f"{side}_connection_id"] is not None and c[f"{side}_connection_id"] not in new_conn]
                if any(w in {x["id"] for x in pending} for w in waiting):
                    later.append(c)
                    continue
                rel = c["relationship"]
                if rel is not None and rel["xmiIdentifier"] not in relationship_of:
                    lose(rel, "gone")
                    continue
                sides = {}
                for side in ("source", "target"):
                    if c[f"{side}_node_id"] is not None:
                        sides[side] = ("node", new_node.get(c[f"{side}_node_id"]))
                    else:
                        sides[side] = ("connection", new_conn.get(c[f"{side}_connection_id"]))
                if any(obj is None for _, obj in sides.values()):
                    if rel is not None:
                        lose(rel, "end gone")
                    continue
                if rel is not None:
                    r = ends[relationship_of[rel["xmiIdentifier"]]]
                    fits = True
                    for side, (kind, obj) in sides.items():
                        want_element = r.source_element_id if side == "source" else r.target_element_id
                        want_relationship = r.source_relationship_id if side == "source" else r.target_relationship_id
                        shows = obj.element_ref_id if kind == "node" else obj.relationship_ref_id
                        if shows != (want_element if kind == "node" else want_relationship) or shows is None:
                            fits = False
                    if not fits:
                        lose(rel, "ends changed")
                        continue
                values = {f: v for f, v in c.items() if f not in (
                    "id", "relationship", "bendpoints", "opens", "relationship_ref_id", "source_node_id",
                    "target_node_id", "source_connection_id", "target_connection_id")}
                if values["xmi_identifier"] in used_connections:
                    values["xmi_identifier"] = new_identifier()
                used_connections.add(values["xmi_identifier"])
                conn = Connection(
                    model_id=model_id, view_id=view.id, **values, view_ref_id=link(c),
                    relationship_ref_id=relationship_of[rel["xmiIdentifier"]] if rel else None,
                    **{f"{side}_{kind}_id": obj.id for side, (kind, obj) in sides.items()})
                conn.bendpoints = [Bendpoint(x=x, y=y, sort_order=j) for j, (x, y) in enumerate(c["bendpoints"])]
                db.add(conn)
                db.flush()
                new_conn[c["id"]] = conn
            if len(later) == len(pending):
                break
            pending = later

        for name, data_type, value, lang in k["properties"]:
            definition = definitions.get(name)
            if definition is None:  # the file no longer defines it
                definition = PropertyDefinition(model_id=model_id, xmi_identifier=f"propid-{uuid.uuid4().hex}",
                                                name=name, data_type=data_type)
                db.add(definition)
                db.flush()
                definitions[name] = definition
            db.add(PropertyValue(property_definition_id=definition.id, value=value, lang=lang, view_id=view.id))

        if lost:
            view.lost = [*(view.lost or []), *lost]
            affected.append({"id": view.id, "xmiIdentifier": view.xmi_identifier, "name": view.name, "lost": lost})
    db.flush()
    for a in affected:
        change_log.note_item(db, "update", db.get(View, a["id"]), after={"lost": len(a["lost"])})
    return affected


def report(kept: list[dict], adopted: list[dict], affected: list[dict]) -> dict:
    """`changes.createdViews` of an update's answer."""
    return {"kept": len(kept) - len(adopted), "adopted": adopted, "affected": affected}


def warnings_of(adopted: list[dict], affected: list[dict]) -> list[str]:
    """The same, as the update's warnings (and so in a linked model's lastMessage)."""
    out = [f"Created view '{a['name']}' is now in the source; the source's version takes its place." for a in adopted]
    for a in affected:
        names = ", ".join(f"{x['type']} '{x['name']}'" if x.get("name") else f"{x['type']} {x['xmiIdentifier']}"
                          for x in a["lost"][:5])
        more = f" and {len(a['lost']) - 5} more" if len(a["lost"]) > 5 else ""
        out.append(f"Created view '{a['name']}': {len(a['lost'])} item(s) taken out, no longer in the source "
                   f"as drawn: {names}{more}.")
    return out
