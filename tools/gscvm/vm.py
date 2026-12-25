"""GSC interpreter: values, cooperative threads and the notify/wait scheduler.

Threads are Python generators. They yield only at `wait`, `waittill` and `waittillframeend`.
Like the rest of this package it models the engine from public evidence and is not proof of
behaviour on a console.
"""

from __future__ import annotations

import heapq
import math
import sys
from collections.abc import Callable, Generator
from dataclasses import dataclass, field
from itertools import count
from typing import Any, ClassVar

from gscvm import parser as ast

FRAME_MS = 50
MAX_STEPS = 200_000

# A GSC value. `None` is undefined.
Value = Any


class GscError(Exception):
    """A script runtime error, with the GSC call stack (innermost first)."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message
        self.stack: list[tuple[str, str, int]] = []

    def __str__(self) -> str:
        where = [f"  at {func} ({file}:{line})" for func, file, line in self.stack]
        head = f"{self.stack[0][1]}:{self.stack[0][2]}: " if self.stack else ""
        return "\n".join([head + self.message, *where])


class GArray(dict[Any, Any]):
    """A script array. Assigning or passing one copies it."""

    def copy(self) -> GArray:
        return GArray((k, v.copy() if isinstance(v, GArray) else v) for k, v in self.items())


class Vec(tuple[float, float, float]):
    def __new__(cls, x: float = 0, y: float = 0, z: float = 0) -> Vec:
        return super().__new__(cls, (float(x), float(y), float(z)))


class LocStr(str):
    """A `&"LOCALIZED"` string."""


@dataclass(frozen=True)
class FuncRef:
    module: str  # "" for a builtin
    name: str


class GStruct:
    """A struct or entity: script fields, shared by reference.

    Python code may read and write script fields as attributes; unset fields read as None.
    """

    _own: ClassVar[frozenset[str]] = frozenset({"fields", "listeners", "removed"})
    readonly: ClassVar[frozenset[str]] = frozenset()

    fields: dict[str, Value]
    listeners: dict[str, list[_Listener]]
    removed: bool

    def __init__(self) -> None:
        self.fields = {}
        self.listeners = {}
        self.removed = False

    def __getattr__(self, name: str) -> Value:
        if name.startswith("_") or name in self._own:
            raise AttributeError(name)
        return self.fields.get(name)

    def __setattr__(self, name: str, value: Value) -> None:
        if name in self._own:
            object.__setattr__(self, name, value)
        else:
            self.fields[name] = value

    def check_field(self, name: str, value: Value) -> None:
        if name in self.readonly:
            raise GscError(f"field '{name}' is read-only")


@dataclass(eq=False)
class Thread:
    gen: Generator[Any, Any, Value]
    alive: bool = True
    running: bool = False
    done: bool = False
    result: Value = None
    steps: int = 0
    listeners: list[_Listener] = field(default_factory=list)


@dataclass(eq=False)
class _Listener:
    thread: Thread
    obj: GStruct
    name: str
    endon: bool
    active: bool = True

    def remove(self) -> None:
        if not self.active:
            return
        self.active = False
        entries = self.obj.listeners.get(self.name)
        if entries and self in entries:
            entries.remove(self)


@dataclass
class _Frame:
    module: str
    func: str
    self_obj: Value
    thread: Thread
    local: dict[str, Value] = field(default_factory=dict)
    line: int = 0
    endons: list[_Listener] = field(default_factory=list)


class _Break(Exception):
    pass


class _Continue(Exception):
    pass


class _Return(Exception):
    def __init__(self, value: Value) -> None:
        self.value = value


class _Killed(Exception):
    pass


Gen = Generator[Any, Any, Any]
Builtin = Callable[[Value, list[Value]], Value]


def type_name(value: Value) -> str:
    if value is None:
        return "undefined"
    names = {int: "int", float: "float", str: "string", LocStr: "string", Vec: "vector"}
    names.update({GArray: "array", FuncRef: "function"})
    return names.get(type(value), "entity" if isinstance(value, GStruct) else type(value).__name__)


def to_string(value: Value) -> str:
    if isinstance(value, str):
        return str(value)
    if isinstance(value, int):
        return str(int(value))
    if isinstance(value, float):
        return f"{value:g}"
    if isinstance(value, Vec):
        return "(" + ", ".join(f"{c:g}" for c in value) + ")"
    raise GscError(f"cannot convert {type_name(value)} to string")


def truthy(value: Value) -> bool:
    if isinstance(value, int | float):
        return value != 0
    raise GscError(f"cannot cast {type_name(value)} to bool")


def _is_number(value: Value) -> bool:
    return isinstance(value, int | float)


def _equals(a: Value, b: Value) -> bool:
    if _is_number(a) and _is_number(b):
        return math.isclose(a, b, rel_tol=0, abs_tol=1e-6)
    if isinstance(a, str) and isinstance(b, str):
        return a == b
    if isinstance(a, str) and _is_number(b) or isinstance(b, str) and _is_number(a):
        return to_string(a) == to_string(b)
    for kind in (Vec, FuncRef):
        if isinstance(a, kind) and isinstance(b, kind):
            return a == b
    if isinstance(a, GStruct) and isinstance(b, GStruct):
        return a is b
    raise GscError(f"cannot compare {type_name(a)} with {type_name(b)}")


def binary_op(op: str, a: Value, b: Value) -> Value:
    if op == "==":
        return int(_equals(a, b))
    if op == "!=":
        return int(not _equals(a, b))
    if op == "+" and (isinstance(a, str) or isinstance(b, str)):
        return to_string(a) + to_string(b)
    if op in ("+", "-") and isinstance(a, Vec) and isinstance(b, Vec):
        sign = 1 if op == "+" else -1
        return Vec(*(x + sign * y for x, y in zip(a, b, strict=True)))
    if not (_is_number(a) and _is_number(b)):
        raise GscError(f"'{op}' cannot be applied to {type_name(a)} and {type_name(b)}")
    if op in ("%", "|", "^", "&", "<<", ">>") and not (isinstance(a, int) and isinstance(b, int)):
        raise GscError(f"'{op}' needs integers")
    if op in ("/", "%") and b == 0:
        raise GscError("divide by zero")
    match op:
        case "+":
            return a + b
        case "-":
            return a - b
        case "*":
            return a * b
        case "/":
            if isinstance(a, int) and isinstance(b, int) and a % b == 0:
                return a // b
            return a / b
        case "%":
            return int(math.fmod(a, b))
        case "<":
            return int(a < b)
        case ">":
            return int(a > b)
        case "<=":
            return int(a <= b)
        case ">=":
            return int(a >= b)
        case "|":
            return a | b
        case "^":
            return a ^ b
        case "&":
            return a & b
        case "<<":
            return a << b
        case ">>":
            return a >> b
    raise GscError(f"unknown operator {op}")


def array_key(key: Value) -> int | str:
    if isinstance(key, int | str):
        return key
    raise GscError(f"{type_name(key)} is not a valid array index")


def _stored(value: Value) -> Value:
    return value.copy() if isinstance(value, GArray) else value


class Interpreter:
    """Runs scripts. The host supplies `load(module)` and `builtin(name)`."""

    def __init__(
        self,
        load: Callable[[str], ast.Script | None],
        builtin: Callable[[str], Builtin | None],
    ) -> None:
        sys.setrecursionlimit(max(sys.getrecursionlimit(), 10_000))
        self.load = load
        self.builtin = builtin
        self.time_ms = 0
        self.level = GStruct()
        self.anim = GStruct()
        self.game = GArray()
        self.threads: set[Thread] = set()
        self.current: Thread | None = None
        self._timers: list[tuple[int, int, Thread]] = []
        self._frame_end: list[Thread] = []
        self._order = count()
        self._yields: dict[int, bool] = {}

    # --- scheduler ---------------------------------------------------------

    def spawn(self, ref: FuncRef, self_obj: Value, args: list[Value]) -> Thread:
        """Start a thread; it runs at once until its first wait."""
        thread = Thread(iter(()))  # type: ignore[arg-type]
        thread.gen = self._thread_body(ref, self_obj, args, thread)
        self.threads.add(thread)
        self._step(thread, None)
        return thread

    def _thread_body(self, ref: FuncRef, self_obj: Value, args: list[Value], thread: Thread) -> Gen:
        if not ref.module:
            return self._call_builtin(ref.name, self_obj, args)
        return (yield from self._invoke(ref, self_obj, args, thread))

    def run_frame(self) -> None:
        """Advance one server frame and run everything that is due."""
        self.time_ms += FRAME_MS
        while self._timers and self._timers[0][0] <= self.time_ms:
            thread = heapq.heappop(self._timers)[2]
            if thread.alive:
                self._step(thread, None)
        while self._frame_end:
            thread = self._frame_end.pop(0)
            if thread.alive:
                self._step(thread, None)

    def notify(self, obj: GStruct, name: str, args: list[Value]) -> None:
        for listener in list(obj.listeners.get(name, ())):
            if not listener.active or not listener.thread.alive:
                continue
            if listener.endon:
                self.kill(listener.thread)
            else:
                listener.remove()
                listener.thread.listeners.remove(listener)
                self._step(listener.thread, [_stored(a) for a in args])

    def kill(self, thread: Thread) -> None:
        thread.alive = False
        self.threads.discard(thread)
        for listener in thread.listeners:
            listener.remove()
        thread.listeners.clear()
        if not thread.running:
            thread.gen.close()

    def kill_all(self) -> None:
        for thread in list(self.threads):
            self.kill(thread)
        self._timers.clear()
        self._frame_end.clear()

    def _step(self, thread: Thread, value: Value) -> None:
        previous, self.current = self.current, thread
        thread.running, thread.steps = True, 0
        try:
            request = thread.gen.send(value)
        except StopIteration as stop:
            thread.done, thread.result = True, stop.value
            self.kill(thread)
            return
        except _Killed:
            self.kill(thread)
            return
        except RecursionError as error:
            self.kill(thread)
            raise GscError("script stack overflow (runaway recursion)") from error
        except GscError:
            self.kill(thread)
            raise
        finally:
            thread.running, self.current = False, previous
        if not thread.alive:
            thread.gen.close()
        elif request[0] == "wait":
            ticks = max(1, math.ceil(request[1] * 1000 / FRAME_MS - 1e-6))
            when = self.time_ms + ticks * FRAME_MS
            heapq.heappush(self._timers, (when, next(self._order), thread))
        elif request[0] == "frameend":
            self._frame_end.append(thread)
        else:
            self._listen(thread, request[1], request[2], endon=False)

    def _listen(self, thread: Thread, obj: GStruct, name: str, endon: bool) -> _Listener:
        listener = _Listener(thread, obj, name, endon)
        obj.listeners.setdefault(name, []).append(listener)
        thread.listeners.append(listener)
        return listener

    def _check_alive(self, frame: _Frame) -> None:
        if not frame.thread.alive:
            raise _Killed

    # --- functions ---------------------------------------------------------

    def resolve(self, module: str, path: str | None, name: str) -> FuncRef:
        """Find the function `name` as seen from script `module`."""
        if path is not None:
            script = self.load(path)
            if script is None:
                raise GscError(f"unknown script {path}")
            if name not in script.functions:
                raise GscError(f"unknown function {path}::{name}")
            return FuncRef(path, name)
        own = self.load(module)
        for candidate in [module, *(own.includes if own else [])]:
            script = self.load(candidate)
            if script is None:
                raise GscError(f"unknown script {candidate}")
            if name in script.functions:
                return FuncRef(candidate, name)
        if self.builtin(name) is None:
            raise GscError(f"unknown function {name}")
        return FuncRef("", name)

    def _call_builtin(self, name: str, obj: Value, args: list[Value]) -> Value:
        function = self.builtin(name)
        assert function is not None
        try:
            return function(obj, args)
        except (TypeError, ValueError, IndexError, KeyError, AttributeError) as error:
            raise GscError(f"bad arguments to {name}(): {error}") from error

    def _invoke(self, ref: FuncRef, self_obj: Value, args: list[Value], thread: Thread) -> Gen:
        script = self.load(ref.module)
        if script is None or ref.name not in script.functions:
            raise GscError(f"unknown function {ref.module}::{ref.name}")
        function = script.functions[ref.name]
        frame = _Frame(ref.module, ref.name, self_obj, thread, line=function.line)
        for name, value in zip(function.params, args, strict=False):
            if value is not None:
                frame.local[name] = _stored(value)
        try:
            yield from self._exec(function.body, frame)
        except _Return as result:
            return result.value
        except GscError as error:
            error.stack.append((ref.name, script.file, frame.line))
            raise
        finally:
            for listener in frame.endons:
                listener.remove()
                if listener in thread.listeners:
                    thread.listeners.remove(listener)
        return None

    # --- statements --------------------------------------------------------

    def _count(self, frame: _Frame) -> None:
        frame.thread.steps += 1
        if frame.thread.steps > MAX_STEPS:
            raise GscError("potential infinite loop: too many statements without a wait")

    def _exec(self, stmt: ast.Stmt, frame: _Frame) -> Gen:
        frame.line = stmt.line
        self._count(frame)
        match stmt:
            case ast.Block():
                for child in stmt.body:
                    yield from self._exec(child, frame)
            case ast.ExprStmt():
                yield from self._value(stmt.expr, frame)
            case ast.Assign():
                yield from self._assign(stmt, frame)
            case ast.If():
                if truthy((yield from self._value(stmt.cond, frame))):
                    yield from self._exec(stmt.then, frame)
                elif stmt.other:
                    yield from self._exec(stmt.other, frame)
            case ast.While():
                yield from self._loop(stmt.cond, stmt.body, None, frame)
            case ast.For():
                if stmt.init:
                    yield from self._exec(stmt.init, frame)
                yield from self._loop(stmt.cond, stmt.body, stmt.step, frame)
            case ast.Switch():
                yield from self._switch(stmt, frame)
            case ast.Return():
                value = None
                if stmt.value is not None:
                    value = yield from self._value(stmt.value, frame)
                raise _Return(value)
            case ast.Break():
                raise _Break
            case ast.Continue():
                raise _Continue
            case ast.Wait():
                duration = yield from self._value(stmt.duration, frame)
                if not _is_number(duration) or duration < 0:
                    raise GscError("wait needs a non-negative number")
                yield ("wait", duration)
                frame.thread.steps = 0
                self._check_alive(frame)
            case ast.WaitFrameEnd():
                yield ("frameend",)
                self._check_alive(frame)

    def _loop(
        self, cond: ast.Expr | None, body: ast.Stmt, step: ast.Stmt | None, frame: _Frame
    ) -> Gen:
        while True:
            self._count(frame)
            if cond is not None:
                frame.line = cond.line
                if not truthy((yield from self._value(cond, frame))):
                    return
            try:
                yield from self._exec(body, frame)
            except _Break:
                return
            except _Continue:
                pass
            if step:
                yield from self._exec(step, frame)

    def _switch(self, stmt: ast.Switch, frame: _Frame) -> Gen:
        subject = yield from self._value(stmt.subject, frame)
        if not isinstance(subject, int | str):
            raise GscError(f"cannot switch on {type_name(subject)}")
        start = None
        for i, case in enumerate(stmt.cases):
            if case.value is not None and _equals(subject, self._eval(case.value, frame)):
                start = i
                break
        if start is None:
            start = next((i for i, c in enumerate(stmt.cases) if c.value is None), None)
        if start is None:
            return
        try:
            for case in stmt.cases[start:]:
                for child in case.body:
                    yield from self._exec(child, frame)
        except _Break:
            pass

    def _assign(self, stmt: ast.Assign, frame: _Frame) -> Gen:
        value = None
        if stmt.value is not None:
            value = yield from self._value(stmt.value, frame)
        store, key, owner = yield from self._slot(stmt.target, frame)
        if stmt.op in ("++", "--"):
            value = binary_op(stmt.op[0], store.get(key), 1)
        elif stmt.op != "=":
            value = binary_op(stmt.op[:-1], store.get(key), value)
        if owner is not None:
            owner.check_field(str(key), value)
        if value is None:
            store.pop(key, None)
        else:
            store[key] = _stored(value)

    def _slot(self, expr: ast.Expr, frame: _Frame) -> Gen:
        """Locate an assignable place as (mapping, key, owning struct or None)."""
        if isinstance(expr, ast.Var):
            if expr.name in ("self", "level", "game", "anim"):
                raise GscError(f"cannot assign to '{expr.name}'")
            return frame.local, expr.name, None
        if isinstance(expr, ast.FieldAccess):
            obj = yield from self._value(expr.obj, frame)
            if not isinstance(obj, GStruct) or obj.removed:
                raise GscError(f"cannot set field '{expr.name}' on {self._describe(obj)}")
            return obj.fields, expr.name, obj
        if not isinstance(expr, ast.Index):
            raise GscError("expression cannot be assigned to")
        index = array_key((yield from self._value(expr.index, frame)))
        if isinstance(expr.obj, ast.Var) and expr.obj.name == "game":
            return self.game, index, None
        store, key, owner = yield from self._slot(expr.obj, frame)
        array = store.get(key)
        if array is None:
            if owner is not None:
                owner.check_field(str(key), array)
            array = store[key] = GArray()
        if not isinstance(array, GArray):
            raise GscError(f"cannot index {type_name(array)} for assignment")
        return array, index, None

    # --- expressions -------------------------------------------------------

    def _may_yield(self, expr: ast.Expr) -> bool:
        cached = self._yields.get(id(expr))
        if cached is None:
            cached = any(isinstance(n, ast.Call) for n in ast.walk(expr))
            self._yields[id(expr)] = cached
        return cached

    def _value(self, expr: ast.Expr, frame: _Frame) -> Gen:
        if not self._may_yield(expr):
            return self._eval(expr, frame)
        match expr:
            case ast.Call():
                return (yield from self._call(expr, frame))
            case ast.Binary(op="&&" | "||"):
                left = truthy((yield from self._value(expr.left, frame)))
                if left == (expr.op == "||"):
                    return int(left)
                return int(truthy((yield from self._value(expr.right, frame))))
            case ast.Binary():
                a = yield from self._value(expr.left, frame)
                b = yield from self._value(expr.right, frame)
                return binary_op(expr.op, a, b)
            case ast.Unary():
                return self._unary(expr.op, (yield from self._value(expr.operand, frame)))
            case ast.FieldAccess():
                return self._field((yield from self._value(expr.obj, frame)), expr.name)
            case ast.Index():
                obj = yield from self._value(expr.obj, frame)
                return self._index(obj, (yield from self._value(expr.index, frame)))
            case ast.VectorExpr():
                items = []
                for item in expr.items:
                    items.append((yield from self._value(item, frame)))
                return self._vector(items)
        raise GscError(f"unsupported expression {type(expr).__name__}")

    def _eval(self, expr: ast.Expr, frame: _Frame) -> Value:
        """Evaluate an expression that contains no calls."""
        match expr:
            case ast.Literal():
                return expr.value
            case ast.Var():
                match expr.name:
                    case "self":
                        return frame.self_obj
                    case "level":
                        return self.level
                    case "game":
                        return self.game
                    case "anim":
                        return self.anim
                return frame.local.get(expr.name)
            case ast.FieldAccess():
                return self._field(self._eval(expr.obj, frame), expr.name)
            case ast.Index():
                return self._index(self._eval(expr.obj, frame), self._eval(expr.index, frame))
            case ast.Binary(op="&&" | "||"):
                left = truthy(self._eval(expr.left, frame))
                if left == (expr.op == "||"):
                    return int(left)
                return int(truthy(self._eval(expr.right, frame)))
            case ast.Binary():
                return binary_op(
                    expr.op, self._eval(expr.left, frame), self._eval(expr.right, frame)
                )
            case ast.Unary():
                return self._unary(expr.op, self._eval(expr.operand, frame))
            case ast.EmptyArray():
                return GArray()
            case ast.LocString():
                return LocStr(expr.value)
            case ast.VectorExpr():
                return self._vector([self._eval(i, frame) for i in expr.items])
            case ast.FuncRefExpr():
                return self.resolve(frame.module, expr.path, expr.name)
        raise GscError(f"unsupported expression {type(expr).__name__}")

    @staticmethod
    def _describe(obj: Value) -> str:
        return "a removed entity" if isinstance(obj, GStruct) and obj.removed else type_name(obj)

    @staticmethod
    def _vector(items: list[Value]) -> Vec:
        if not all(_is_number(i) for i in items):
            raise GscError("vector components must be numbers")
        return Vec(*items)

    @staticmethod
    def _unary(op: str, value: Value) -> Value:
        if op == "!":
            return int(not truthy(value))
        if op == "-" and isinstance(value, Vec):
            return Vec(*(-c for c in value))
        if not _is_number(value) or (op == "~" and not isinstance(value, int)):
            raise GscError(f"'{op}' cannot be applied to {type_name(value)}")
        return -value if op == "-" else ~value

    def _field(self, obj: Value, name: str) -> Value:
        if isinstance(obj, GStruct) and not obj.removed:
            return obj.fields.get(name)
        if name == "size" and isinstance(obj, GArray | str):
            return len(obj)
        raise GscError(f"cannot read field '{name}' of {self._describe(obj)}")

    def _index(self, obj: Value, key: Value) -> Value:
        if isinstance(obj, GArray):
            return obj.get(array_key(key))
        if isinstance(obj, str | Vec) and isinstance(key, int) and 0 <= key < len(obj):
            return obj[key]
        raise GscError(f"cannot index {self._describe(obj)} with {type_name(key)}")

    def _call(self, call: ast.Call, frame: _Frame) -> Gen:
        frame.line = call.line
        obj = None
        if call.obj is not None:
            obj = yield from self._value(call.obj, frame)
            if obj is None or isinstance(obj, GStruct) and obj.removed:
                raise GscError(f"cannot call {call.name}() on {self._describe(obj)}")
        if call.path is None and call.name in ("waittill", "waittillmatch", "endon", "notify"):
            return (yield from self._event(call, obj, frame))
        ref: Value
        if call.target is not None:
            ref = yield from self._value(call.target, frame)
            if not isinstance(ref, FuncRef):
                raise GscError(f"{type_name(ref)} is not a function pointer")
        else:
            assert call.name is not None
            ref = self.resolve(frame.module, call.path, call.name)
        args = []
        for arg in call.args:
            args.append((yield from self._value(arg, frame)))
        frame.line = call.line
        callee_self = obj if call.obj is not None else frame.self_obj
        result = None
        if call.threaded:
            self.spawn(ref, callee_self if ref.module else obj, args)
        elif ref.module:
            result = yield from self._invoke(ref, callee_self, args, frame.thread)
        else:
            result = self._call_builtin(ref.name, obj, args)
        self._check_alive(frame)
        return result

    def _event(self, call: ast.Call, obj: Value, frame: _Frame) -> Gen:
        if not isinstance(obj, GStruct):
            raise GscError(f"{call.name} needs an object, got {type_name(obj)}")
        if not call.args:
            raise GscError(f"{call.name} needs an event name")
        name = yield from self._value(call.args[0], frame)
        if not isinstance(name, str):
            raise GscError(f"event name must be a string, got {type_name(name)}")
        if call.name == "endon":
            listener = self._listen(frame.thread, obj, name, endon=True)
            frame.endons.append(listener)
        elif call.name == "notify":
            args = []
            for arg in call.args[1:]:
                args.append((yield from self._value(arg, frame)))
            self.notify(obj, name, args)
            self._check_alive(frame)
        else:
            results = yield ("waittill", obj, name)
            frame.thread.steps = 0
            self._check_alive(frame)
            if call.name == "waittill":
                for i, target in enumerate(call.args[1:]):
                    if not isinstance(target, ast.Var):
                        raise GscError("waittill outputs must be local variables")
                    if i < len(results) and results[i] is not None:
                        frame.local[target.name] = results[i]
                    else:
                        frame.local.pop(target.name, None)
        return None
