"""
Recipe scripts (3.24.0): what the statements mean, and the recipes a script makes in a model.

`compile_script(db, model_id, text)` reads the script (syntax.py), resolves what it names in the model (elements,
property names, folders), expands every `for each` and writes each diagram as the recipe of a Browser link
(links.py). Nothing is changed in the model; run.py compares the result with the recipes made before and applies it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from sqlalchemy.orm import Session

from app.models.element import Element
from app.models.organization import Organization
from app.models.property_definition import PropertyDefinition
from app.models.property_value import PropertyValue
from app.services.recipe_script import links
from app.services.recipe_script.syntax import (
    Cursor,
    Problem,
    ScriptError,
    Statement,
    Token,
    parse,
    suggest,
    tokenize,
)

FOR_EACH_DEFAULT_MAX = 50
FOR_EACH_LIMIT = 1000
RECIPES_LIMIT = 1000
NAME_MAX = 500
SCRIPT_NAME_MAX = 255

ELEMENT_TYPES = {t.lower(): t for t in links.ELEMENT_TYPES}
RELATIONSHIP_TYPES = {t.lower(): t for t in links.RELATIONSHIP_TYPES}
LAYER_WORDS = {**{k: k for k in links.LAYER_KEYS}, "implementation-migration": "implementation",
               "implementationmigration": "implementation", "migration": "implementation"}
WHAT_WORDS = ("neighbourhood", "neighborhood", "impact", "dependencies", "elements", "paths", "all", "layer", "folder",
              "relationships", "whole")
OPTION_WORDS = ("hide", "show", "viewpoint", "only", "label", "colour", "color", "language", "nesting", "layout", "lines",
                "bundle", "spacing", "effort", "documentation")
TOP_WORDS = ("script", "defaults", "diagram", "for")


def pretty_type(t: str) -> str:
    return re.sub(r"([a-z])([A-Z])", r"\1 \2", t)


# ================================================================ what a script says

@dataclass
class Cond:
    kind: str  # and, or, not, prop, name, type, folder, layer
    parts: list["Cond"] = field(default_factory=list)
    token: Optional[Token] = None
    op: str = ""
    value: str = ""


@dataclass
class Selection:
    token: Token
    types: Optional[list[str]] = None
    cond: Optional[Cond] = None
    max: Optional[int] = None


@dataclass
class Ref:
    kind: str  # it, name, ref, all
    token: Token
    type: Optional[str] = None
    selection: Optional[Selection] = None


@dataclass
class What:
    kind: str
    token: Token
    subject: Optional[list[Ref]] = None  # None: the current element (`it`)
    depth: Optional[int] = None
    direction: str = "both"
    in_types: Optional[list[str]] = None
    out_types: Optional[list[str]] = None
    via: Optional[list[str]] = None
    source: Optional[Ref] = None
    target: Optional[Ref] = None
    type: str = ""
    path: Optional[Token] = None


@dataclass
class Option:
    kind: str
    token: Token
    value: object = None


@dataclass
class Template:
    token: Token
    parts: list  # str, or ("name",), ("type",), ("prop", name, default, token)

    def uses_element(self) -> bool:
        return any(not isinstance(p, str) for p in self.parts)


@dataclass
class Diagram:
    line: int
    name: Template
    what: Optional[What] = None
    options: list[Option] = field(default_factory=list)
    documentation: Optional[Template] = None
    each: Optional[Selection] = None


@dataclass
class Script:
    name: Optional[str] = None
    name_token: Optional[Token] = None
    defaults: list[Option] = field(default_factory=list)
    diagrams: list[Diagram] = field(default_factory=list)


class Problems:
    def __init__(self):
        self.errors: list[Problem] = []
        self.warnings: list[Problem] = []

    def error(self, e: ScriptError, line: int) -> None:
        self.errors.append(Problem(e.line or line, e.message, e.column))

    def warn(self, line: int, message: str) -> None:
        if not any(w.line == line and w.message == message for w in self.warnings):
            self.warnings.append(Problem(line, message))


# ---------------------------------------------------------------- reading the statements

def _type(tok: Token, *, element: bool = True, relationship: bool = False) -> str:
    word = tok.text.lower() if tok.kind == "word" else ""
    if element and word in ELEMENT_TYPES:
        return ELEMENT_TYPES[word]
    if relationship and word in RELATIONSHIP_TYPES:
        return RELATIONSHIP_TYPES[word]
    kinds = " or ".join(k for k, on in (("element type", element), ("relationship type", relationship)) if on)
    pool = (list(ELEMENT_TYPES.values()) + ["Junction"] if element else []) \
        + (list(RELATIONSHIP_TYPES.values()) if relationship else [])
    raise ScriptError(f"Unknown {kinds} {tok.show()}{suggest(tok.text, pool)}.", tok)


JUNCTIONS = ["AndJunction", "OrJunction"]


def _element_types(tok: Token) -> list[str]:
    """An element type, or 'Junction' for both kinds of junction."""
    if tok.is_word("junction", "junctions"):
        return list(JUNCTIONS)
    return [_type(tok)]


def _layer(tok: Token) -> str:
    word = tok.text.lower() if tok.kind in ("word", "string") else ""
    if word in LAYER_WORDS:
        return LAYER_WORDS[word]
    raise ScriptError(f"Unknown layer {tok.show()}{suggest(tok.text, list(links.LAYER_KEYS))}; the layers are "
                      + ", ".join(links.LAYER_KEYS) + ".", tok)


def _types(c: Cursor, what: str, *, element: bool = False, relationship: bool = True) -> list[str]:
    out = [_type(c.next(what), element=element, relationship=relationship)]
    while c.accept_punct(","):
        out.append(_type(c.next(what), element=element, relationship=relationship))
    return out


def _value(c: Cursor) -> str:
    tok = c.next("A value")
    if tok.kind not in ("string", "number"):
        raise ScriptError(f'A value is written in quotes, e.g. "Sales"; found {tok.show()}.', tok)
    return tok.text


def _comparison(c: Cursor) -> tuple[str, str]:
    """= / != / contains and the value."""
    tok = c.peek()
    if tok is not None and tok.kind == "punct" and tok.text in ("=", "!="):
        c.i += 1
        return ("eq" if tok.text == "=" else "ne"), _value(c)
    if c.accept("contains"):
        return "contains", _value(c)
    found = tok.show() if tok else "the end of the line"
    raise ScriptError(f"Expected =, != or contains, found {found}.", tok or c.tokens[-1])


def _condition(c: Cursor) -> Cond:
    left = _and(c)
    parts = [left]
    while c.accept("or"):
        parts.append(_and(c))
    return parts[0] if len(parts) == 1 else Cond("or", parts)


def _and(c: Cursor) -> Cond:
    parts = [_not(c)]
    while c.accept("and"):
        parts.append(_not(c))
    return parts[0] if len(parts) == 1 else Cond("and", parts)


def _not(c: Cursor) -> Cond:
    if c.accept("not"):
        return Cond("not", [_not(c)])
    tok = c.next("A condition")
    if tok.kind == "punct" and tok.text == "(":
        inner = _condition(c)
        if not c.accept_punct(")"):
            raise ScriptError("A ')' is missing.", c.peek() or tok)
        return inner
    if tok.kind == "prop":
        nxt = c.peek()
        if nxt is not None and (nxt.is_word("contains") or (nxt.kind == "punct" and nxt.text in ("=", "!="))):
            op, value = _comparison(c)
            return Cond("prop", token=tok, op=op, value=value)
        return Cond("prop", token=tok, op="has")
    if tok.is_word("name"):
        op, value = _comparison(c)
        return Cond("name", token=tok, op=op, value=value)
    if tok.is_word("type"):
        eq = c.next("= or !=")
        if not (eq.kind == "punct" and eq.text in ("=", "!=")):
            raise ScriptError(f"Expected = or != after type, found {eq.show()}.", eq)
        return Cond("type", token=tok, op="eq" if eq.text == "=" else "ne", value=_type(c.next("An element type")))
    if tok.is_word("in"):
        return _in(c, tok)
    raise ScriptError(f"Expected a condition (@Property, name, type, in folder, in layer, not, a bracket), found "
                      f"{tok.show()}.", tok)


def _in(c: Cursor, tok: Token) -> Cond:
    if c.accept("folder"):
        path = c.next("The folder")
        if path.kind not in ("string", "ref"):
            raise ScriptError('A folder is written as its path in quotes ("Application/Sales") or #identifier.', path)
        return Cond("folder", token=path)
    if c.accept("layer"):
        return Cond("layer", token=tok, value=_layer(c.next("The layer")))
    raise ScriptError("Expected 'in folder \"…\"' or 'in layer …'.", c.peek() or tok)


def _starts_condition(tok: Optional[Token]) -> bool:
    return tok is not None and (tok.kind == "prop" or tok.is_word("not", "name", "type")
                                or (tok.kind == "punct" and tok.text == "("))


def _selection(c: Cursor, start: Token, *, each: bool, bare: bool = False) -> Selection:
    sel = Selection(start)
    conds: list[Cond] = []
    first = c.peek()
    if bare and _starts_condition(first):
        conds.append(_condition(c))  # 3.30.0: a search's selection may start with its condition ("where" implied)
    elif bare and first is not None and first.is_word("where", "in"):
        pass  # no types: any element
    elif not c.accept("element", "elements"):
        sel.types = _element_types(c.next("An element type, or 'element'"))
        while c.accept_punct(","):
            sel.types += _element_types(c.next("An element type"))
    while not c.done():
        tok = c.peek()
        if tok.is_word("in"):
            c.i += 1
            conds.append(_in(c, tok))
        elif tok.is_word("where"):
            c.i += 1
            conds.append(_condition(c))
        elif each and tok.is_word("max"):
            c.i += 1
            sel.max = int(c.number("The most elements", 1, FOR_EACH_LIMIT)[0])
        else:
            break
    if conds:
        sel.cond = conds[0] if len(conds) == 1 else Cond("and", conds)
    return sel


def parse_selection(text: str) -> Selection:
    """
    3.30.0: a selection on its own, as the search's `select` parameter gives it: what follows `for each`, without
    `max`; it may also start with `where`, `in` or a condition, which select among all elements. Raises ScriptError.
    """
    tokens = tokenize(text, 1)
    if not tokens:
        raise ScriptError("The selection is empty.", line=1)
    c = Cursor(Statement(tokens, 1))
    sel = _selection(c, tokens[0], each=False, bare=True)
    tok = c.peek()
    if tok is not None:
        raise ScriptError(f"Unexpected {tok.show()} here; a selection goes on with in folder, in layer or where.", tok)
    return sel


def _ref(c: Cursor, *, allow_all: bool) -> Ref:
    tok = c.next("An element")
    if tok.is_word("it"):
        return Ref("it", tok)
    if tok.kind == "string":
        return Ref("name", tok)
    if tok.kind == "ref":
        return Ref("ref", tok)
    if tok.is_word("all") and allow_all:
        return Ref("all", tok, selection=_selection(c, tok, each=False))
    if tok.kind == "word" and tok.text.lower() in ELEMENT_TYPES:
        name = c.next("The name of the element")
        if name.kind != "string":
            raise ScriptError(f'After an element type comes the name in quotes, e.g. {tok.text} "ERP".', name)
        return Ref("name", name, type=ELEMENT_TYPES[tok.text.lower()])
    raise ScriptError(f'Expected an element: it, a name in quotes, Type "name", #identifier or all …; found '
                      f"{tok.show()}.", tok)


def _refs(c: Cursor) -> list[Ref]:
    refs = [_ref(c, allow_all=True)]
    while c.accept_punct(","):
        refs.append(_ref(c, allow_all=False))
    if refs[0].kind == "all" and len(refs) > 1:
        raise ScriptError("'all …' names the elements alone; it is not combined with others.", refs[1].token)
    return refs


def _side(stmt: Statement) -> tuple[str, Optional[list[str]]]:
    """
    An 'incoming …' / 'outgoing …' line under a neighbourhood: its direction and types (None: all; 3.29.0 []: none,
    that side is not walked).
    """
    c = Cursor(stmt, 1)
    if c.accept("all"):
        c.end()
        return stmt.keyword, None
    if c.accept("none"):
        c.end()
        return stmt.keyword, []
    types = _types(c, "A relationship type")
    c.end()
    return stmt.keyword, types


def _what(stmt: Statement) -> What:
    c = Cursor(stmt)
    first = c.next("What the diagram shows")
    kind = "neighbourhood" if first.is_word("neighborhood") else first.text.lower()
    w = What(kind, first)
    seen: set[str] = set()

    def once(tok: Token) -> None:
        key = tok.text.lower()
        if key in seen:
            raise ScriptError(f"'{tok.text}' is given twice.", tok)
        seen.add(key)

    if kind in ("neighbourhood", "impact", "dependencies"):
        clauses = ("of", "depth", "incoming", "outgoing", "both") if kind == "neighbourhood" else ("of", "depth", "via")
        while not c.done():
            tok = c.next("A clause")
            word = tok.text.lower() if tok.kind == "word" else ""
            if word not in clauses:
                raise ScriptError(f"Unexpected {tok.show()} here; a {kind} takes "
                                  + ", ".join(clauses) + f"{suggest(tok.text, clauses)}.", tok)
            if word in ("incoming", "outgoing", "both"):
                if "direction" in seen:
                    raise ScriptError("The direction is given twice.", tok)
                seen.add("direction")
                w.direction = {"incoming": "in", "outgoing": "out", "both": "both"}[word]
                continue
            once(tok)
            if word == "of":
                w.subject = _refs(c)
            elif word == "depth":
                low, high = (0, 3) if kind == "neighbourhood" else (1, 10)
                w.depth = int(c.number("The depth", low, high)[0])
            elif word == "via":
                w.via = _types(c, "A relationship type")
        if stmt.children:
            if kind != "neighbourhood":
                raise ScriptError(f"A {kind} has no lines under it.", stmt.children[0].tokens[0])
            if "direction" in seen:
                raise ScriptError("Give the direction either on this line or as incoming/outgoing lines under it.",
                                  first)
            sides: dict[str, Optional[list[str]]] = {}
            for child in stmt.children:
                if child.keyword not in ("incoming", "outgoing"):
                    raise ScriptError(f"Under a neighbourhood come 'incoming …' and 'outgoing …' lines, not "
                                      f"{child.tokens[0].show()}.", child.tokens[0])
                if child.keyword in sides:
                    raise ScriptError(f"'{child.keyword}' is given twice.", child.tokens[0])
                if child.children:
                    raise ScriptError("Nothing is indented under this line.", child.children[0].tokens[0])
                key, types = _side(child)
                sides[key] = types
            # 3.29.0: 'incoming none' / 'outgoing none': that side is not walked
            if all(v == [] for v in sides.values()):
                raise ScriptError("A neighbourhood walks at least one way: not both incoming and outgoing none.",
                                  stmt.children[0].tokens[0])
            sides = {k: v for k, v in sides.items() if v != []}
            w.direction = "both" if len(sides) == 2 else ("in" if "incoming" in sides else "out")
            w.in_types = sides.get("incoming")
            w.out_types = sides.get("outgoing")
        return w
    if stmt.children:
        raise ScriptError(f"A diagram of {kind} has no lines under it.", stmt.children[0].tokens[0])
    if kind == "elements":
        w.subject = _refs(c)
    elif kind == "paths":
        while not c.done():
            tok = c.next("from or to")
            if not tok.is_word("from", "to"):
                raise ScriptError(f"Paths take 'from' and 'to', not {tok.show()}.", tok)
            once(tok)
            ref = _ref(c, allow_all=False)
            if tok.is_word("from"):
                w.source = ref
            else:
                w.target = ref
        if w.target is None:
            raise ScriptError("Paths need 'to …': paths to \"Payment Gateway\" (from the current element), or paths "
                              "from … to ….", first)
    elif kind == "all":
        w.type = _type(c.next("An element type"))
    elif kind == "layer":
        w.type = _layer(c.next("The layer"))
    elif kind == "folder":
        path = c.next("The folder")
        if path.kind not in ("string", "ref"):
            raise ScriptError('A folder is written as its path in quotes ("Application/Sales") or #identifier.', path)
        w.path = path
    elif kind == "relationships":
        w.type = _type(c.next("A relationship type"), element=False, relationship=True)
    elif kind == "whole":
        c.expect("model")
    c.end()
    return w


def _hide_items(c: Cursor) -> list[tuple]:
    tok = c.next("What to hide")
    if tok.is_word("junction", "junctions"):
        return [("element", t) for t in JUNCTIONS]
    return [_hide_item(c, tok)]


def _hide_item(c: Cursor, tok: Token) -> tuple:
    if tok.is_word("layer"):
        return ("layer", _layer(c.next("The layer")))
    nxt = c.peek()
    if nxt is not None and nxt.is_word("from"):  # a rule: <RelType|any> from <Type|any|relationship> to <…>
        rel = None if tok.is_word("any") else _type(tok, element=False, relationship=True)
        c.i += 1
        source = _end(c.next("The source type"))
        c.expect("to")
        target = _end(c.next("The target type"))
        return ("rule", (rel, source, target))
    t = _type(tok, element=True, relationship=True)
    return ("element" if t in links.ELEMENT_TYPES else "relationship", t)


def _end(tok: Token) -> Optional[str]:
    if tok.is_word("any"):
        return None
    if tok.is_word("relationship"):
        return links.REL_END
    return _type(tok)


def _option(stmt: Statement) -> Option:
    c = Cursor(stmt)
    tok = c.next("An option")
    word = tok.text.lower()
    if stmt.children:
        raise ScriptError("Nothing is indented under an option.", stmt.children[0].tokens[0])
    if word in ("hide", "show"):
        if word == "show":
            c.expect("only")
        items = _hide_items(c)
        while c.accept_punct(","):
            items += _hide_items(c)
        if word == "show" and any(k == "rule" for k, _ in items):
            raise ScriptError("'show only' takes types and layers; a rule (… from … to …) goes with 'hide'.", tok)
        c.end()
        return Option("hide" if word == "hide" else "show", tok, items)
    if word == "viewpoint":
        v = c.next("The viewpoint")
        key = _viewpoint(v)
        c.end()
        return Option("viewpoint", tok, key)
    if word == "only":
        # 3.29.0: conditions on properties joined by and / or (and binds tighter; no brackets)
        c.expect("where")
        conds = []
        join = None
        while True:
            negated = bool(c.accept("not"))
            prop = c.next("A property")
            if prop.kind == "punct" and prop.text == "(":
                raise ScriptError("'only where' joins its conditions with and / or, without brackets: and binds "
                                  "tighter, e.g. only where @A = \"x\" and @B or @C.", prop)
            if prop.kind != "prop":
                raise ScriptError(f"'only where' takes conditions on properties, e.g. only where @Status = \"Live\" "
                                  f"and @Owner; found {prop.show()}.", prop)
            op, value = "has", ""
            nxt = c.peek()
            if not negated and nxt is not None and (nxt.is_word("contains") or (nxt.kind == "punct" and nxt.text in ("=", "!="))):
                op, value = _comparison(c)
            conds.append((join, prop, "missing" if negated else op, value))
            if c.accept("and"):
                join = "and"
            elif c.accept("or"):
                join = "or"
            else:
                break
        c.end()
        return Option("only", tok, conds)
    if word == "label":
        prop = c.next("A property")
        if prop.kind != "prop":
            raise ScriptError(f"'label' takes a property, e.g. label @Owner; found {prop.show()}.", prop)
        c.end()
        return Option("label", tok, prop)
    if word in ("colour", "color"):
        c.expect("by")
        prop = c.next("A property")
        if prop.kind != "prop":
            raise ScriptError(f"'colour by' takes a property, e.g. colour by @Lifecycle; found {prop.show()}.", prop)
        c.end()
        return Option("colour", tok, prop)
    if word == "language":
        lang = c.next("The language")
        if lang.kind not in ("word", "string"):
            raise ScriptError("The language is a code such as en or cs.", lang)
        c.end()
        return Option("language", tok, lang.text)
    if word == "nesting":
        words = []
        while not c.done():
            words.append(c.next("").text.lower())
        mode = " ".join(words)
        if mode not in links.NESTING_MODES:
            raise ScriptError("Nesting is one of: " + ", ".join(links.NESTING_MODES) + ".", tok)
        return Option("nesting", tok, links.NESTING_MODES[mode])
    if word == "layout":
        p = c.next("The layout")
        if not p.is_word(*links.PRESETS):
            raise ScriptError(f"The layout is compact, balanced or readable, not {p.show()}.", p)
        c.end()
        return Option("layout", tok, p.text.lower())
    if word == "lines":
        p = c.next("The lines")
        if not p.is_word(*links.ROUTING):
            raise ScriptError(f"Lines are orthogonal, polyline or splines, not {p.show()}.", p)
        c.end()
        return Option("lines", tok, p.text.lower())
    if word == "bundle":
        p = c.next("on or off")
        if not p.is_word("on", "off"):
            raise ScriptError(f"Bundle is on or off, not {p.show()}.", p)
        c.end()
        return Option("bundle", tok, p.text.lower() == "on")
    if word == "spacing":
        value = c.number("The spacing", 0.4, 2.5, integer=False)[0]
        c.end()
        return Option("spacing", tok, value)
    if word == "effort":
        value = c.number("The effort", 1, 50)[0]
        c.end()
        return Option("effort", tok, int(value))
    if word == "documentation":
        text = c.string("The documentation")
        c.end()
        return Option("documentation", tok, _template(text))
    raise ScriptError(f"Unknown option {tok.show()}{suggest(tok.text, OPTION_WORDS)}.", tok)


def _viewpoint(tok: Token) -> str:
    def norm(s: str) -> str:
        return re.sub(r"[^a-z]", "", s.lower())
    want = norm(tok.text)
    for key, (label, _, _) in links.VIEWPOINTS.items():
        if want in (norm(key), norm(label)):
            return key
    names = [label for label, _, _ in links.VIEWPOINTS.values()]
    raise ScriptError(f"Unknown viewpoint {tok.show()}{suggest(tok.text, names)}; the viewpoints are "
                      + ", ".join(f'"{n}"' for n in names) + ".", tok)


# The element's attributes in a template: {name}, {type}; 3.27.0 {id} (the API's) and {xmi} (its XMI identifier, also
# written {xmi identifier}, {xmiIdentifier} or {identifier}); case, spaces, '_' and '-' do not matter
ELEMENT_PLACEHOLDERS = {"name": "name", "type": "type", "id": "id", "xmi": "xmi", "xmiidentifier": "xmi",
                        "identifier": "xmi"}
_PLACEHOLDER = re.compile(r"\{\{|\}\}|\{([^{}]*)\}")
# {@Owner}, {@"Go live"}, and a text for elements without it: {@Owner or 'n/a'}, {@Owner or n/a}
_PROP_PLACEHOLDER = re.compile(r"""^\s*@(?:"([^"]+)"|'([^']+)'|([\w.\-]+))\s*(?:or\s+(?:"([^"]*)"|'([^']*)'|(.*?))\s*)?$""",
                               re.I)


def _template(tok: Token) -> Template:
    parts: list = []
    pos = 0
    text = tok.text
    for m in _PLACEHOLDER.finditer(text):
        if m.start() > pos:
            parts.append(text[pos:m.start()])
        pos = m.end()
        if m.group(0) in ("{{", "}}"):
            parts.append(m.group(0)[0])
            continue
        inner = m.group(1).strip()
        word = re.sub(r"[\s_-]", "", inner.lower())
        if word in ELEMENT_PLACEHOLDERS:
            parts.append((ELEMENT_PLACEHOLDERS[word],))
            continue
        pm = _PROP_PLACEHOLDER.match(inner)
        if not pm:
            raise ScriptError(f"Unknown placeholder {{{inner}}}: the placeholders are {{name}}, {{type}}, {{id}}, {{xmi}}, {{@Property}} "
                              f"and {{@Property or 'text'}}; write {{{{ and }}}} for braces.", tok)
        default = next((g for g in pm.group(4, 5, 6) if g is not None), None)
        parts.append(("prop", pm.group(1) or pm.group(2) or pm.group(3), default, tok))
    if pos < len(text):
        parts.append(text[pos:])
    stray = [p for p in parts if isinstance(p, str) and ("{" in p or "}" in p) and p not in ("{", "}")]
    if stray:
        raise ScriptError("A '{' or '}' without its pair; write {{ and }} for braces.", tok)
    return Template(tok, parts)


def _diagram(stmt: Statement, each: Optional[Selection], problems: Problems) -> Optional[Diagram]:
    c = Cursor(stmt, 1)
    name = c.string("The name of the diagram")
    c.end()
    d = Diagram(stmt.line, _template(name), each=each)
    if d.name.uses_element() and each is None:
        raise ScriptError("{name}, {type}, {id}, {xmi} and {@Property} name the current element; they are used in "
                          "'for each'.",
                          name)
    errors_before = len(problems.errors)
    for child in stmt.children:
        try:
            if child.keyword in WHAT_WORDS:
                if d.what is not None:
                    raise ScriptError("A diagram shows one thing; this is the second.", child.tokens[0])
                d.what = _what(child)
            elif child.keyword in OPTION_WORDS:
                opt = _option(child)
                if opt.kind == "documentation":
                    if each is None and opt.value.uses_element():
                        raise ScriptError("{name}, {type}, {id}, {xmi} and {@Property} are used in 'for each'.", opt.token)
                    d.documentation = opt.value
                else:
                    d.options.append(opt)
            else:
                tok = child.tokens[0]
                raise ScriptError(f"Unknown line {tok.show()} in a diagram"
                                  f"{suggest(tok.text, WHAT_WORDS + OPTION_WORDS)}; a diagram has what it shows "
                                  "(neighbourhood, impact, …) and options (hide, layout, …).", tok)
        except ScriptError as e:
            problems.error(e, child.line)
    if d.what is None:
        if len(problems.errors) > errors_before:
            return None  # a line of it has an error already, most likely the one meant to say what it shows
        problems.errors.append(Problem(stmt.line, "A diagram needs what it shows: neighbourhood, impact, dependencies, "
                                       "elements, paths, all, layer, folder, relationships or whole model."))
        return None
    if each is None and _mentions_it(d.what):
        problems.errors.append(Problem(stmt.line, "'it' and a diagram without 'of …' are about the current element of "
                                       "'for each'; outside of it, name the elements (of \"ERP\")."))
        return None
    return d


def _mentions_it(w: What) -> bool:
    if w.kind in ("neighbourhood", "impact", "dependencies") and w.subject is None:
        return True
    if w.kind == "paths" and w.source is None:
        return True
    refs = (w.subject or []) + [r for r in (w.source, w.target) if r]
    return any(r.kind == "it" for r in refs)


def read_script(text: str, problems: Problems, *, single: bool = False) -> Script:
    """The statements of a script. `single` (3.25.0): the script of one recipe, which is one diagram block alone."""
    statements, found = parse(text)
    problems.errors.extend(found)
    script = Script()
    for stmt in statements:
        try:
            word = stmt.keyword
            if single and word in ("script", "for"):
                raise ScriptError("The script of one recipe is a diagram block alone, without "
                                  + ("'script'" if word == "script" else "'for each'") + ".", stmt.tokens[0])
            if word == "script":
                if script.name_token is not None:
                    raise ScriptError("The script is named twice.", stmt.tokens[0])
                c = Cursor(stmt, 1)
                tok = c.string("The name of the script")
                c.end()
                if not tok.text.strip() or len(tok.text) > SCRIPT_NAME_MAX:
                    raise ScriptError(f"The name of a script is 1 to {SCRIPT_NAME_MAX} characters long.", tok)
                if stmt.children:
                    raise ScriptError("Nothing is indented under 'script'.", stmt.children[0].tokens[0])
                script.name, script.name_token = tok.text.strip(), tok
            elif word == "defaults":
                Cursor(stmt, 1).end()
                if script.defaults or script.diagrams:
                    raise ScriptError("'defaults' comes once, before the first diagram.", stmt.tokens[0])
                for child in stmt.children:
                    try:
                        if child.keyword not in OPTION_WORDS:
                            tok = child.tokens[0]
                            raise ScriptError(f"Under 'defaults' come options (hide, layout, nesting, …), not "
                                              f"{tok.show()}{suggest(tok.text, OPTION_WORDS)}.", tok)
                        opt = _option(child)
                        if opt.kind == "documentation":
                            raise ScriptError("Documentation belongs to a diagram, not to the defaults.", opt.token)
                        script.defaults.append(opt)
                    except ScriptError as e:
                        problems.error(e, child.line)
            elif word == "diagram":
                d = _diagram(stmt, None, problems)
                if d:
                    script.diagrams.append(d)
            elif word == "for":
                c = Cursor(stmt, 1)
                sel: Optional[Selection] = None
                try:
                    c.expect("each")
                    sel = _selection(c, stmt.tokens[0], each=True)
                    c.end()
                except ScriptError as e:  # its diagrams are still checked
                    problems.error(e, stmt.line)
                if not stmt.children:
                    raise ScriptError("Under 'for each' come the diagrams to make for each element.", stmt.tokens[0])
                for child in stmt.children:
                    try:
                        if child.keyword != "diagram":
                            raise ScriptError(f"Under 'for each' come diagrams (diagram \"…\"), not "
                                              f"{child.tokens[0].show()}.", child.tokens[0])
                        d = _diagram(child, sel or Selection(stmt.tokens[0]), problems)
                        if d and sel:
                            script.diagrams.append(d)
                    except ScriptError as e:
                        problems.error(e, child.line)
            else:
                tok = stmt.tokens[0]
                raise ScriptError(f"Unknown statement {tok.show()}{suggest(tok.text, TOP_WORDS + ('for each',))}; a "
                                  "script has script, defaults, diagram and for each.", tok)
        except ScriptError as e:
            problems.error(e, stmt.line)
    if single:
        diagram_lines = [s.line for s in statements if s.keyword == "diagram"]
        if not diagram_lines and not problems.errors:
            problems.errors.append(Problem(1, 'The script of a recipe is one diagram: diagram "…" and, indented under '
                                              "it, what it shows and its options."))
        for line in diagram_lines[1:]:
            problems.errors.append(Problem(line, "The script of a recipe has one diagram; this is another."))
    elif script.name_token is None:
        problems.errors.insert(0, Problem(1, 'A script starts with its name: script "…". Running it again updates '
                                          "the recipes it made."))
    return script


# ================================================================ the model

@dataclass
class El:
    id: int
    xmi: Optional[str]
    type: str
    name: str

    @property
    def token(self) -> str:
        return links.token(self.id, self.xmi)

    def show(self) -> str:
        return f"{self.type} \"{self.name}\" ({self.token})" if self.name else f"{self.type} {self.token}"


class ModelData:
    """What a script reads of a model: its elements, the property values it asks for, its folders."""

    def __init__(self, db: Session, model_id: int):
        self.db = db
        self.model_id = model_id
        rows = db.query(Element.id, Element.xmi_identifier, Element.type, Element.name) \
            .filter(Element.model_id == model_id).order_by(Element.id).all()
        self.elements = [El(r.id, r.xmi_identifier, r.type, r.name or "") for r in rows]
        self.by_id = {e.id: e for e in self.elements}
        self.by_token = {e.token: e for e in self.elements}
        self.by_xmi = {e.xmi: e for e in self.elements if e.xmi}
        self._by_name: Optional[dict[str, list[El]]] = None
        self.definitions = {r.name: r.id for r in db.query(PropertyDefinition.name, PropertyDefinition.id)
                            .filter(PropertyDefinition.model_id == model_id)}
        self._folded_definitions = {}
        for name in self.definitions:
            self._folded_definitions.setdefault(name.casefold(), name)
        self._values: dict[str, dict[int, list[str]]] = {}
        self._folders = None

    # -------------------------------------------------------- elements by name

    def named(self, name: str, type_: Optional[str]) -> list[El]:
        if self._by_name is None:
            self._by_name = {}
            for e in self.elements:
                self._by_name.setdefault(e.name.casefold(), []).append(e)
        found = self._by_name.get(name.casefold(), [])
        if type_:
            found = [e for e in found if e.type == type_]
        exact = [e for e in found if e.name == name]
        return exact or found

    # -------------------------------------------------------- properties

    def property_name(self, tok: Token) -> str:
        if tok.text in self.definitions:
            return tok.text
        folded = self._folded_definitions.get(tok.text.casefold())
        if folded:
            return folded
        raise ScriptError(f"The model has no property {tok.show()}{suggest(tok.text, list(self.definitions))}.", tok)

    def values(self, name: str) -> dict[int, list[str]]:
        """{element id: [values]} of a property."""
        if name not in self._values:
            out: dict[int, list[str]] = {}
            rows = self.db.query(PropertyValue.element_id, PropertyValue.value) \
                .filter(PropertyValue.property_definition_id == self.definitions[name],
                        PropertyValue.element_id.isnot(None))
            for element_id, value in rows:
                out.setdefault(element_id, []).append(value or "")
            self._values[name] = out
        return self._values[name]

    # -------------------------------------------------------- folders

    def _load_folders(self):
        if self._folders is None:
            rows = self.db.query(Organization.id, Organization.parent_id, Organization.label, Organization.xmi_identifier,
                                 Organization.sort_order, Organization.ref_element_id, Organization.ref_relationship_id,
                                 Organization.ref_view_id).filter(Organization.model_id == self.model_id) \
                .order_by(Organization.sort_order, Organization.id).all()
            folders = {r.id: r for r in rows if r.ref_element_id is None and r.ref_relationship_id is None
                       and r.ref_view_id is None}
            children: dict[Optional[int], list] = {}
            for r in folders.values():
                children.setdefault(r.parent_id, []).append(r)
            filed: dict[int, list[int]] = {}
            for r in rows:
                if r.ref_element_id is not None and r.parent_id is not None:
                    filed.setdefault(r.parent_id, []).append(r.ref_element_id)
            self._folders = (folders, children, filed)
        return self._folders

    def folder(self, tok: Token):
        folders, children, _ = self._load_folders()
        if tok.kind == "ref":
            for r in folders.values():
                if r.xmi_identifier and (r.xmi_identifier == tok.text or links.escape_ref(r.xmi_identifier) == tok.text):
                    return r
            if tok.text.isdigit() and int(tok.text) in folders:  # 3.25.0: a folder without an identifier, by its id
                return folders[int(tok.text)]
            raise ScriptError(f"The model has no folder #{tok.text}.", tok)
        labels = [p.strip() for p in tok.text.strip("/").split("/") if p.strip()]
        if not labels:
            raise ScriptError("A folder path names at least one folder.", tok)
        parent, found = None, None
        for depth, label in enumerate(labels):
            siblings = children.get(parent, [])
            found = next((r for r in siblings if (r.label or "") == label), None) \
                or next((r for r in siblings if (r.label or "").casefold() == label.casefold()), None)
            if found is None:
                where = "at the top" if depth == 0 else f"in \"{'/'.join(labels[:depth])}\""
                raise ScriptError(f"There is no folder \"{label}\" {where}"
                                  f"{suggest(label, [r.label or '' for r in siblings])}.", tok)
            parent = found.id
        return found

    def folder_token(self, folder) -> str:
        folders, children, _ = self._load_folders()
        if folder.xmi_identifier:
            return links.token(folder.id, folder.xmi_identifier)
        chain, node = [], folder
        while node is not None:
            chain.append(node)
            node = folders.get(node.parent_id) if node.parent_id is not None else None
        chain.reverse()
        for node in chain:
            first = next(r for r in children.get(node.parent_id, []) if r.label == node.label)
            if not node.label or first.id != node.id:
                return str(folder.id)
        return links.path_token([n.label for n in chain])

    def elements_in(self, folder) -> set[int]:
        """The elements filed in a folder or below it."""
        _, children, filed = self._load_folders()
        out: set[int] = set()
        todo = [folder.id]
        while todo:
            fid = todo.pop()
            out.update(filed.get(fid, []))
            todo.extend(r.id for r in children.get(fid, []))
        return out


# ================================================================ expanding

@dataclass
class Planned:
    key: str
    name: str
    documentation: Optional[str]
    recipe: str
    line: int
    element: Optional[El] = None

    def as_dict(self) -> dict:
        out = {"key": self.key, "name": self.name, "documentation": self.documentation, "recipe": self.recipe,
               "line": self.line}
        if self.element is not None:
            out["element"] = {"id": self.element.id, "xmiIdentifier": self.element.xmi, "type": self.element.type,
                              "name": self.element.name}
        return out


@dataclass
class Compiled:
    script: Optional[str]
    recipes: list[Planned]
    errors: list[Problem]
    warnings: list[Problem]


def _matches(cond: Optional[Cond], e: El, model: ModelData, cache: dict) -> bool:
    if cond is None:
        return True
    k = cond.kind
    if k == "and":
        return all(_matches(p, e, model, cache) for p in cond.parts)
    if k == "or":
        return any(_matches(p, e, model, cache) for p in cond.parts)
    if k == "not":
        return not _matches(cond.parts[0], e, model, cache)
    if k == "type":
        return (e.type == cond.value) == (cond.op == "eq")
    if k == "layer":
        return e.type in links.TYPES_OF_LAYER[cond.value]
    if k == "folder":
        return e.id in cache[id(cond)]
    values = [e.name] if k == "name" else model.values(cache[id(cond)]).get(e.id, [])
    want = cond.value.casefold()
    if cond.op == "has":
        return bool(values)
    if cond.op == "eq":
        return any(v.casefold() == want for v in values)
    if cond.op == "ne":
        return not any(v.casefold() == want for v in values)
    return any(want in v.casefold() for v in values)  # contains


def _prepare(cond: Optional[Cond], model: ModelData, cache: dict) -> None:
    """Resolve the property names and folders of a condition (raises for one the model lacks)."""
    if cond is None:
        return
    for p in cond.parts:
        _prepare(p, model, cache)
    if cond.kind == "prop":
        cache[id(cond)] = model.property_name(cond.token)
    elif cond.kind == "folder":
        cache[id(cond)] = model.elements_in(model.folder(cond.token))


def select(sel: Selection, model: ModelData) -> list[El]:
    cache: dict = {}
    _prepare(sel.cond, model, cache)
    types = set(sel.types) if sel.types else None
    found = [e for e in model.elements if (types is None or e.type in types) and _matches(sel.cond, e, model, cache)]
    found.sort(key=lambda e: (e.name.casefold(), e.type, e.id))
    return found


def _resolve(ref: Ref, model: ModelData, it: Optional[El]) -> list[El]:
    if ref.kind == "it":
        return [it] if it else []
    if ref.kind == "ref":
        e = model.by_token.get(ref.token.text) or model.by_xmi.get(ref.token.text) or (
            model.by_id.get(int(ref.token.text)) if ref.token.text.isdigit() else None)
        if e is None:
            raise ScriptError(f"The model has no element #{ref.token.text}.", ref.token)
        return [e]
    if ref.kind == "all":
        found = select(ref.selection, model)
        if not found:
            raise ScriptError("'all …' matches no element.", ref.token)
        return found
    found = model.named(ref.token.text, ref.type)
    what = f"{ref.type} " if ref.type else ""
    if not found:
        names = list({e.name for e in model.elements if not ref.type or e.type == ref.type})
        raise ScriptError(f"The model has no element {what}\"{ref.token.text}\"{suggest(ref.token.text, names)}.",
                          ref.token)
    if len(found) > 1:
        shown = ", ".join(e.show() for e in found[:5]) + (f" and {len(found) - 5} more" if len(found) > 5 else "")
        raise ScriptError(f"{what}\"{ref.token.text}\" matches {len(found)} elements: {shown}. Write the type before "
                          "the name (ApplicationComponent \"…\") or the identifier (#…).", ref.token)
    return found


def _resolve_all(refs: list[Ref], model: ModelData, it: Optional[El]) -> list[El]:
    out: list[El] = []
    seen: set[int] = set()
    for ref in refs:
        for e in _resolve(ref, model, it):
            if e.id not in seen:
                seen.add(e.id)
                out.append(e)
    return out


def _fixed(w: What) -> bool:
    """Whether a diagram's definition is the same for every element (it names no 'it')."""
    return not _mentions_it(w)


def _definition(w: What, model: ModelData, it: Optional[El]) -> str:
    tokens = (lambda els: [e.token for e in els])
    if w.kind == "neighbourhood":
        seeds = _resolve_all(w.subject, model, it) if w.subject else [it]
        return links.neighbourhood(tokens(seeds), 1 if w.depth is None else w.depth, w.direction, w.in_types, w.out_types)
    if w.kind in ("impact", "dependencies"):
        starts = _resolve_all(w.subject, model, it) if w.subject else [it]
        return links.impact(tokens(starts), w.kind, 5 if w.depth is None else w.depth, w.via)
    if w.kind == "elements":
        return links.elements(tokens(_resolve_all(w.subject, model, it)))
    if w.kind == "paths":
        source = _resolve(w.source, model, it)[0] if w.source else it
        target = _resolve(w.target, model, it)[0]
        if source.id == target.id:
            raise ScriptError("A path goes from one element to another; both ends are the same element here.",
                              w.target.token)
        return links.paths(source.token, target.token)
    if w.kind == "all":
        return links.element_type(w.type)
    if w.kind == "layer":
        return links.layer(w.type)
    if w.kind == "folder":
        return links.folder(model.folder_token(model.folder(w.path)))
    if w.kind == "relationships":
        return links.relationship_type(w.type)
    return links.WHOLE_MODEL


def _params(options: list[Option], model: ModelData) -> tuple[str, str, str, int]:
    """f=, p=, lo=, n= of a diagram's options (the defaults first, then its own, in order)."""
    f = links.DiagramFilter()
    p = links.PropertyOptions()
    lo = links.LayoutPrefs()
    n = 0
    for o in options:
        if o.kind == "viewpoint":
            _, els, rels = links.VIEWPOINTS[o.value]
            f.element_types, f.relationship_types = set(els), set(rels)
        elif o.kind in ("hide", "show"):
            if o.kind == "show":
                els = {v for k, v in o.value if k == "element"} | {t for k, v in o.value if k == "layer"
                                                                    for t in links.TYPES_OF_LAYER[v]}
                rels = {v for k, v in o.value if k == "relationship"}
                if els:
                    f.element_types = els
                if rels:
                    f.relationship_types = rels
                continue
            for k, v in o.value:
                if k == "element":
                    f.element_types.discard(v)
                elif k == "layer":
                    f.element_types -= set(links.TYPES_OF_LAYER[v])
                elif k == "relationship":
                    f.relationship_types.discard(v)
                elif v not in f.hidden:
                    f.hidden.append(v)
        elif o.kind == "only":
            (_, prop, op, value), *more = o.value
            p.filter_name, p.filter_op, p.filter_value = model.property_name(prop), op, value
            p.filter_more = [(join, model.property_name(q), qop, qvalue) for join, q, qop, qvalue in more]
        elif o.kind == "label":
            p.label = model.property_name(o.value)
        elif o.kind == "colour":
            p.colour = model.property_name(o.value)
        elif o.kind == "language":
            p.lang = o.value
        elif o.kind == "nesting":
            n = o.value
        elif o.kind == "layout":
            lo.spacing, lo.thoroughness = links.PRESETS[o.value]
        elif o.kind == "spacing":
            lo.spacing = o.value
        elif o.kind == "effort":
            lo.thoroughness = o.value
        elif o.kind == "lines":
            lo.routing = o.value
        elif o.kind == "bundle":
            lo.hubs = o.value
    lo = links.LayoutPrefs(lo.spacing, lo.thoroughness, lo.routing, lo.hubs)
    return f.encode(), p.encode(), lo.encode(), n


def _fill(t: Template, e: Optional[El], model: ModelData, problems: Problems, line: int) -> str:
    out = []
    for part in t.parts:
        if isinstance(part, str):
            out.append(part)
        elif part[0] == "name":
            out.append(e.name if e.name else f"({pretty_type(e.type)})")
        elif part[0] == "type":
            out.append(pretty_type(e.type))
        elif part[0] == "id":  # 3.27.0
            out.append(str(e.id))
        elif part[0] == "xmi":
            out.append(e.xmi or str(e.id))
        else:
            _, prop, default, tok = part
            name = model.property_name(Token("prop", prop, tok.line, tok.column))
            values = model.values(name).get(e.id)
            if values:
                out.append(", ".join(values))
            elif default is not None:
                out.append(default)
            else:
                problems.warn(line, f"Some elements have no {name}; that part of their name is empty "
                                    f"(write {{@{prop} or 'text'}} for a text in its place).")
    return "".join(out).strip()


def compile_script(db: Session, model_id: int, text: str, *, single: bool = False) -> Compiled:
    problems = Problems()
    script = read_script(text, problems, single=single)
    model = ModelData(db, model_id)
    planned: list[Planned] = []
    keys: dict[str, int] = {}
    try:
        defaults_params = _params(script.defaults, model)  # noqa: F841  (checks the defaults' property names once)
    except ScriptError as e:
        problems.error(e, 1)
        script.defaults = []
    for d in script.diagrams:
        try:
            params = _params(script.defaults + d.options, model)
            fixed_def = _definition(d.what, model, None) if _fixed(d.what) else None
            template_text = d.name.token.text
            if d.each is None:
                items: list[Optional[El]] = [None]
            else:
                items = select(d.each, model)
                limit = d.each.max or FOR_EACH_DEFAULT_MAX
                if len(items) > limit:
                    raise ScriptError(f"'for each' matches {len(items)} elements, more than {limit}; write "
                                      f"'max {len(items)}' at its end if that is right.", d.each.token)
                if not items:
                    problems.warn(d.each.token.line, "'for each' matches no element; it makes no diagram.")
            for e in items:
                try:
                    definition = fixed_def or _definition(d.what, model, e)
                except ScriptError as err:
                    if e is not None:
                        err.message = f"For {e.show()}: {err.message}"
                    raise
                name = _fill(d.name, e, model, problems, d.line)
                if not name:
                    raise ScriptError("The name of a diagram is empty here.", d.name.token)
                if len(name) > NAME_MAX:
                    raise ScriptError(f"The name of a diagram is at most {NAME_MAX} characters long.", d.name.token)
                doc = _fill(d.documentation, e, model, problems, d.line) if d.documentation else None
                key = template_text if e is None else f"{template_text}\x1f{e.token}"
                if key in keys:
                    raise ScriptError(f"Two diagrams are called \"{template_text}\"" + (f" for {e.show()}" if e else "")
                                      + f" (lines {keys[key]} and {d.line}); give them different names.",
                                      d.name.token)
                keys[key] = d.line
                planned.append(Planned(key, name, doc or None, links.recipe(definition, *params), d.line, e))
        except ScriptError as e:
            problems.error(e, d.line)
    if len(planned) > RECIPES_LIMIT:
        problems.errors.append(Problem(1, f"The script makes {len(planned)} recipes; at most {RECIPES_LIMIT}."))
    seen: dict[str, Planned] = {}
    for r in planned:
        if r.name in seen:
            problems.warn(r.line, f"Two recipes are called \"{r.name}\" (lines {seen[r.name].line} and {r.line}); "
                                  "consider {name} ({type}) or another property in the name.")
        seen.setdefault(r.name, r)
    problems.errors.sort(key=lambda p: (p.line, p.column or 0))
    problems.warnings.sort(key=lambda p: p.line)
    return Compiled(script.name, planned, problems.errors, problems.warnings)
