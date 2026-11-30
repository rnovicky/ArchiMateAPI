"""
The parameters of an ArchiMate Browser link, written as the Browser writes them (3.24.0, recipe scripts).

A recipe is the part of a Browser link after '#' without the model and the selection: d= (what is drawn), and
f= (diagram filter), p= (property options), lo= (layout), n= (nesting). This module follows the Browser's own
writers: encodeDef() in js/app/panels.js, DiagramFilter.encode() in js/filters.js, PropertyOptions.encode() in
js/properties.js, LayoutPrefs.encode() in js/layoutprefs.js, nestingMode() in js/app/diagram.js, the tokens of
js/refs.js and writeHash() / readable() in js/app/routing.js. A change there needs the same change here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import quote, quote_plus

from app.services.layers import LAYERS

# ---------------------------------------------------------------- the Browser's tables (js/archimate.js)

# Browser layer key -> the API's layer key
LAYER_KEYS: dict[str, str] = {
    "strategy": "Strategy", "business": "Business", "application": "Application", "technology": "Technology",
    "physical": "Physical", "motivation": "Motivation", "implementation": "ImplementationMigration", "other": "Other",
}
API_LAYER_TO_KEY = {v: k for k, v in LAYER_KEYS.items()}

# Element types in the Browser's order (ELEMENT_TYPES: by layer, as app/services/layers.py lists them)
ELEMENT_TYPES: list[str] = [t.value for types in LAYERS.values() for t in types]
TYPES_OF_LAYER: dict[str, list[str]] = {API_LAYER_TO_KEY[layer]: [t.value for t in types] for layer, types in LAYERS.items()}

RELATIONSHIP_TYPES: list[str] = [
    "Composition", "Aggregation", "Assignment", "Realization", "Serving", "Access",
    "Influence", "Triggering", "Flow", "Specialization", "Association",
]
# The relationship types an impact diagram follows by default (DEFAULT_TYPES, js/impact.js)
IMPACT_DEFAULT_TYPES: list[str] = ["Serving", "Realization", "Assignment", "Composition", "Aggregation", "Access",
                                   "Flow", "Triggering"]
# A hide rule's end that is a relationship (REL_END, js/filters.js)
REL_END = "Relationship"

_CONNECTORS = ["Grouping", "Location", "AndJunction", "OrJunction"]


def _layer(key: str) -> list[str]:
    return TYPES_OF_LAYER[key]


# VIEWPOINTS of js/filters.js: key -> (label, element types, relationship types)
VIEWPOINTS: dict[str, tuple[str, list[str], list[str]]] = {
    "all": ("All (no filter)", ELEMENT_TYPES, RELATIONSHIP_TYPES),
    "organization": ("Organization",
                     ["BusinessActor", "BusinessRole", "BusinessCollaboration", "BusinessInterface", *_CONNECTORS],
                     RELATIONSHIP_TYPES),
    "businessProcessCooperation": ("Business Process Cooperation",
                                   [*_layer("business"), "ApplicationComponent", "ApplicationService",
                                    "ApplicationInterface", "ApplicationProcess", "DataObject", *_CONNECTORS],
                                   RELATIONSHIP_TYPES),
    "applicationCooperation": ("Application Cooperation", [*_layer("application"), *_CONNECTORS], RELATIONSHIP_TYPES),
    "applicationUsage": ("Application Usage", [
        "BusinessActor", "BusinessRole", "BusinessCollaboration", "BusinessProcess", "BusinessFunction",
        "BusinessInteraction", "BusinessEvent", "BusinessObject",
        "ApplicationComponent", "ApplicationCollaboration", "ApplicationInterface", "ApplicationProcess",
        "ApplicationFunction", "ApplicationInteraction", "ApplicationEvent", "ApplicationService", "DataObject",
        *_CONNECTORS,
    ], RELATIONSHIP_TYPES),
    "technologyUsage": ("Technology Usage", [
        "BusinessProcess", "BusinessFunction", "BusinessInteraction", "BusinessEvent",
        "ApplicationComponent", "ApplicationProcess", "ApplicationFunction", "ApplicationInteraction",
        "ApplicationEvent", "DataObject", *_layer("technology"), *_CONNECTORS,
    ], RELATIONSHIP_TYPES),
    "layered": ("Layered (core layers)", [*_layer("business"), *_layer("application"), *_layer("technology"),
                                          *_layer("physical"), *_CONNECTORS], RELATIONSHIP_TYPES),
    "informationStructure": ("Information Structure",
                             ["BusinessObject", "Contract", "Representation", "DataObject", "Artifact", "Meaning",
                              "Grouping", "AndJunction", "OrJunction"],
                             ["Composition", "Aggregation", "Realization", "Specialization", "Association", "Access"]),
    "motivation": ("Motivation", [*_layer("motivation"), "BusinessActor", "BusinessRole", *_CONNECTORS],
                   ["Composition", "Aggregation", "Realization", "Influence", "Association", "Specialization"]),
    "strategy": ("Strategy", [*_layer("strategy"), "Outcome", *_CONNECTORS], RELATIONSHIP_TYPES),
    "implementationMigration": ("Implementation & Migration",
                                [*_layer("implementation"), "BusinessActor", "BusinessRole", "Location", "Grouping",
                                 "AndJunction", "OrJunction"],
                                RELATIONSHIP_TYPES),
}

# ---------------------------------------------------------------- tokens (js/refs.js)

_KEEP = re.compile(r"[A-Za-z0-9-]")


def escape_ref(xmi: str) -> str:
    """An XMI identifier as a link token: letters, digits and '-' stay; any other character is '*' and hex per byte."""
    out = []
    for ch in xmi:
        if _KEEP.fullmatch(ch):
            out.append(ch)
        else:
            out.extend(f"*{b:02X}" for b in ch.encode("utf-8"))
    return "".join(out)


def token(item_id: int, xmi: Optional[str]) -> str:
    """The token of an item: its escaped XMI identifier, or its id when it has none (or one of digits only)."""
    return escape_ref(xmi) if xmi and not str(xmi).isdigit() else str(item_id)


def path_token(labels: list[str]) -> str:
    """A folder named by its path of labels from the top (BR-18)."""
    return "@" + ":".join(escape_ref(label) for label in labels)


# ---------------------------------------------------------------- d=: what is drawn (encodeDef)

def neighbourhood(seeds: list[str], depth: int, direction: str = "both",
                  in_types: Optional[list[str]] = None, out_types: Optional[list[str]] = None) -> str:
    """nb~<depth>~<seeds>[~o|~i], or with relationship types per direction (2.33.0) ~<b|o|i>~<in>~<out>."""
    code = {"out": "o", "in": "i"}.get(direction, "")
    every = set(RELATIONSHIP_TYPES)
    in_types = None if direction == "out" or in_types is None or set(in_types) >= every else in_types
    out_types = None if direction == "in" or out_types is None or set(out_types) >= every else out_types
    head = f"nb~{depth}~" + ".".join(seeds)
    if in_types or out_types:
        return f"{head}~{code or 'b'}~{'.'.join(in_types or [])}~{'.'.join(out_types or [])}"
    return head + (f"~{code}" if code else "")


def impact(starts: list[str], direction: str, depth: int, types: Optional[list[str]] = None) -> str:
    chosen = [t for t in (types or IMPACT_DEFAULT_TYPES) if t in RELATIONSHIP_TYPES]
    same = len(chosen) == len(IMPACT_DEFAULT_TYPES) and set(chosen) == set(IMPACT_DEFAULT_TYPES)
    tail = "" if same else "~" + ".".join(chosen)
    return f"im~{'.'.join(starts)}~{'d' if direction == 'dependencies' else 'i'}~{depth}{tail}"


def elements(ids: list[str]) -> str:
    return "el~" + ".".join(ids)


def paths(source: str, target: str) -> str:
    return f"pa~{source}~{target}"


def element_type(t: str) -> str:
    return "ty~" + t


def layer(key: str) -> str:
    return "la~" + key


def folder(ref: str) -> str:
    return "fo~" + ref


def relationship_type(t: str) -> str:
    return "rt~" + t


WHOLE_MODEL = "wm"

# ---------------------------------------------------------------- f=: the diagram filter (DiagramFilter.encode)


@dataclass
class DiagramFilter:
    element_types: set[str] = field(default_factory=lambda: set(ELEMENT_TYPES))
    relationship_types: set[str] = field(default_factory=lambda: set(RELATIONSHIP_TYPES))
    # (relationship type, source type, target type), None for any
    hidden: list[tuple[Optional[str], Optional[str], Optional[str]]] = field(default_factory=list)

    def is_default(self) -> bool:
        return (len(self.element_types) == len(ELEMENT_TYPES) and len(self.relationship_types) == len(RELATIONSHIP_TYPES)
                and not self.hidden)

    def matching_viewpoint(self) -> Optional[str]:
        if self.hidden:
            return None
        for key, (_, els, rels) in VIEWPOINTS.items():
            if self.element_types == set(els) and self.relationship_types == set(rels):
                return key
        return None

    def encode(self) -> str:
        if self.is_default():
            return ""
        vp = self.matching_viewpoint()
        if vp:
            return f"vp:{vp}"

        def part(every: list[str], shown_set: set[str], inc: str, exc: str) -> Optional[str]:
            shown = [t for t in every if t in shown_set]
            hidden = [t for t in every if t not in shown_set]
            if not hidden:
                return None
            return f"{inc}:{'.'.join(shown)}" if len(shown) < len(hidden) else f"{exc}:{'.'.join(hidden)}"

        rules = ("hr:" + ".".join("-".join(x or "*" for x in rule) for rule in self.hidden)) if self.hidden else None
        parts = [part(ELEMENT_TYPES, self.element_types, "ie", "xe"),
                 part(RELATIONSHIP_TYPES, self.relationship_types, "ir", "xr"), rules]
        return "~".join(p for p in parts if p)


# ---------------------------------------------------------------- p=: property options (PropertyOptions.encode)

FILTER_OPS = ("has", "missing", "eq", "contains", "ne")


def _component(s: str) -> str:
    """encodeURIComponent, then '.' and '~' escaped too (they separate the parts)."""
    return quote(s, safe="-_.!~*'()").replace(".", "%2E").replace("~", "%7E")


@dataclass
class PropertyOptions:
    label: str = ""
    colour: str = ""
    filter_name: str = ""
    filter_op: str = "has"
    filter_value: str = ""
    lang: str = ""
    # 3.29.0: more conditions after the first, each (join, name, op, value): join "and" adds it to the group, "or"
    # starts a new group (AND binds tighter than OR); written as fa: and fo: after f:
    filter_more: list = field(default_factory=list)

    def encode(self) -> str:
        parts = []
        if self.label:
            parts.append(f"l:{_component(self.label)}")
        if self.colour:
            parts.append(f"c:{_component(self.colour)}")
        if self.filter_name:
            parts.append(f"f:{_component(self.filter_name)}.{self.filter_op}.{_component(self.filter_value)}")
            for join, name, op, value in self.filter_more:
                parts.append(f"f{'a' if join == 'and' else 'o'}:{_component(name)}.{op}.{_component(value)}")
        if self.lang:
            parts.append(f"g:{_component(self.lang)}")
        return "~".join(parts)


# ---------------------------------------------------------------- lo=: layout (LayoutPrefs.encode)

PRESETS = {"compact": (0.6, 7), "balanced": (1.0, 7), "readable": (1.6, 20)}
ROUTING = {"orthogonal": "o", "polyline": "p", "splines": "s"}


def _js_number(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else f"{v:g}"


@dataclass
class LayoutPrefs:
    spacing: float = 1.0
    thoroughness: int = 7
    routing: str = "orthogonal"
    hubs: bool = True

    def __post_init__(self):
        self.spacing = max(0.4, min(2.5, round(float(self.spacing) * 10) / 10))
        self.thoroughness = max(1, min(50, round(self.thoroughness)))

    def preset(self) -> Optional[str]:
        if self.routing != "orthogonal" or not self.hubs:
            return None
        return next((k for k, (s, t) in PRESETS.items() if s == self.spacing and t == self.thoroughness), None)

    def encode(self) -> str:
        if self.preset() == "balanced":
            return ""
        return "_".join([f"s{_js_number(self.spacing)}", f"t{self.thoroughness}", "la", "pa",
                         f"r{ROUTING[self.routing]}", f"h{1 if self.hubs else 0}"])


# ---------------------------------------------------------------- n=: nesting (nestingMode)

NESTING_MODES = {"off": 0, "on": 1, "on with assignment": 2, "groupings": 3, "groupings with assignment": 4}

# ---------------------------------------------------------------- the whole recipe (writeHash, readable)


def _param(value: str) -> str:
    """A value as URLSearchParams.toString() writes it, with '~', ':', '!' and '@' kept readable."""
    s = quote_plus(value, safe="*-._")
    return s.replace("%7E", "~").replace("%3A", ":").replace("%21", "!").replace("%40", "@")


def recipe(d: str, f: str = "", p: str = "", lo: str = "", n: int = 0) -> str:
    """d=…&f=…&p=…&lo=…&n=…, as the Browser writes the link of a generated diagram (empty parts left out)."""
    parts = [("d", d), ("f", f), ("p", p), ("lo", lo), ("n", str(n))]
    return "&".join(f"{k}={_param(v)}" for k, v in parts if v)
