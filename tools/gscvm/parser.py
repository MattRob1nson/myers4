"""Lexer and recursive-descent parser for the IW3 (CoD4) GSC dialect.

Identifiers and script paths are case-insensitive and are lower-cased here.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field, fields
from pathlib import Path


class GscSyntaxError(Exception):
    def __init__(self, message: str, file: str, line: int, col: int) -> None:
        super().__init__(f"{file}:{line}:{col}: {message}")
        self.message, self.file, self.line, self.col = message, file, line, col


@dataclass(frozen=True)
class Token:
    kind: str  # name, int, float, str, istr, op, eof
    text: str
    line: int
    col: int
    start: int
    end: int


_TOKEN = re.compile(
    r"""
    (?P<ws>\s+)
  | (?P<comment>//[^\n]*|/\*.*?\*/|/\#.*?\#/)
  | (?P<float>\d+\.\d*(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?|\d+[eE][+-]?\d+)
  | (?P<int>0[xX][0-9a-fA-F]+|\d+)
  | (?P<istr>&"(?:\\.|[^"\\\n])*")
  | (?P<str>"(?:\\.|[^"\\\n])*")
  | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<op><<=|>>=|::|\+\+|--|&&|\|\||==|!=|<=|>=|<<|>>|\+=|-=|\*=|/=|%=|&=|\|=|\^=
        |[-+*/%<>=!~&|^?:;,.()\[\]{}\\\#])
    """,
    re.VERBOSE | re.DOTALL,
)
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r"}


def _unquote(text: str) -> str:
    return re.sub(r"\\(.)", lambda m: _ESCAPES.get(m[1], m[1]), text[1:-1])


_DIRECTIVE = re.compile(r"\s*#\s*(if\s+defined\s*\(\s*(\w+)\s*\)|else\b|endif\b)")


def preprocess(source: str, defines: frozenset[str]) -> str:
    """Blank out `#if defined(X)` branches that are off, keeping line numbers.

    This is a build-time step of some projects, not part of the game's compiler, so it only runs
    when the caller asks for it.
    """
    out: list[str] = []
    active: list[bool] = []
    for line in source.split("\n"):
        match = _DIRECTIVE.match(line)
        if match is None:
            out.append(line if all(active) else "")
            continue
        if match[2]:
            active.append(match[2] in defines)
        elif active and match[1] == "else":
            active[-1] = not active[-1]
        elif active:
            active.pop()
        out.append("")
    return "\n".join(out)


def tokenize(source: str, file: str) -> list[Token]:
    tokens: list[Token] = []
    pos, line, line_start = 0, 1, 0
    while pos < len(source):
        match = _TOKEN.match(source, pos)
        col = pos - line_start + 1
        if match is None:
            raise GscSyntaxError(f"unexpected character {source[pos]!r}", file, line, col)
        kind, text = str(match.lastgroup), match[0]
        if kind == "op" and source.startswith(("/*", "/#"), pos):
            raise GscSyntaxError("unterminated comment or dev block", file, line, col)
        if kind not in ("ws", "comment"):
            tokens.append(Token(kind, text, line, col, pos, match.end()))
        if "\n" in text:
            line += text.count("\n")
            line_start = pos + text.rindex("\n") + 1
        pos = match.end()
    tokens.append(Token("eof", "", line, pos - line_start + 1, pos, pos))
    return tokens


# --- AST ---------------------------------------------------------------------


@dataclass
class Node:
    line: int
    col: int


@dataclass
class Expr(Node):
    pass


@dataclass
class Literal(Expr):
    value: int | float | str | None


@dataclass
class LocString(Expr):
    value: str


@dataclass
class VectorExpr(Expr):
    items: list[Expr]


@dataclass
class EmptyArray(Expr):
    pass


@dataclass
class Var(Expr):
    name: str


@dataclass
class FieldAccess(Expr):
    obj: Expr
    name: str


@dataclass
class Index(Expr):
    obj: Expr
    index: Expr


@dataclass
class FuncRefExpr(Expr):
    path: str | None
    name: str


@dataclass
class Call(Expr):
    """`obj thread path::name(args)`; `target` replaces path/name for `[[target]](args)`."""

    obj: Expr | None
    path: str | None
    name: str | None
    target: Expr | None
    args: list[Expr]
    threaded: bool


@dataclass
class Unary(Expr):
    op: str
    operand: Expr


@dataclass
class Binary(Expr):
    op: str
    left: Expr
    right: Expr


@dataclass
class Stmt(Node):
    pass


@dataclass
class Block(Stmt):
    body: list[Stmt]


@dataclass
class ExprStmt(Stmt):
    expr: Call


@dataclass
class Assign(Stmt):
    target: Expr
    op: str  # "=", "+=", ..., "++", "--"
    value: Expr | None


@dataclass
class If(Stmt):
    cond: Expr
    then: Stmt
    other: Stmt | None


@dataclass
class While(Stmt):
    cond: Expr
    body: Stmt


@dataclass
class For(Stmt):
    init: Stmt | None
    cond: Expr | None
    step: Stmt | None
    body: Stmt


@dataclass
class Case(Node):
    value: Expr | None  # None is `default`
    body: list[Stmt]


@dataclass
class Switch(Stmt):
    subject: Expr
    cases: list[Case]


@dataclass
class Break(Stmt):
    pass


@dataclass
class Continue(Stmt):
    pass


@dataclass
class Return(Stmt):
    value: Expr | None


@dataclass
class Wait(Stmt):
    duration: Expr


@dataclass
class WaitFrameEnd(Stmt):
    pass


@dataclass
class Function(Node):
    name: str
    params: list[str]
    body: Block


@dataclass
class Script:
    file: str
    includes: list[str] = field(default_factory=list)
    functions: dict[str, Function] = field(default_factory=dict)
    duplicates: list[Function] = field(default_factory=list)


def children(node: Node) -> Iterator[Node]:
    for item in fields(node):
        value = getattr(node, item.name)
        for child in value if isinstance(value, list) else [value]:
            if isinstance(child, Node):
                yield child


def walk(node: Node) -> Iterator[Node]:
    yield node
    for child in children(node):
        yield from walk(child)


# --- Parser ------------------------------------------------------------------

_BINARY = [
    ["||"],
    ["&&"],
    ["|"],
    ["^"],
    ["&"],
    ["==", "!="],
    ["<", ">", "<=", ">="],
    ["<<", ">>"],
    ["+", "-"],
    ["*", "/", "%"],
]
_ASSIGN = ["=", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<=", ">>="]
_STATEMENT_WORDS = {
    "if",
    "else",
    "while",
    "for",
    "switch",
    "case",
    "default",
    "break",
    "continue",
    "return",
    "wait",
    "waittillframeend",
}


class _Parser:
    def __init__(self, source: str, file: str) -> None:
        self.file = file
        self.tokens = tokenize(source, file)
        self.pos = 0

    @property
    def tok(self) -> Token:
        return self.tokens[self.pos]

    def peek(self, ahead: int = 1) -> Token:
        return self.tokens[min(self.pos + ahead, len(self.tokens) - 1)]

    def error(self, message: str, tok: Token | None = None) -> GscSyntaxError:
        tok = tok or self.tok
        return GscSyntaxError(message, self.file, tok.line, tok.col)

    def take(self) -> Token:
        tok = self.tok
        if tok.kind != "eof":
            self.pos += 1
        return tok

    def is_op(self, text: str, ahead: int = 0) -> bool:
        tok = self.peek(ahead)
        return tok.kind == "op" and tok.text == text

    def is_word(self, word: str) -> bool:
        return self.tok.kind == "name" and self.tok.text.lower() == word

    def accept(self, text: str) -> bool:
        if self.is_op(text):
            self.pos += 1
            return True
        return False

    def expect(self, text: str) -> Token:
        if not self.is_op(text):
            raise self.error(f"expected {text!r}, found {self.tok.text or 'end of file'!r}")
        return self.take()

    def name(self) -> str:
        if self.tok.kind != "name":
            raise self.error(f"expected a name, found {self.tok.text or 'end of file'!r}")
        return self.take().text.lower()

    def path(self) -> str:
        parts = [self.name()]
        while self.accept("\\"):
            parts.append(self.name())
        return "\\".join(parts)

    def script(self) -> Script:
        out = Script(self.file)
        while self.tok.kind != "eof":
            if self.accept("#"):
                directive = self.name()
                if directive == "include":
                    out.includes.append(self.path())
                elif directive == "using_animtree":
                    self.expect("(")
                    if self.take().kind != "str":
                        raise self.error("expected a string")
                    self.expect(")")
                else:
                    raise self.error(f"unknown directive #{directive}")
                self.expect(";")
                continue
            start = self.tok
            name = self.name()
            self.expect("(")
            params: list[str] = []
            while not self.accept(")"):
                params.append(self.name())
                if not self.is_op(")"):
                    self.expect(",")
            func = Function(start.line, start.col, name, params, self.block())
            if name in out.functions:
                out.duplicates.append(func)
            else:
                out.functions[name] = func
        return out

    def block(self) -> Block:
        start = self.expect("{")
        body: list[Stmt] = []
        while not self.accept("}"):
            body.append(self.statement())
        return Block(start.line, start.col, body)

    def statement(self) -> Stmt:
        tok = self.tok
        at = (tok.line, tok.col)
        if self.is_op("{"):
            return self.block()
        if self.accept(";"):
            return Block(*at, [])
        word = tok.text.lower() if tok.kind == "name" else ""
        if word in ("foreach", "do") and (self.is_op("(", 1) or self.is_op("{", 1)):
            raise self.error(f"'{word}' does not exist in IW3 GSC")
        if word not in _STATEMENT_WORDS:
            stmt = self.simple()
            self.expect(";")
            return stmt
        self.take()
        if word == "if":
            cond = self.condition()
            then = self.statement()
            other = None
            if self.is_word("else"):
                self.take()
                other = self.statement()
            return If(*at, cond, then, other)
        if word == "while":
            return While(*at, self.condition(), self.statement())
        if word == "for":
            self.expect("(")
            init = None if self.is_op(";") else self.simple()
            self.expect(";")
            test = None if self.is_op(";") else self.expression()
            self.expect(";")
            step = None if self.is_op(")") else self.simple()
            self.expect(")")
            return For(*at, init, test, step, self.statement())
        if word == "switch":
            return self.switch(at)
        if word == "return":
            value = None if self.is_op(";") else self.expression()
            self.expect(";")
            return Return(*at, value)
        if word == "wait":
            duration = self.expression()
            self.expect(";")
            return Wait(*at, duration)
        simple = {"break": Break, "continue": Continue, "waittillframeend": WaitFrameEnd}
        if word in simple:
            self.expect(";")
            return simple[word](*at)
        raise self.error(f"unexpected '{word}'", tok)

    def switch(self, at: tuple[int, int]) -> Switch:
        subject = self.condition()
        self.expect("{")
        cases: list[Case] = []
        while not self.accept("}"):
            tok = self.tok
            if self.is_word("case"):
                self.take()
                value: Expr | None = self.expression()
            elif self.is_word("default"):
                self.take()
                value = None
            elif cases:
                cases[-1].body.append(self.statement())
                continue
            else:
                raise self.error("expected 'case' or 'default'")
            self.expect(":")
            cases.append(Case(tok.line, tok.col, value, []))
        return Switch(*at, subject, cases)

    def condition(self) -> Expr:
        self.expect("(")
        expr = self.expression()
        self.expect(")")
        return expr

    def simple(self) -> Stmt:
        """Assignment, increment or call (the forms allowed in `for` headers)."""
        tok = self.tok
        expr = self.postfix()
        if self.tok.kind == "op" and self.tok.text in (*_ASSIGN, "++", "--"):
            if not isinstance(expr, Var | FieldAccess | Index):
                raise self.error("cannot assign to this expression", tok)
            op = self.take().text
            value = None if op in ("++", "--") else self.expression()
            return Assign(tok.line, tok.col, expr, op, value)
        if not isinstance(expr, Call):
            if self.is_op("?"):
                raise self.error("'?:' does not exist in IW3 GSC")
            raise self.error("expected an assignment or a call", tok)
        return ExprStmt(tok.line, tok.col, expr)

    def expression(self, level: int = 0) -> Expr:
        if level == len(_BINARY):
            return self.unary()
        left = self.expression(level + 1)
        while self.tok.kind == "op" and self.tok.text in _BINARY[level]:
            op = self.take()
            left = Binary(op.line, op.col, op.text, left, self.expression(level + 1))
        if level == 0 and self.is_op("?"):
            raise self.error("'?:' does not exist in IW3 GSC")
        return left

    def unary(self) -> Expr:
        if self.tok.kind == "op" and self.tok.text in ("!", "-", "~"):
            op = self.take()
            return Unary(op.line, op.col, op.text, self.unary())
        return self.postfix()

    def primary(self) -> Expr:
        tok = self.tok
        at = (tok.line, tok.col)
        if tok.kind == "int":
            self.take()
            return Literal(*at, int(tok.text, 0 if tok.text[:2].lower() == "0x" else 10))
        if tok.kind == "float":
            self.take()
            return Literal(*at, float(tok.text))
        if tok.kind == "str":
            self.take()
            return Literal(*at, _unquote(tok.text))
        if tok.kind == "istr":
            self.take()
            return LocString(*at, _unquote(tok.text[1:]))
        if self.accept("::"):
            return FuncRefExpr(*at, None, self.name())
        if self.accept("("):
            items = [self.expression()]
            while self.accept(","):
                items.append(self.expression())
            self.expect(")")
            if len(items) == 1:
                return items[0]
            if len(items) != 3:
                raise self.error("a vector needs three components", tok)
            return VectorExpr(*at, items)
        if self.is_indirect():
            return self.call(None, False)
        if self.accept("["):
            self.expect("]")
            return EmptyArray(*at)
        if self.accept("%") or self.accept("#"):  # animation / #animtree literal
            return Literal(*at, "%" + self.name())
        if tok.kind == "name":
            word = tok.text.lower()
            if word == "thread":
                self.take()
                return self.call(None, True)
            if word in _STATEMENT_WORDS:
                raise self.error(f"unexpected '{word}'")
            if word in ("true", "false", "undefined"):
                self.take()
                return Literal(*at, {"true": 1, "false": 0, "undefined": None}[word])
            if self.is_op("\\", 1):
                path = self.path()
                self.expect("::")
                name = self.name()
                if self.is_op("("):
                    return Call(*at, None, path, name, None, self.arguments(), False)
                return FuncRefExpr(*at, path, name)
            if self.is_op("(", 1) or self.is_op("::", 1):
                return self.call(None, False)
            self.take()
            return Var(*at, word)
        raise self.error(f"unexpected {tok.text or 'end of file'!r}")

    def is_indirect(self) -> bool:
        return self.is_op("[") and self.is_op("[", 1) and self.tok.end == self.peek().start

    def call(self, obj: Expr | None, threaded: bool) -> Call:
        """A call starting at the function name (or `[[`), after any object and `thread`."""
        start = obj or self.tok
        if self.is_indirect():
            self.pos += 2
            target = self.expression()
            self.expect("]")
            self.expect("]")
            return Call(start.line, start.col, obj, None, None, target, self.arguments(), threaded)
        path: str | None = None
        if self.accept("::"):
            name = self.name()
        else:
            name = self.path()
            if self.accept("::"):
                path, name = name, self.name()
            elif "\\" in name:
                raise self.error("expected '::' after a script path")
        return Call(start.line, start.col, obj, path, name, None, self.arguments(), threaded)

    def arguments(self) -> list[Expr]:
        self.expect("(")
        args: list[Expr] = []
        while not self.accept(")"):
            args.append(self.expression())
            if not self.is_op(")"):
                self.expect(",")
        return args

    def postfix(self) -> Expr:
        expr = self.primary()
        while True:
            tok = self.tok
            if self.accept("."):
                expr = FieldAccess(tok.line, tok.col, expr, self.name())
            elif self.is_indirect():
                expr = self.call(expr, False)
            elif self.accept("["):
                index = self.expression()
                self.expect("]")
                expr = Index(tok.line, tok.col, expr, index)
            elif tok.kind == "name" and tok.text.lower() not in _STATEMENT_WORDS:
                threaded = tok.text.lower() == "thread"
                if threaded:
                    self.take()
                expr = self.call(expr, threaded)
            else:
                return expr


def parse(source: str, file: str = "<string>", defines: frozenset[str] | None = None) -> Script:
    if defines is not None:
        source = preprocess(source, defines)
    return _Parser(source, file).script()


def parse_file(
    path: Path, name: str | None = None, defines: frozenset[str] | None = None
) -> Script:
    source = path.read_text(encoding="latin-1")
    return parse(source, name or str(path), defines)
