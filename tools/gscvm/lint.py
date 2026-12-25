"""Static checks for a mod folder: `python -m gscvm.lint <mod_dir>`.

A clean result does not prove that the scripts load or behave correctly on a console.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

from gscvm import parser as ast

DEFAULT_STOCK_LIST = Path(__file__).with_name("builtins.json")
_GLOBALS = {"self", "level", "game", "anim"}
_WAITING_EVENTS = {"waittill", "waittillmatch"}
_EVENTS = _WAITING_EVENTS | {"endon", "notify"}


@dataclass(frozen=True)
class Finding:
    file: str
    line: int
    col: int
    severity: str  # "error" or "warning"
    message: str

    def __str__(self) -> str:
        return f"{self.file}:{self.line}:{self.col}: {self.severity}: {self.message}"


class _Linter:
    def __init__(self, mod_dir: Path, stock: dict[str, object]) -> None:
        self.builtins: set[str] = set(stock["builtins"])  # type: ignore[call-overload]
        self.external: dict[str, set[str]] = {
            path.lower(): set(names)
            for path, names in stock["external"].items()  # type: ignore[attr-defined]
        }
        self.findings: list[Finding] = []
        self.scripts: dict[str, ast.Script] = {}
        self.broken: set[str] = set()
        for file in sorted(mod_dir.rglob("*")):
            if file.suffix.lower() != ".gsc" or not file.is_file():
                continue
            relative = file.relative_to(mod_dir)
            module = "\\".join(relative.with_suffix("").parts).lower()
            try:
                self.scripts[module] = ast.parse_file(file, relative.as_posix())
            except ast.GscSyntaxError as error:
                self.broken.add(module)
                self.add(error.file, error.line, error.col, "error", error.message)

    def add(self, file: str, line: int, col: int, severity: str, message: str) -> None:
        self.findings.append(Finding(file, line, col, severity, message))

    def report(self, script: ast.Script, node: ast.Node, severity: str, message: str) -> None:
        self.add(script.file, node.line, node.col, severity, message)

    def run(self) -> list[Finding]:
        for script in self.scripts.values():
            for include in script.includes:
                if not self.knows_module(include):
                    self.add(script.file, 1, 1, "error", f"unresolved #include {include}")
            for duplicate in script.duplicates:
                self.report(script, duplicate, "error", f"duplicate function {duplicate.name}")
            for function in [*script.functions.values(), *script.duplicates]:
                self.check_references(script, function)
                self.check_loops(script, function)
                self.check_locals(script, function)
        return sorted(self.findings, key=lambda f: (f.file, f.line, f.col, f.message))

    def knows_module(self, module: str) -> bool:
        return module in self.scripts or module in self.broken or module in self.external

    def check_references(self, script: ast.Script, function: ast.Function) -> None:
        for node in ast.walk(function):
            if isinstance(node, ast.FuncRefExpr):
                self.check_name(script, node, node.path, node.name, None)
            elif isinstance(node, ast.Call) and node.name is not None:
                if node.path is None and node.name in _EVENTS:
                    if node.obj is None:
                        self.report(script, node, "error", f"{node.name} needs an object")
                    continue
                self.check_name(script, node, node.path, node.name, len(node.args))

    def check_name(
        self,
        script: ast.Script,
        node: ast.Node,
        path: str | None,
        name: str,
        argc: int | None,
    ) -> None:
        if path is not None:
            modules = [path]
            if not self.knows_module(path):
                self.report(script, node, "error", f"unknown script {path}")
                return
        else:
            own = next(k for k, v in self.scripts.items() if v is script)
            modules = [own, *script.includes]
        for module in modules:
            target = self.scripts.get(module)
            if target is None:
                if name in self.external.get(module, ()) or module in self.broken:
                    return
                continue
            function = target.functions.get(name)
            if function is not None:
                if argc is not None and argc > len(function.params):
                    message = f"{name} takes {len(function.params)} arguments, got {argc}"
                    self.report(script, node, "error", message)
                return
        if path is None and name in self.builtins:
            return
        where = f"{path}::{name}" if path else name
        self.report(script, node, "error", f"unresolved function or unknown builtin {where}")

    def may_wait(self, script: ast.Script, call: ast.Call) -> bool:
        if call.threaded:
            return False
        if call.target is not None or call.path is not None:
            return True
        if call.name in _EVENTS:
            return call.name in _WAITING_EVENTS
        includes = [self.scripts.get(m) for m in script.includes]
        for target in [script, *includes]:
            if target is not None and call.name in target.functions:
                return True
        return any(call.name in self.external.get(m, ()) for m in script.includes)

    def check_loops(self, script: ast.Script, function: ast.Function) -> None:
        for node in ast.walk(function):
            if not isinstance(node, ast.For | ast.While):
                continue
            if node.cond is not None and not _is_true(node.cond):
                continue
            inner = list(ast.walk(node.body))
            if any(isinstance(n, ast.Wait | ast.WaitFrameEnd) for n in inner):
                continue
            calls = [n for n in inner if isinstance(n, ast.Call)]
            if any(self.may_wait(script, c) for c in calls):
                continue
            exits = any(isinstance(n, ast.Break | ast.Return) for n in inner)
            severity = "warning" if calls or exits else "error"
            self.report(script, node, severity, "endless loop without a wait")

    def check_locals(self, script: ast.Script, function: ast.Function) -> None:
        """Warn about reads of a local that no statement in the function assigns."""
        assigned = set(function.params) | _GLOBALS
        targets: set[int] = set()
        for node in ast.walk(function):
            if isinstance(node, ast.Assign):
                root = node.target
                while isinstance(root, ast.Index):
                    root = root.obj
                if isinstance(root, ast.Var):
                    assigned.add(root.name)
                    targets.add(id(root))
            elif isinstance(node, ast.Call) and node.name == "waittill" and node.path is None:
                for output in node.args[1:]:
                    if isinstance(output, ast.Var):
                        assigned.add(output.name)
        for var in (n for n in ast.walk(function) if isinstance(n, ast.Var)):
            if id(var) not in targets and var.name not in assigned:
                assigned.add(var.name)  # one warning per name
                self.report(script, var, "warning", f"local '{var.name}' is never assigned")


def _is_true(expr: ast.Expr) -> bool:
    return isinstance(expr, ast.Literal) and isinstance(expr.value, int) and expr.value != 0


def lint(mod_dir: Path, stock_list: Path = DEFAULT_STOCK_LIST) -> list[Finding]:
    return _Linter(mod_dir, json.loads(stock_list.read_text())).run()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="gscvm.lint", description=__doc__.splitlines()[0])
    parser.add_argument("mod_dir", type=Path)
    parser.add_argument("--stock-list", type=Path, default=DEFAULT_STOCK_LIST)
    args = parser.parse_args(argv)
    if not args.mod_dir.is_dir():
        parser.error(f"{args.mod_dir} is not a directory")
    findings = lint(args.mod_dir, args.stock_list)
    for finding in findings:
        print(finding)
    errors = sum(f.severity == "error" for f in findings)
    print(f"{errors} error(s), {len(findings) - errors} warning(s)", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
