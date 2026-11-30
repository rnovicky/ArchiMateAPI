"""
HLP-11 and HLP-12 (API_IMPROVEMENTS_2.md): the report helpers.

* resolve_set(): an element set, the shared input of both.
* matrix(): which row elements connect to which column elements, directly or
  along a path pattern of 1 to 3 steps.
* hierarchy(): the elements below root elements along nesting relationships,
  with property values, for landscape maps.

Both walk the graph with a GraphReader, so junctions are passed through within
a step and an end that is a relationship leads to that relationship's element
ends (rules 2 and 3 of app/services/graph.py).
"""

from __future__ import annotations

from typing import Optional, Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.element import Element
from app.models.organization import Organization
from app.models.property_definition import PropertyDefinition
from app.models.property_value import PropertyValue
from app.models.view import View
from app.routers._utils import get_or_404, not_found_ids
from app.services import folders
from app.services.graph import JUNCTION_TYPES, GraphReader, chunks
from app.services.layers import types_in_layers
from app.services.predicates import element_property_condition

# The selectors of an element set (snake_case, as in the request schema).
SET_SELECTORS = ("element_ids", "element_type", "layer", "folder_id", "view_id")

# Paths listed per cell of a matrix; `count` is always exact.
PATHS_PER_CELL = 20


# ---------------------------------------------------------------------------
# Element sets
# ---------------------------------------------------------------------------

def resolve_set(db: Session, model_id: int, spec) -> list[int]:
    """
    The ids of an element set, by id. One selector names the set; `element_types` (alone it is the
    selector) and `property` narrow it. Junctions are never members.
    """
    conditions = [Element.model_id == model_id, Element.type.not_in(JUNCTION_TYPES)]
    if spec.element_ids is not None:
        wanted = list(dict.fromkeys(spec.element_ids))
        found = set()
        for chunk in chunks(wanted):
            found |= set(db.execute(
                select(Element.id).where(Element.model_id == model_id, Element.id.in_(chunk))
            ).scalars())
        missing = [i for i in wanted if i not in found]
        if missing:
            raise not_found_ids("Elements", missing)
        conditions.append(Element.id.in_(wanted))
    elif spec.element_type is not None:
        conditions.append(Element.type == spec.element_type.value)
    elif spec.layer is not None:
        conditions.append(Element.type.in_(types_in_layers([spec.layer])))
    elif spec.folder_id is not None:
        folder = get_or_404(db, Organization, id=spec.folder_id, model_id=model_id)
        below = folders.folders_below(db, model_id, folder.id)
        conditions.append(Element.id.in_(folders.filed_in(model_id, "elements", below)))
    elif spec.view_id is not None:
        get_or_404(db, View, id=spec.view_id, model_id=model_id)
        conditions.append(Element.id.in_(list(folders.view_elements(db, model_id, spec.view_id))))
    if spec.element_types is not None:
        conditions.append(Element.type.in_([t.value for t in spec.element_types]))
    wanted = element_property_condition(Element, spec)  # 3.29.0: `property` and `properties`
    if wanted is not None:
        conditions.append(wanted)
    return list(db.execute(select(Element.id).where(*conditions).order_by(Element.id)).scalars())


def summaries_of(db: Session, model_id: int, ids) -> dict[int, dict]:
    """{id: {id, xmiIdentifier, type, name}} for the given element ids."""
    found: dict[int, dict] = {}
    for chunk in chunks(list(dict.fromkeys(ids))):
        for row in db.execute(
            select(Element.id, Element.xmi_identifier, Element.type, Element.name)
            .where(Element.model_id == model_id, Element.id.in_(chunk))
        ):
            found[row.id] = {"id": row.id, "xmiIdentifier": row.xmi_identifier, "type": row.type, "name": row.name}
    return found


def name_key(item: dict) -> tuple:
    """By name without regard to case, elements without a name last, then id."""
    name = (item.get("name") or "").strip()
    return (not name, name.casefold(), item["id"])


# ---------------------------------------------------------------------------
# One step along relationships, with junctions passed through
# ---------------------------------------------------------------------------

def hop(reader: GraphReader, start: int, types: Optional[frozenset[str]], direction: str) -> list[tuple[int, tuple[int, ...]]]:
    """
    The elements one step from `start` along relationships of the given types (None: all), in the
    direction `out` (start is the source), `in` (start is the target) or `any`, each with the
    relationships followed. A junction is passed within the step (rule 3), so a step through a
    junction follows two or more relationships; an end that is a relationship leads to its
    element ends (rule 2). The start itself is never returned.
    """
    found: list[tuple[int, tuple[int, ...]]] = []
    stack: list[tuple[int, tuple[int, ...], frozenset[int]]] = [(start, (), frozenset({start}))]
    while stack:
        current, via, seen = stack.pop()
        reached: list[tuple[int, int]] = []
        if direction in ("out", "any"):
            for rel in reader.outgoing(current):
                if types is None or rel.type in types:
                    reached += [(e, rel.id) for e in reader.ends(rel.target_element_id, rel.target_relationship_id)]
        if direction in ("in", "any"):
            for rel in reader.incoming(current):
                if types is None or rel.type in types:
                    reached += [(e, rel.id) for e in reader.ends(rel.source_element_id, rel.source_relationship_id)]
        for element, rel_id in reached:
            if element in seen or reader.type_of(element) is None:
                continue
            if reader.is_junction(element):
                stack.append((element, via + (rel_id,), seen | {element}))
            else:
                found.append((element, via + (rel_id,)))
    return sorted(set(found))


# ---------------------------------------------------------------------------
# HLP-11: matrix
# ---------------------------------------------------------------------------

def matrix(
    reader: GraphReader,
    rows: Sequence[int],
    columns: Sequence[int],
    steps: Sequence[tuple[Optional[frozenset[str]], str]],
    intermediate_types: Optional[Sequence[Optional[frozenset[str]]]] = None,
    max_paths: int = 100_000,
) -> tuple[dict[tuple[int, int], list[tuple[tuple[int, ...], tuple[int, ...]]]], bool]:
    """
    {(row, column): [(relationship ids, intermediate element ids), ...]} for every connected pair,
    and whether `max_paths` stopped the search. A path is simple: no element twice.
    """
    column_set = set(columns)
    cells: dict[tuple[int, int], list] = {}
    count = 0
    last = len(steps) - 1
    # partial paths of every row at once, so that each step reads the graph with a few queries:
    # (row, element reached, relationships so far, intermediates so far, elements on the path)
    frontier = [(row, row, (), (), frozenset({row})) for row in rows]
    for index, (types, direction) in enumerate(steps):
        reader.load_adjacency({element for _row, element, *_ in frontier})
        allowed = None if index == last or intermediate_types is None else intermediate_types[index]
        next_frontier = []
        for row, element, rels, middle, on_path in frontier:
            for other, via in hop(reader, element, types, direction):
                if other in on_path:
                    continue
                if index == last:
                    if other in column_set:
                        cells.setdefault((row, other), []).append((rels + via, middle))
                        count += 1
                        if count >= max_paths:
                            return cells, True
                elif allowed is None or reader.type_of(other) in allowed:
                    next_frontier.append((row, other, rels + via, middle + (other,), on_path | {other}))
        frontier = next_frontier
        if not frontier:
            break
    return cells, False


# ---------------------------------------------------------------------------
# HLP-12: hierarchy
# ---------------------------------------------------------------------------

def _children(reader: GraphReader, parent: int, rules: Sequence[tuple[str, str]], child_types) -> list[tuple[int, int, int, int]]:
    """(rule index, first relationship, child, last relationship) of the nesting links below `parent`."""
    found = []
    for index, (rel_type, direction) in enumerate(rules):
        for child, via in hop(reader, parent, frozenset({rel_type}), direction):
            if child_types is None or reader.type_of(child) in child_types:
                found.append((index, via[0], child, via[-1]))
    return found


def hierarchy(
    reader: GraphReader,
    roots: Sequence[int],
    rules: Sequence[tuple[str, str]],
    *,
    child_types: Optional[frozenset[str]] = None,
    max_depth: int = 3,
    top_level_only: bool = True,
    limit: int = 5000,
):
    """
    Place the elements below the roots: every element once, under its preferred parent (first by
    the order of `rules`, then by relationship id), roots in their order. Returns (top-level root
    ids, parent_of {child: (parent, relationship id, rule index)}, other_parents [(child, parent,
    relationship id, rule index)], more {ids at the last level with children cut off}, truncated).
    """
    root_set = set(roots)
    # Read what lies below all the roots first, one level at a time for all of them together (one
    # level more than max_depth, to see what it cuts off): the walks below then need no queries.
    seen, frontier = set(roots), list(roots)
    for _ in range(max_depth + 1):
        reader.load_adjacency(frontier)
        frontier = [c for f in frontier for _i, _r, c, _l in _children(reader, f, rules, child_types) if c not in seen]
        seen.update(frontier)
        if not frontier:
            break
    top = list(roots)
    if top_level_only:
        # roots below another root, at any depth, are shown under it
        below_other: set[int] = set()
        for root in roots:
            reach, level = {root}, [root]
            for _ in range(max_depth):
                level = [c for f in level for _i, _r, c, _l in _children(reader, f, rules, child_types) if c not in reach]
                reach.update(level)
            below_other |= (reach - {root}) & root_set
        top = [r for r in roots if r not in below_other] or list(roots[:1])

    placed: set[int] = set(top)
    parent_of: dict[int, tuple[int, int, int]] = {}
    other_parents: list[tuple[int, int, int, int]] = []
    more: set[int] = set()
    truncated = False

    for root in top:
        frontier = [root]
        for level in range(1, max_depth + 1):
            reader.load_adjacency(frontier)
            candidates = sorted(
                (index, rel_id, parent, child, last_rel)
                for parent in frontier
                for index, rel_id, child, last_rel in _children(reader, parent, rules, child_types)
            )
            next_frontier = []
            for index, rel_id, parent, child, _last in candidates:
                if child == parent:
                    continue
                if child in placed:
                    if parent_of.get(child) != (parent, rel_id, index):
                        other_parents.append((child, parent, rel_id, index))
                    continue
                if len(placed) >= limit:
                    truncated = True
                    break
                placed.add(child)
                parent_of[child] = (parent, rel_id, index)
                next_frontier.append(child)
            frontier = next_frontier
            if not frontier or truncated:
                break
        else:
            # the last level: does anything lie below it that was not placed?
            reader.load_adjacency(frontier)
            for node in frontier:
                if any(c not in placed for _i, _r, c, _l in _children(reader, node, rules, child_types)):
                    more.add(node)
    # a root that ended up nowhere (below another root but beyond max_depth) becomes top-level
    for root in roots:
        if root not in placed:
            top.append(root)
            placed.add(root)
    if more:
        truncated = True
    # the same link can be offered twice (through a junction); list it once
    unique_other = list(dict.fromkeys(other_parents))
    return top, parent_of, unique_other, more, truncated


def property_values(db: Session, model_id: int, element_ids, names: Sequence[str], lang: Optional[str]) -> dict[int, dict[str, str]]:
    """
    {element id: {property name: value}} for the requested names (compared without regard to case,
    answered with the name as requested). Several values (languages): the preferred `lang`, then no
    language, then the first, as the browser does.
    """
    wanted = {name.casefold(): name for name in names}
    if not wanted:
        return {}
    rows = []
    for chunk in chunks(list(element_ids)):
        rows += db.execute(
            select(PropertyValue.element_id, PropertyDefinition.name, PropertyValue.value, PropertyValue.lang, PropertyValue.id)
            .join(PropertyDefinition, PropertyDefinition.id == PropertyValue.property_definition_id)
            .where(PropertyDefinition.model_id == model_id, PropertyValue.element_id.in_(chunk))
            .order_by(PropertyValue.id)
        ).all()
    best: dict[tuple[int, str], tuple[int, str]] = {}
    for element_id, name, value, value_lang, _id in rows:
        key = (name or "").casefold()
        if key not in wanted:
            continue
        rank = 0 if (lang and value_lang == lang) else 1 if not value_lang else 2
        current = best.get((element_id, key))
        if current is None or rank < current[0]:
            best[(element_id, key)] = (rank, value)
    result: dict[int, dict[str, str]] = {}
    for (element_id, key), (_rank, value) in best.items():
        result.setdefault(element_id, {})[wanted[key]] = value
    return result
