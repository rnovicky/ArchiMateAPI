"""
Recipe scripts (3.24.0): reading the text. Lines and their indentation become a tree of statements, each a list of
tokens; the meaning of the statements is compile.py's. Every problem is collected with its line and column, so that
one check reports them all.

    script "Service reviews"          # a comment
    defaults
      layout readable
    for each BusinessService where @Status = "XY"
      diagram "Service: {name}"
        neighbourhood depth 1
          incoming all
          outgoing Serving, Realization
"""

from __future__ import annotations

import difflib
from dataclasses import dataclass, field
from typing import Optional

MAX_SCRIPT = 100_000  # characters
TAB = 4


@dataclass
class Problem:
    line: int
    message: str
    column: Optional[int] = None

    def as_dict(self) -> dict:
        out = {"line": self.line, "message": self.message}
        if self.column is not None:
            out["column"] = self.column
        return out


class ScriptError(Exception):
    """One problem; the statement that has it is skipped, the rest of the script is still read."""

    def __init__(self, message: str, token: Optional["Token"] = None, line: Optional[int] = None):
        super().__init__(message)
        self.message = message
        self.line = token.line if token else line
        self.column = token.column if token else None


@dataclass
class Token:
    kind: str  # word, string, number, prop, ref, punct
    text: str  # the word, the string's content, the property's name, the reference without '#'
    line: int
    column: int  # 1-based

    def is_word(self, *words: str) -> bool:
        return self.kind == "word" and self.text.lower() in words

    def show(self) -> str:
        return {"string": f'"{self.text}"', "prop": f"@{self.text}", "ref": f"#{self.text}"}.get(self.kind, self.text)


@dataclass
class Statement:
    tokens: list[Token]
    line: int
    children: list["Statement"] = field(default_factory=list)

    @property
    def keyword(self) -> str:
        first = self.tokens[0]
        return first.text.lower() if first.kind == "word" else ""


_WORD_START = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_")
_WORD = _WORD_START | set("0123456789-")
_QUOTES = {'"': '"', "'": "'", "“": "”", "„": "“", "‘": "’"}


def _read_string(text: str, i: int, line: int) -> tuple[str, int]:
    """The string starting at text[i] (its quote), and the index after it."""
    close = _QUOTES[text[i]]
    out, j = [], i + 1
    while j < len(text):
        ch = text[j]
        if ch == "\\" and j + 1 < len(text):
            out.append(text[j + 1])
            j += 2
            continue
        if ch == close or (close in "”“" and ch in "”“\""):
            return "".join(out), j + 1
        out.append(ch)
        j += 1
    raise ScriptError("A text in quotes is not closed on this line.", line=line, token=Token("string", "", line, i + 1))


def tokenize(text: str, line: int) -> list[Token]:
    """The tokens of one line, without its comment ('#' followed by a space, or a whole line starting with '#')."""
    tokens: list[Token] = []
    i = 0
    while i < len(text):
        ch = text[i]
        col = i + 1
        if ch in " \t":
            i += 1
        elif ch == "#" and (i + 1 == len(text) or text[i + 1] in " \t#"):
            break  # a comment
        elif ch in _QUOTES:
            s, i = _read_string(text, i, line)
            tokens.append(Token("string", s, line, col))
        elif ch == "#":
            j = i + 1
            while j < len(text) and text[j] not in " \t,()":
                j += 1
            tokens.append(Token("ref", text[i + 1:j], line, col))
            i = j
        elif ch == "@":
            if i + 1 < len(text) and text[i + 1] in _QUOTES:
                s, i = _read_string(text, i + 1, line)
            else:
                j = i + 1
                while j < len(text) and (text[j] in _WORD or text[j] == "."):
                    j += 1
                s, i = text[i + 1:j], j
            if not s:
                raise ScriptError('A property is written @Name or @"Name with spaces".', Token("prop", "", line, col))
            tokens.append(Token("prop", s, line, col))
        elif ch.isdigit():
            j = i
            while j < len(text) and (text[j].isdigit() or text[j] == "."):
                j += 1
            tokens.append(Token("number", text[i:j], line, col))
            i = j
        elif ch in _WORD_START or ch.isalpha():
            j = i
            while j < len(text) and (text[j] in _WORD or text[j].isalpha()):
                j += 1
            tokens.append(Token("word", text[i:j], line, col))
            i = j
        elif text.startswith("!=", i):
            tokens.append(Token("punct", "!=", line, col))
            i += 2
        elif ch in ",()=":
            tokens.append(Token("punct", ch, line, col))
            i += 1
        else:
            raise ScriptError(f"Unexpected character '{ch}'.", Token("punct", ch, line, col))
    return tokens


def parse(source: str) -> tuple[list[Statement], list[Problem]]:
    """The statements at the top of the script, each with the ones indented under it, and the problems found."""
    problems: list[Problem] = []
    if len(source) > MAX_SCRIPT:
        return [], [Problem(1, f"A script is at most {MAX_SCRIPT} characters long.")]
    root = Statement([], 0)
    stack: list[tuple[int, Statement]] = [(-1, root)]
    for number, raw in enumerate(source.splitlines(), start=1):
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue  # a whole line starting with '#' is a comment (no statement starts with a reference)
        indent = len(raw.expandtabs(TAB)) - len(raw.expandtabs(TAB).lstrip())
        try:
            tokens = tokenize(raw, number)
        except ScriptError as e:
            problems.append(Problem(e.line or number, e.message, e.column))
            tokens = []
        if not tokens:
            continue
        while stack[-1][0] >= indent:
            stack.pop()
        parent_indent, parent = stack[-1]
        if parent is not root and parent.children and indent != _indent_of(parent.children[0]):
            problems.append(Problem(number, "This line is indented differently from the lines above it at its level.", 1))
        stmt = Statement(tokens, number)
        stmt._indent = indent  # type: ignore[attr-defined]
        if parent is root and indent > 0 and not root.children:
            problems.append(Problem(number, "The first statement is not indented.", 1))
        parent.children.append(stmt)
        stack.append((indent, stmt))
    return root.children, problems


def _indent_of(stmt: Statement) -> int:
    return getattr(stmt, "_indent", 0)


def suggest(word: str, choices, n: int = 1) -> str:
    """' (did you mean X?)' or ''."""
    lowered = {c.lower(): c for c in choices}
    found = difflib.get_close_matches(word.lower(), list(lowered), n=n, cutoff=0.6)
    if not found:
        return ""
    return " (did you mean " + " or ".join(lowered[f] for f in found) + "?)"


class Cursor:
    """Reads the tokens of one statement from left to right."""

    def __init__(self, stmt: Statement, start: int = 0):
        self.stmt = stmt
        self.tokens = stmt.tokens
        self.i = start

    def peek(self, ahead: int = 0) -> Optional[Token]:
        j = self.i + ahead
        return self.tokens[j] if j < len(self.tokens) else None

    def done(self) -> bool:
        return self.i >= len(self.tokens)

    def next(self, what: str) -> Token:
        tok = self.peek()
        if tok is None:
            last = self.tokens[-1] if self.tokens else None
            where = Token("word", "", self.stmt.line, (last.column + len(last.show())) if last else 1)
            raise ScriptError(f"{what} is missing at the end of the line.", where)
        self.i += 1
        return tok

    def accept(self, *words: str) -> Optional[Token]:
        tok = self.peek()
        if tok is not None and tok.is_word(*words):
            self.i += 1
            return tok
        return None

    def accept_punct(self, p: str) -> Optional[Token]:
        tok = self.peek()
        if tok is not None and tok.kind == "punct" and tok.text == p:
            self.i += 1
            return tok
        return None

    def expect(self, *words: str) -> Token:
        tok = self.next(f"'{words[0]}'")
        if not tok.is_word(*words):
            raise ScriptError(f"Expected '{words[0]}', found {tok.show()}.", tok)
        return tok

    def string(self, what: str) -> Token:
        tok = self.next(what)
        if tok.kind != "string":
            raise ScriptError(f"{what} is written in quotes, e.g. \"…\"; found {tok.show()}.", tok)
        return tok

    def number(self, what: str, low: float, high: float, integer: bool = True) -> tuple[float, Token]:
        tok = self.next(what)
        try:
            value = int(tok.text) if integer else float(tok.text)
        except ValueError:
            raise ScriptError(f"{what} is a{'' if not integer else 'n whole'} number, found {tok.show()}.", tok) from None
        if tok.kind != "number" or not low <= value <= high:
            raise ScriptError(f"{what} is {_range(low, high)}, not {tok.text}.", tok)
        return value, tok

    def end(self) -> None:
        tok = self.peek()
        if tok is not None:
            raise ScriptError(f"Unexpected {tok.show()} here.", tok)


def _range(low: float, high: float) -> str:
    fmt = (lambda v: str(int(v)) if float(v).is_integer() else str(v))
    return f"from {fmt(low)} to {fmt(high)}"
