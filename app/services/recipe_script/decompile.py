"""
Recipe scripts (3.25.0): a recipe written back as script lines, to edit it in the script editor.

`decompile(db, model_id, view)` reads the recipe of a view (the Browser link parameters d=, f=, p=, lo=, n=; links.py
writes them) and writes the script of one recipe: a `diagram` block with what it shows and its options. Compiling that
script (compile_script(..., single=True)) gives the same recipe back. What a script cannot say (an explore diagram,
notes, positions moved by hand, the Layout panel's layering and placement) is listed in `gaps`; saving the script
leaves it out of the recipe.
"""

from __future__ import annotations

import re
from typing import Optional
from urllib.parse import parse_qsl, unquote

from sqlalchemy.orm import Session

from app.models.view import View
from app.services.recipe_script import links
from app.services.recipe_script.compile import JUNCTIONS, El, ModelData, Problems, compile_script, read_script

_SIMPLE_PROP = re.compile(r"^[A-Za-z0-9_.\-]+$")
_SIMPLE_WORD = re.compile(r"^[A-Za-z_][A-Za-z0-9_\-]*$")
_ESCAPED = re.compile(r"(?:\*[0-9A-Fa-f]{2})+")
_KNOWN = {"d", "f", "p", "lo", "n"}
DIRECTION_WORDS = {"in": "incoming", "out": "outgoing"}
NESTING_WORDS = {v: k for k, v in links.NESTING_MODES.items()}


def quoted(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def template(text: str) -> str:
    """A fixed text as a name or documentation template: braces doubled, on one line."""
    return quoted(" ".join(text.splitlines()).replace("{", "{{").replace("}", "}}"))


def prop(name: str) -> str:
    return "@" + (name if _SIMPLE_PROP.match(name) else quoted(name))


def unescape_ref(token: str) -> str:
    """The text of a link token (refs.js): '*' and two hex digits per byte."""
    return _ESCAPED.sub(lambda m: bytes.fromhex(m.group(0).replace("*", "")).decode("utf-8", "replace"), token)


class _Writer:
    def __init__(self, model: ModelData):
        self.model = model
        self.gaps: list[str] = []

    def gap(self, message: str) -> None:
        if message not in self.gaps:
            self.gaps.append(message)

    # -------------------------------------------------------- elements

    def element(self, tok: str) -> str:
        m = self.model
        e: Optional[El] = m.by_token.get(tok) or (m.by_id.get(int(tok)) if tok.isdigit() else None)
        if e is None:
            self.gap(f"The recipe names an element the model no longer has (#{tok}); the check reports it.")
            return "#" + tok
        if e.name:
            if m.named(e.name, None) == [e]:
                return quoted(e.name)
            if m.named(e.name, e.type) == [e]:
                return f"{e.type} {quoted(e.name)}"
        return "#" + e.token

    def elements(self, part: str) -> str:
        return ", ".join(self.element(t) for t in part.split(".") if t)

    # -------------------------------------------------------- what it shows

    def what(self, d: str) -> Optional[list[str]]:
        kind, *rest = d.split("~")
        a = rest[0] if rest else ""
        b = rest[1] if len(rest) > 1 else ""
        if kind == "el":
            if len(rest) > 1 and rest[1]:
                self.gap("The notes copied into the diagram are not part of a script; saving leaves them out.")
            return [f"elements {self.elements(a)}"] if a else None
        if kind == "nb":
            depth = max(0, min(3, int(a) if a.isdigit() else 0))
            seeds = self.elements(b)
            code = rest[2] if len(rest) > 2 else ""
            direction = {"o": "out", "i": "in"}.get(code, "both")
            known = set(links.RELATIONSHIP_TYPES)

            def types(i: int) -> Optional[list[str]]:
                found = [t for t in (rest[i] if len(rest) > i else "").split(".") if t in known]
                return found or None

            in_types = types(3) if direction != "out" else None
            out_types = types(4) if direction != "in" else None
            line = f"neighbourhood of {seeds} depth {depth}"
            if not (in_types or out_types):
                return [line + (f" {DIRECTION_WORDS[direction]}" if direction != "both" else "")]
            out = [line]
            if direction != "out":
                out.append("  incoming " + (", ".join(in_types) if in_types else "all"))
            if direction != "in":
                out.append("  outgoing " + (", ".join(out_types) if out_types else "all"))
            return out
        if kind == "im":
            starts = self.elements(a)
            if not starts:
                return None
            word = "dependencies" if b == "d" else "impact"
            depth_text = rest[2] if len(rest) > 2 else ""
            depth = max(1, min(10, int(depth_text) if depth_text.isdigit() else 5))
            line = f"{word} of {starts} depth {depth}"
            if len(rest) > 3 and rest[3]:
                via = [t for t in rest[3].split(".") if t in links.RELATIONSHIP_TYPES]
                if via:
                    line += " via " + ", ".join(via)
            return [line]
        if kind == "pa":
            return [f"paths from {self.element(a)} to {self.element(b)}"] if a and b else None
        if kind == "ty":
            return [f"all {a}"] if a in links.ELEMENT_TYPES else None
        if kind == "la":
            return [f"layer {a}"] if a in links.LAYER_KEYS else None
        if kind == "wm":
            return ["whole model"]
        if kind == "rt":
            if a in links.RELATIONSHIP_TYPES:
                return [f"relationships {a}"]
            if a == "@rel":
                self.gap("A diagram of the relationships on relationships has no script line.")
            return None
        if kind == "fo":
            return [f"folder {self.folder(a)}"] if a else None
        if kind == "ex":
            self.gap("An explore diagram (elements added by hand, relationships hidden one by one) has no script line; "
                     "save it from the Browser instead.")
            return None
        return None

    def folder(self, tok: str) -> str:
        if tok.startswith("@"):
            labels = [unescape_ref(x) for x in tok[1:].split(":")]
            if labels and all(labels) and not any("/" in x for x in labels):
                return quoted("/".join(labels))
            try:  # a label with '/': by its id
                from app.services.recipe_script.syntax import Token
                return "#" + str(self.model.folder(Token("string", "/".join(labels), 0, 0)).id)
            except Exception:
                self.gap("The recipe names a folder the script cannot name; the check reports it.")
                return quoted("/".join(labels))
        return "#" + tok

    # -------------------------------------------------------- options

    def filter(self, f: str) -> list[str]:
        if not f:
            return []
        if f.startswith("vp:"):
            key = f[3:]
            return [f"viewpoint {quoted(links.VIEWPOINTS[key][0])}"] if key in links.VIEWPOINTS else []
        show: list[str] = []
        hide: list[str] = []
        for part in f.split("~"):
            kind, _, values = part.partition(":")
            items = [t for t in values.split(".") if t]
            if kind == "ie":
                types = [t for t in links.ELEMENT_TYPES if t in items]
                if not types:
                    self.gap("The diagram filter shows no element type at all; a script cannot say that.")
                show += self._compact(types)
            elif kind == "xe":
                hide += self._compact([t for t in links.ELEMENT_TYPES if t in items])
            elif kind == "ir":
                types = [t for t in links.RELATIONSHIP_TYPES if t in items]
                if not types:
                    self.gap("The diagram filter shows no relationship type at all; a script cannot say that.")
                show += types
            elif kind == "xr":
                hide += [t for t in links.RELATIONSHIP_TYPES if t in items]
            elif kind == "hr":
                for code in items:
                    rule = self._rule(code)
                    if rule:
                        hide.append(rule)
        out = []
        if show:
            out.append("show only " + ", ".join(show))
        if hide:
            out.append("hide " + ", ".join(hide))
        return out

    @staticmethod
    def _compact(types: list[str]) -> list[str]:
        """Element types, with whole layers as 'layer x' and both junctions as 'Junction'."""
        left = list(types)
        out = []
        for key, members in links.TYPES_OF_LAYER.items():
            if members and all(t in left for t in members):
                out.append(f"layer {key}")
                left = [t for t in left if t not in members]
        if all(j in left for j in JUNCTIONS):
            left = [t for t in left if t not in JUNCTIONS]
            left.append("Junction")
        return out + left

    @staticmethod
    def _rule(code: str) -> Optional[str]:
        parts = code.split("-")
        if len(parts) != 3:
            return None
        rel, source, target = (None if x == "*" else x for x in parts)
        rel = rel if rel in links.RELATIONSHIP_TYPES else None

        def end(x: Optional[str]) -> Optional[str]:
            return x if x == links.REL_END or x in links.ELEMENT_TYPES else None

        source, target = end(source), end(target)
        if not (rel or source or target):
            return None
        word = (lambda x: "any" if x is None else ("relationship" if x == links.REL_END else x))
        return f"{rel or 'any'} from {word(source)} to {word(target)}"

    def properties(self, p: str) -> list[str]:
        out = []
        where: list[str] = []
        for part in p.split("~"):
            key, sep, value = part.partition(":")
            if not sep:
                continue
            if key == "l" and value:
                out.append(f"label {prop(unquote(value))}")
            elif key == "c" and value:
                out.append(f"colour by {prop(unquote(value))}")
            elif key == "g" and value:
                lang = unquote(value)
                out.append(f"language {lang if _SIMPLE_WORD.match(lang) else quoted(lang)}")
            elif key in ("f", "fa", "fo") and value:
                name, _, rest = value.partition(".")
                op, _, val = rest.partition(".")
                name, val = unquote(name), unquote(val)
                if not name:
                    continue
                if op == "missing":
                    cond = f"not {prop(name)}"
                elif op == "eq":
                    cond = f"{prop(name)} = {quoted(val)}"
                elif op == "ne":
                    cond = f"{prop(name)} != {quoted(val)}"
                elif op == "contains":
                    cond = f"{prop(name)} contains {quoted(val)}"
                else:
                    cond = prop(name)
                if key == "f":
                    where = [cond]
                elif where:  # 3.29.0: more conditions of the filter, joined by and / or
                    where.append(("and " if key == "fa" else "or ") + cond)
        if where:
            out.append("only where " + " ".join(where))
        return out

    def layout(self, lo: str) -> list[str]:
        if not lo:
            return []
        o: dict[str, str] = {}
        for part in lo.split("_"):
            if part:
                o[part[0]] = part[1:]
        if o.get("l", "a") != "a" or o.get("p", "a") != "a":
            self.gap("The layering and placement chosen in the Layout panel are not part of a script; saving sets them "
                     "back to automatic.")
        try:
            spacing = float(o.get("s", "1"))
        except ValueError:
            spacing = 1.0
        try:
            effort = int(float(o.get("t", "7")))
        except ValueError:
            effort = 7
        routing = {v: k for k, v in links.ROUTING.items()}.get(o.get("r", "o"), "orthogonal")
        prefs = links.LayoutPrefs(spacing, effort, routing, o.get("h", "1") != "0")
        out = []
        preset = next((k for k, (s, t) in links.PRESETS.items() if (s, t) == (prefs.spacing, prefs.thoroughness)), None)
        if preset and preset != "balanced":
            out.append(f"layout {preset}")
        elif not preset:
            out.append(f"spacing {links._js_number(prefs.spacing)}")
            out.append(f"effort {prefs.thoroughness}")
        if prefs.routing != "orthogonal":
            out.append(f"lines {prefs.routing}")
        if not prefs.hubs:
            out.append("bundle off")
        return out


def _params(recipe: str) -> dict[str, str]:
    return {k: v for k, v in parse_qsl(recipe or "", keep_blank_values=True)}


# The parts of d= that list elements, per kind: el~<ids>, nb~<depth>~<ids>, im~<ids>, pa~<id>~<id>, ex~<ids>~<ids>
_ELEMENT_PARTS = {"el": (1,), "nb": (2,), "im": (1,), "pa": (1, 2), "ex": (1, 2)}


def _canonical_d(d: str, model: Optional[ModelData]) -> str:
    """d= with every element named by its token (an id and an XMI identifier name the same element)."""
    if model is None:
        return d
    parts = d.split("~")
    for i in _ELEMENT_PARTS.get(parts[0], ()):
        if i < len(parts):
            names = []
            for tok in parts[i].split("."):
                e = model.by_token.get(tok) or (model.by_id.get(int(tok)) if tok.isdigit() else None)
                names.append(e.token if e else tok)
            parts[i] = ".".join(names)
    return "~".join(parts)


def same_recipe(a: Optional[str], b: Optional[str], model: Optional[ModelData] = None) -> bool:
    """Whether two recipes say the same, however their parameters are encoded and ordered (and, with the model,
    whether their elements are named by id or by identifier)."""
    pa, pb = _params(a or ""), _params(b or "")
    for p in (pa, pb):
        p.setdefault("n", "0")
        if "d" in p:
            p["d"] = _canonical_d(p["d"], model)
    return {k: v for k, v in pa.items() if v} == {k: v for k, v in pb.items() if v}


def decompile_recipe(model: ModelData, name: str, documentation: Optional[str], recipe: str) -> dict:
    w = _Writer(model)
    params = _params(recipe)
    for key in params:
        if key == "m":
            w.gap("Positions moved by hand are not part of a script; saving lays the diagram out afresh.")
        elif key not in _KNOWN:
            w.gap(f"The recipe's parameter {key}= is not part of a script; saving leaves it out.")
    what = w.what(params.get("d", ""))
    if what is None:
        if not w.gaps:
            w.gap("This recipe draws a diagram that a script cannot describe.")
        return {"script": None, "gaps": w.gaps, "documentationInScript": False}
    lines = [f"diagram {template(name or 'Diagram')}"]
    lines += ["  " + x for x in what]
    lines += ["  " + x for x in w.filter(params.get("f", ""))]
    lines += ["  " + x for x in w.properties(params.get("p", ""))]
    n = params.get("n", "0")
    if n.isdigit() and int(n) in NESTING_WORDS and int(n) != 0:
        lines.append(f"  nesting {NESTING_WORDS[int(n)]}")
    lines += ["  " + x for x in w.layout(params.get("lo", ""))]
    doc_in_script = False
    if documentation:
        if "\n" in documentation.strip() or "\r" in documentation.strip():
            w.gap("The documentation has several lines; a script line holds one, so it is left out of the script "
                  "and kept as it is.")
        else:
            lines.append(f"  documentation {template(documentation.strip())}")
            doc_in_script = True
    return {"script": "\n".join(lines) + "\n", "gaps": w.gaps, "documentationInScript": doc_in_script}


def made_by(db: Session, model_id: int, view: View) -> Optional[dict]:
    """For a recipe made by a recipe script: the script, whether its text is stored, and the line of the diagram."""
    if not view.script:
        return None
    from app.models.recipe_script import RecipeScript

    stored = db.query(RecipeScript).filter(RecipeScript.model_id == model_id, RecipeScript.name == view.script).first()
    template_text = (view.script_key or "").split("\x1f", 1)[0]
    line = None
    if stored is not None:
        script = read_script(stored.text, Problems())
        line = next((d.line for d in script.diagrams if d.name.token.text == template_text), None)
    element = (view.script_key or "").split("\x1f", 1)[1] if "\x1f" in (view.script_key or "") else None
    return {"script": view.script, "scriptKey": view.script_key, "storedScriptId": stored.id if stored else None,
            "line": line, "forEach": element is not None}


def decompile(db: Session, model_id: int, view: View) -> dict:
    model = ModelData(db, model_id)
    out = decompile_recipe(model, view.name, view.documentation, view.recipe or "")
    out["viewId"] = view.id
    out["madeBy"] = made_by(db, model_id, view)
    if out["script"] is not None:
        compiled = compile_script(db, model_id, out["script"], single=True)
        out["sameRecipe"] = not compiled.errors and len(compiled.recipes) == 1 \
            and same_recipe(compiled.recipes[0].recipe, view.recipe, model)
    else:
        out["sameRecipe"] = False
    return out
