"""
Graph operations over the elements and relationships of one model: the
"shared graph semantics" of API_IMPROVEMENTS.md, used by the helpers under
/api/v2/models/{id}/graph/.

The rules are those of the ArchiMate Browser (js/store.js, js/impact.js,
js/explorer.js, js/nesting.js), and the functions here are tested against
that code's results (tests/fixtures/parity/):

1. A hop follows one relationship from an element to the element(s) at its
   other end: `out` source -> target, `in` target -> source, `both` either.
2. If the other end of a relationship is itself a relationship, the hop
   reaches that relationship's element ends, resolved recursively.
3. Junctions are passed through within the same hop.
4. An element that a filter leaves out is neither returned nor traversed
   further. Start elements are always kept. A filter is a set of element
   types, a set of relationship types, or a condition on a property of the
   element (BL-22).
5. The relationships of a set of elements are those between two elements of
   the set, plus, as a closure, those whose relationship end is itself in
   that list.

Nothing here loads the whole model. A GraphReader reads the relationships of
a batch of elements with a constant number of queries and remembers them, so
a breadth-first search costs a few queries per level, not per element.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Iterable, NamedTuple, Optional, Sequence

from sqlalchemy import case, or_, select
from sqlalchemy.orm import Session

from app.models.element import Element
from app.models.relationship import Relationship

# SQLite accepts a limited number of variables per statement.
CHUNK = 500

JUNCTION_TYPES = frozenset({"AndJunction", "OrJunction"})

DIRECTIONS = ("both", "out", "in")


class Rel(NamedTuple):
    """A relationship reduced to what the graph needs."""

    id: int
    type: str
    source_element_id: Optional[int]
    source_relationship_id: Optional[int]
    target_element_id: Optional[int]
    target_relationship_id: Optional[int]


_REL_COLUMNS = (
    Relationship.id,
    Relationship.type,
    Relationship.source_element_id,
    Relationship.source_relationship_id,
    Relationship.target_element_id,
    Relationship.target_relationship_id,
)


def chunks(ids: Iterable[int], size: int = CHUNK) -> Iterable[list[int]]:
    ids = list(ids)
    for start in range(0, len(ids), size):
        yield ids[start : start + size]


class GraphReader:
    """Reads elements and relationships of one model in batches, and keeps what it has read."""

    def __init__(self, db: Session, model_id: int, element_condition=None):
        """
        `element_condition`: an SQL condition on Element, usually on one of
        its properties. It is evaluated with the type of every element read,
        and a Filters with `by_property` then leaves out the elements that
        do not meet it.
        """
        self.db = db
        self.model_id = model_id
        self._condition = element_condition
        self._meets: dict[int, bool] = {}                # element id -> meets the condition
        self._types: dict[int, Optional[str]] = {}       # element id -> type; None = no such element
        self._rels: dict[int, Optional[Rel]] = {}        # relationship id -> Rel; None = no such relationship
        self._out: dict[int, list[Rel]] = {}             # element id -> relationships it is the source of
        self._in: dict[int, list[Rel]] = {}              # element id -> relationships it is the target of
        self._on_relationships: Optional[list[Rel]] = None

    # ------------------------------------------------------------ elements

    def load_types(self, ids: Iterable[int]) -> None:
        missing = [i for i in dict.fromkeys(ids) if i not in self._types]
        columns = [Element.id, Element.type]
        if self._condition is not None:
            columns.append(case((self._condition, 1), else_=0))
        for chunk in chunks(missing):
            rows = self.db.execute(
                select(*columns).where(Element.model_id == self.model_id, Element.id.in_(chunk))
            ).all()
            found = {row[0]: row for row in rows}
            for i in chunk:
                row = found.get(i)
                self._types[i] = row[1] if row else None
                if self._condition is not None:
                    self._meets[i] = bool(row[2]) if row else False

    def accepts(self, element_id: int, filters: "Filters") -> bool:
        """Rule 4 for one element: its type, and the condition on its property if the filter asks for it."""
        if not filters.element_ok(self.type_of(element_id)):
            return False
        return not filters.by_property or self._condition is None or self._meets[element_id]

    def type_of(self, element_id: int) -> Optional[str]:
        if element_id not in self._types:
            self.load_types([element_id])
        return self._types[element_id]

    def is_junction(self, element_id: int) -> bool:
        return self.type_of(element_id) in JUNCTION_TYPES

    def missing_elements(self, ids: Iterable[int]) -> list[int]:
        ids = list(dict.fromkeys(ids))
        self.load_types(ids)
        return [i for i in ids if self._types[i] is None]

    # ------------------------------------------------------------ relationships

    def _remember(self, rel: Rel) -> Rel:
        return self._rels.setdefault(rel.id, rel)  # type: ignore[return-value]

    def load_adjacency(self, element_ids: Iterable[int]) -> None:
        """
        Read the outgoing and incoming relationships of the given elements,
        and everything needed to resolve the ends of those relationships:
        the relationships they end on, and the types of the elements reached.
        """
        todo = [i for i in dict.fromkeys(element_ids) if i not in self._out]
        if not todo:
            return
        loaded: list[Rel] = []
        for chunk in chunks(todo):
            for column, index in ((Relationship.source_element_id, self._out), (Relationship.target_element_id, self._in)):
                for i in chunk:
                    index[i] = []
                rows = self.db.execute(
                    select(*_REL_COLUMNS)
                    .where(Relationship.model_id == self.model_id, column.in_(chunk))
                    .order_by(Relationship.id)
                ).all()
                for row in rows:
                    rel = self._remember(Rel(*row))
                    index[rel.source_element_id if index is self._out else rel.target_element_id].append(rel)
                    loaded.append(rel)
        self._load_relationship_ends(loaded)
        self.load_types(e for rel in loaded for e in self.all_end_elements(rel))

    def _load_relationship_ends(self, rels: Iterable[Rel]) -> None:
        """Read the relationships that the given ones end on, and so on, until none is missing."""
        wanted = {
            rid
            for rel in rels
            for rid in (rel.source_relationship_id, rel.target_relationship_id)
            if rid is not None and rid not in self._rels
        }
        while wanted:
            found: list[Rel] = []
            for chunk in chunks(wanted):
                rows = self.db.execute(
                    select(*_REL_COLUMNS).where(Relationship.model_id == self.model_id, Relationship.id.in_(chunk))
                ).all()
                found += [self._remember(Rel(*row)) for row in rows]
                for rid in chunk:
                    self._rels.setdefault(rid, None)
            wanted = {
                rid
                for rel in found
                for rid in (rel.source_relationship_id, rel.target_relationship_id)
                if rid is not None and rid not in self._rels
            }

    def has_adjacency(self, element_id: int) -> bool:
        return element_id in self._out

    def relationship(self, relationship_id: int) -> Optional[Rel]:
        if relationship_id not in self._rels:
            self._load_relationship_ends(
                [Rel(0, "", None, relationship_id, None, None)]
            )
        return self._rels[relationship_id]

    def outgoing(self, element_id: int) -> list[Rel]:
        self.load_adjacency([element_id])
        return self._out[element_id]

    def incoming(self, element_id: int) -> list[Rel]:
        self.load_adjacency([element_id])
        return self._in[element_id]

    def ends(self, element_id: Optional[int], relationship_id: Optional[int], seen: Optional[set[int]] = None) -> list[int]:
        """Rule 2: the element(s) at one end of a relationship."""
        if element_id is not None:
            return [element_id]
        seen = set() if seen is None else seen
        if relationship_id is None or relationship_id in seen:
            return []
        seen.add(relationship_id)
        rel = self.relationship(relationship_id)
        if rel is None:
            return []
        return self.ends(rel.source_element_id, rel.source_relationship_id, seen) + self.ends(
            rel.target_element_id, rel.target_relationship_id, seen
        )

    def all_end_elements(self, rel: Rel) -> list[int]:
        return self.ends(rel.source_element_id, rel.source_relationship_id) + self.ends(
            rel.target_element_id, rel.target_relationship_id
        )

    def on_relationships(self) -> list[Rel]:
        """Every relationship of the model that has a relationship as source or target, by id."""
        if self._on_relationships is None:
            rows = self.db.execute(
                select(*_REL_COLUMNS)
                .where(
                    Relationship.model_id == self.model_id,
                    or_(
                        Relationship.source_relationship_id.is_not(None),
                        Relationship.target_relationship_id.is_not(None),
                    ),
                )
                .order_by(Relationship.id)
            ).all()
            self._on_relationships = [self._remember(Rel(*row)) for row in rows]
        return self._on_relationships

    def of_type(self, relationship_type: str) -> list[Rel]:
        """Every relationship of the model of one type, by id, with what its ends need."""
        rows = self.db.execute(
            select(*_REL_COLUMNS)
            .where(Relationship.model_id == self.model_id, Relationship.type == relationship_type)
            .order_by(Relationship.id)
        ).all()
        rels = [self._remember(Rel(*row)) for row in rows]
        self._load_relationship_ends(rels)
        return rels

    def with_something_attached(self) -> set[int]:
        """Ids of the relationships that another relationship ends on."""
        return {
            rid
            for rel in self.on_relationships()
            for rid in (rel.source_relationship_id, rel.target_relationship_id)
            if rid is not None
        }

    def among(self, element_ids: set[int]) -> list[Rel]:
        """Relationships whose source and target are both elements of the set, by id."""
        found: dict[int, Rel] = {}
        for chunk in chunks(sorted(element_ids)):
            rows = self.db.execute(
                select(*_REL_COLUMNS).where(
                    Relationship.model_id == self.model_id, Relationship.source_element_id.in_(chunk)
                )
            ).all()
            for row in rows:
                if row.target_element_id in element_ids:
                    found[row.id] = self._remember(Rel(*row))
        return [found[i] for i in sorted(found)]


# ---------------------------------------------------------------------------
# Filters (rule 4)
# ---------------------------------------------------------------------------

# The end of a hide rule that matches an end which is a relationship, not an element.
RELATIONSHIP_END = "Relationship"


@dataclass(frozen=True)
class Filters:
    """None means "no restriction"."""

    element_types: Optional[frozenset[str]] = None
    relationship_types: Optional[frozenset[str]] = None
    # Apply the reader's condition on a property of the element (BL-22).
    by_property: bool = False
    # 3.13.0: relationships left out by their type and the types of their ends, as (type, source type, target
    # type), None for "any"; `end_type` gives an element's type (GraphReader.type_of).
    hidden: tuple[tuple[Optional[str], Optional[str], Optional[str]], ...] = ()
    end_type: Optional[Callable[[int], Optional[str]]] = field(default=None, compare=False)

    def element_ok(self, element_type: Optional[str]) -> bool:
        return element_type is not None and (self.element_types is None or element_type in self.element_types)

    def relationship_ok(self, rel: Rel) -> bool:
        if self.relationship_types is not None and rel.type not in self.relationship_types:
            return False
        return not any(self._hides(rule, rel) for rule in self.hidden)

    def _hides(self, rule: tuple, rel: Rel) -> bool:
        rel_type, source, target = rule
        return ((rel_type is None or rel.type == rel_type)
                and self._end_is(source, rel.source_element_id, rel.source_relationship_id)
                and self._end_is(target, rel.target_element_id, rel.target_relationship_id))

    def _end_is(self, wanted: Optional[str], element_id: Optional[int], relationship_id: Optional[int]) -> bool:
        if wanted is None:
            return True
        if wanted == RELATIONSHIP_END:
            return relationship_id is not None
        return element_id is not None and self.end_type is not None and self.end_type(element_id) == wanted


NO_FILTER = Filters()


# ---------------------------------------------------------------------------
# Neighbourhood (rules 1 to 4)
# ---------------------------------------------------------------------------

def neighbourhood(
    reader: GraphReader,
    seeds: Sequence[int],
    depth: int,
    *,
    direction: str = "both",
    filters: Filters = NO_FILTER,
    relationship_ok: Optional[Callable[[Rel], bool]] = None,
    limit: Optional[int] = None,
    incoming_types: Optional[Iterable[str]] = None,
    outgoing_types: Optional[Iterable[str]] = None,
) -> tuple[dict[int, int], bool]:
    """
    The elements within `depth` hops of the seeds: {element id: distance},
    in the order they were reached, and whether `limit` cut the result.
    `incoming_types` / `outgoing_types` (3.24.0): the relationship types followed against / along their
    direction, at every step; None for every type.
    """
    rel_ok = relationship_ok or filters.relationship_ok
    in_types = None if incoming_types is None else frozenset(incoming_types)
    out_types = None if outgoing_types is None else frozenset(outgoing_types)
    out_ok = rel_ok if out_types is None else (lambda rel: rel.type in out_types and rel_ok(rel))
    in_ok = rel_ok if in_types is None else (lambda rel: rel.type in in_types and rel_ok(rel))
    distance: dict[int, int] = {seed: 0 for seed in seeds}
    truncated = False
    frontier = list(distance)

    for level in range(1, depth + 1):
        if not frontier or truncated:
            break
        next_frontier: list[int] = []
        queue = deque(frontier)
        reader.load_adjacency(frontier)
        while queue and not truncated:
            current = queue.popleft()
            if not reader.has_adjacency(current):
                # a junction reached in this hop: read it together with the ones still waiting
                reader.load_adjacency([current, *queue])
            reached: list[int] = []
            if direction != "in":
                for rel in reader.outgoing(current):
                    if out_ok(rel):
                        reached += reader.ends(rel.target_element_id, rel.target_relationship_id)
            if direction != "out":
                for rel in reader.incoming(current):
                    if in_ok(rel):
                        reached += reader.ends(rel.source_element_id, rel.source_relationship_id)
            for other in reached:
                if other in distance or not reader.accepts(other, filters):
                    continue
                if limit is not None and len(distance) >= limit:
                    truncated = True
                    break
                distance[other] = level
                next_frontier.append(other)
                if reader.is_junction(other):
                    queue.append(other)  # rule 3: pass through within this hop
        frontier = next_frontier
    return distance, truncated


# ---------------------------------------------------------------------------
# Relationships of a set (rule 5)
# ---------------------------------------------------------------------------

def relationships_of(
    reader: GraphReader,
    element_ids: Iterable[int],
    relationship_ok: Callable[[Rel], bool] = lambda rel: True,
) -> list[Rel]:
    """The relationships to draw for a set of elements, by id."""
    ids = set(element_ids)
    drawn = {rel.id: rel for rel in reader.among(ids) if relationship_ok(rel)}

    def end_ok(element_id: Optional[int], relationship_id: Optional[int]) -> bool:
        return element_id in ids if element_id is not None else relationship_id in drawn

    candidates = [rel for rel in reader.on_relationships() if relationship_ok(rel)]
    changed = True
    while changed:
        changed = False
        for rel in candidates:
            if rel.id in drawn:
                continue
            if end_ok(rel.source_element_id, rel.source_relationship_id) and end_ok(
                rel.target_element_id, rel.target_relationship_id
            ):
                drawn[rel.id] = rel
                changed = True
    return [drawn[i] for i in sorted(drawn)]


# ---------------------------------------------------------------------------
# Impact and dependency analysis
# ---------------------------------------------------------------------------

# How a change propagates along each relationship type: "out" = a change of
# the source affects the target, "in" = a change of the target affects the
# source, "both" = undirected.
PROPAGATION = {
    "Serving": "out", "Realization": "out", "Assignment": "out", "Flow": "out",
    "Triggering": "out", "Influence": "out",
    "Composition": "in", "Aggregation": "in", "Access": "in", "Specialization": "in",
    "Association": "both",
}

DEFAULT_IMPACT_TYPES = (
    "Serving", "Realization", "Assignment", "Composition", "Aggregation", "Access", "Flow", "Triggering",
)


class Reached(NamedTuple):
    element_id: int
    level: int
    via: int        # the relationship followed to reach the element
    origin: int     # the element it was reached from


def impact(
    reader: GraphReader,
    starts: Sequence[int],
    *,
    direction: str = "impact",
    types: Iterable[str] = DEFAULT_IMPACT_TYPES,
    max_depth: int = 5,
    propagation: Optional[dict[str, str]] = None,
    filters: Filters = NO_FILTER,
    limit: Optional[int] = None,
) -> tuple[list[Reached], bool]:
    """
    Breadth-first closure from the start elements along the given types, in
    the direction a change propagates (`impact`) or against it
    (`dependencies`). Returns the elements reached, in the order they were
    reached, and whether more exist beyond `max_depth` or `limit`.
    """
    type_set = set(types)
    rules = {**PROPAGATION, **(propagation or {})}

    def follow(rel: Rel, from_source: bool) -> bool:
        rule = rules.get(rel.type, "both")
        if rule == "both":
            return True
        forward = (rule == "out") if direction == "impact" else (rule == "in")
        return forward if from_source else not forward

    visited = set(starts)
    results: dict[int, Reached] = {}
    truncated = False
    frontier = list(dict.fromkeys(starts))
    level = 0
    # One level deeper than asked for, to know whether the result was cut off.
    while frontier and level < max_depth + 1 and not truncated:
        level += 1
        next_frontier: list[int] = []
        queue = deque(frontier)
        reader.load_adjacency(frontier)
        while queue and not truncated:
            current = queue.popleft()
            if not reader.has_adjacency(current):
                reader.load_adjacency([current, *queue])
            steps: list[tuple[Rel, list[int]]] = []
            for rel in reader.outgoing(current):
                if rel.type in type_set and follow(rel, True):
                    steps.append((rel, reader.ends(rel.target_element_id, rel.target_relationship_id)))
            for rel in reader.incoming(current):
                if rel.type in type_set and follow(rel, False):
                    steps.append((rel, reader.ends(rel.source_element_id, rel.source_relationship_id)))
            for rel, others in steps:
                for other in others:
                    if other in visited or not reader.accepts(other, filters):
                        continue
                    if limit is not None and len(results) >= limit:
                        truncated = True
                        break
                    visited.add(other)
                    results[other] = Reached(other, level, rel.id, current)
                    if reader.is_junction(other):
                        queue.append(other)  # pass through, same level
                    else:
                        next_frontier.append(other)
        frontier = next_frontier

    kept = [r for r in results.values() if r.level <= max_depth]
    return kept, truncated or len(kept) < len(results)


def with_attached_to(reader: GraphReader, relationship_ids: Iterable[int]) -> list[int]:
    """The given relationships plus, recursively, the relationships they end on; by id."""
    found: set[int] = set()
    todo = list(relationship_ids)
    while todo:
        rid = todo.pop()
        if rid in found:
            continue
        rel = reader.relationship(rid)
        if rel is None:
            continue
        found.add(rid)
        todo += [r for r in (rel.source_relationship_id, rel.target_relationship_id) if r is not None]
    return sorted(found)


# ---------------------------------------------------------------------------
# Expansion counts
# ---------------------------------------------------------------------------

def hidden_neighbours(
    reader: GraphReader,
    element_id: int,
    visible: set[int],
    *,
    direction: str = "both",
    filters: Filters = NO_FILTER,
    relationship_type: Optional[str] = None,
) -> set[int]:
    """The elements one hop from `element_id` that are not in `visible`."""

    def rel_ok(rel: Rel) -> bool:
        return (relationship_type is None or rel.type == relationship_type) and filters.relationship_ok(rel)

    found, _ = neighbourhood(reader, [element_id], 1, direction=direction, filters=filters, relationship_ok=rel_ok)
    return set(found) - {element_id} - visible


def hidden_by_type(
    reader: GraphReader, element_id: int, visible: set[int], *, filters: Filters = NO_FILTER
) -> list[dict]:
    """Hidden neighbours per relationship type and direction, biggest first, then by type."""
    counts = []
    types = {rel.type for rel in reader.outgoing(element_id)} | {rel.type for rel in reader.incoming(element_id)}
    for relationship_type in types:
        for direction in ("out", "in"):
            count = len(
                hidden_neighbours(
                    reader, element_id, visible,
                    direction=direction, filters=filters, relationship_type=relationship_type,
                )
            )
            if count:
                counts.append({"type": relationship_type, "direction": direction, "count": count})
    # "out" before "in" where count and type are equal, as the browser's stable sort leaves them.
    return sorted(counts, key=lambda c: (-c["count"], c["type"], c["direction"] != "out"))


# ---------------------------------------------------------------------------
# Nesting
# ---------------------------------------------------------------------------

NESTING_TYPES = ("Composition", "Aggregation", "Assignment")


class Nesting(NamedTuple):
    parent_of: dict[int, int]       # child element id -> parent element id
    nested: list[int]               # relationships shown as nesting
    hidden: list[int]               # other relationships between an element and one of its ancestors


def nesting(
    reader: GraphReader,
    element_ids: Iterable[int],
    relationships: Sequence[Rel],
    types: Sequence[str],
    container_types: Optional[Sequence[str]] = None,
) -> Nesting:
    """
    Turn the nesting relationships among the elements into a forest. The
    source of a relationship becomes the parent of its target. An element
    gets at most one parent: the first by the order of `types`, then by
    relationship id. No cycles; junctions are never nested; a relationship
    that another relationship ends on stays a line. With `container_types`,
    only elements of those types become parents (BL-44).
    """
    ids = set(element_ids)
    reader.load_types(ids)
    parent_of: dict[int, int] = {}
    nested: set[int] = set()

    def is_ancestor(candidate: int, of: int) -> bool:
        parent = parent_of.get(of)
        while parent is not None:
            if parent == candidate:
                return True
            parent = parent_of.get(parent)
        return False

    attached_to = {
        rid for rel in relationships for rid in (rel.source_relationship_id, rel.target_relationship_id) if rid is not None
    }
    candidates = sorted(
        (
            rel for rel in relationships
            if rel.type in types
            and rel.id not in attached_to
            and rel.source_element_id in ids and rel.target_element_id in ids
            and rel.source_element_id != rel.target_element_id
            and not reader.is_junction(rel.source_element_id)
            and not reader.is_junction(rel.target_element_id)
            and (container_types is None or reader.type_of(rel.source_element_id) in container_types)
        ),
        key=lambda rel: (types.index(rel.type), rel.id),
    )
    for rel in candidates:
        parent, child = rel.source_element_id, rel.target_element_id
        if child in parent_of or is_ancestor(child, parent):
            continue
        parent_of[child] = parent
        nested.add(rel.id)

    hidden = [
        rel.id for rel in relationships
        if rel.id not in nested
        and rel.source_element_id is not None and rel.target_element_id is not None
        and (is_ancestor(rel.source_element_id, rel.target_element_id)
             or is_ancestor(rel.target_element_id, rel.source_element_id))
    ]
    return Nesting(parent_of, sorted(nested), sorted(hidden))


# ---------------------------------------------------------------------------
# Paths between two elements
# ---------------------------------------------------------------------------

def _steps(reader: GraphReader, element_id: int, directed: bool, rel_ok: Callable[[Rel], bool]) -> list[tuple[int, int]]:
    """
    (relationship, element) pairs one step from an element, by relationship
    id, then element id. Junctions are ordinary elements here: a path names
    every element it passes.
    """
    found: list[tuple[int, int]] = []
    for rel in reader.outgoing(element_id):
        if rel_ok(rel):
            found += [(rel.id, e) for e in reader.ends(rel.target_element_id, rel.target_relationship_id)]
    if not directed:
        for rel in reader.incoming(element_id):
            if rel_ok(rel):
                found += [(rel.id, e) for e in reader.ends(rel.source_element_id, rel.source_relationship_id)]
    return sorted({step for step in found if step[1] != element_id and reader.type_of(step[1]) is not None})


def paths(
    reader: GraphReader,
    start: int,
    goal: int,
    *,
    max_length: int = 6,
    k: int = 3,
    directed: bool = False,
    filters: Filters = NO_FILTER,
    limit: Optional[int] = None,
    max_work: int = 200_000,
) -> tuple[list[list[int]], bool]:
    """
    Up to `k` shortest simple paths from `start` to `goal`, each of at most
    `max_length` relationships. A path is [element, relationship, element,
    ..., element]. Shorter paths come first; paths of one length are ordered
    by their ids. The flag is true when a limit ended the search early.
    """
    rel_ok = filters.relationship_ok

    # 1. Breadth-first from the start, level by level, with a few queries per
    #    level. Every element of a path of at most max_length is found here.
    steps_of: dict[int, list[tuple[int, int]]] = {}
    from_start = {start: 0}
    truncated = False
    frontier = [start]
    for level in range(1, max_length + 1):
        if not frontier or truncated:
            break
        reader.load_adjacency(frontier)
        next_frontier: list[int] = []
        for current in frontier:
            steps_of[current] = _steps(reader, current, directed, rel_ok)
            for _rel, other in steps_of[current]:
                if other in from_start:
                    continue
                if limit is not None and len(from_start) >= limit:
                    truncated = True
                    break
                from_start[other] = level
                next_frontier.append(other)
        frontier = next_frontier
    if goal not in from_start:
        return [], truncated

    # 2. Distance of every found element to the goal, over the same steps
    #    walked backwards. It tells the search which steps can still arrive.
    reverse: dict[int, set[int]] = {}
    for current, steps in steps_of.items():
        for _rel, other in steps:
            reverse.setdefault(other, set()).add(current)
    to_goal = {goal: 0}
    queue = deque([goal])
    while queue:
        current = queue.popleft()
        for previous in reverse.get(current, ()):
            if previous not in to_goal:
                to_goal[previous] = to_goal[current] + 1
                queue.append(previous)

    # 3. Depth-first, one length after the other, until k paths are found.
    found: list[list[int]] = []
    work = 0

    def search(path: list[int], on_path: set[int], remaining: int) -> bool:
        """Exactly `remaining` more relationships. False when the work limit is hit."""
        nonlocal work
        current = path[-1]
        if remaining == 0:
            found.append(list(path))
            return True
        for rel_id, other in steps_of.get(current, ()):
            work += 1
            if work > max_work:
                return False
            # A simple path visits no element twice, and so reaches the goal only at its end.
            if other in on_path or to_goal.get(other, max_length + 1) > remaining - 1:
                continue
            if (other == goal) != (remaining == 1):
                continue
            path += [rel_id, other]
            on_path.add(other)
            alive = search(path, on_path, remaining - 1)
            del path[-2:]
            on_path.discard(other)
            if not alive:
                return False
            if len(found) >= k:
                return True
        return True

    for length in range(from_start[goal], max_length + 1):
        if len(found) >= k:
            break
        if not search([start], {start}, length):
            truncated = True
            break
    return found[:k], truncated
