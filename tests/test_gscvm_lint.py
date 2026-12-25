from pathlib import Path

import pytest
from gscvm.lint import lint, main


def check(tmp_path: Path, source: str, other: str = "g(a) {}") -> list[str]:
    folder = tmp_path / "maps" / "mp"
    folder.mkdir(parents=True)
    (folder / "t.gsc").write_text(source)
    (folder / "o.gsc").write_text(other)
    return [f"{f.severity}: {f.message}" for f in lint(tmp_path)]


def test_clean(tmp_path: Path) -> None:
    source = """
#include maps\\mp\\o;
#include maps\\mp\\gametypes\\_hud_util;
f(a) { g(1); g(); maps\\mp\\o::g(2); x = ::f; [[x]](1); self endon("d"); wait 1;
    createFontString("default", 1); maps\\mp\\gametypes\\_globallogic::init();
    for(;;) { self waittill("x", p); y = p; }
    z[0] = 1; z[1] = y; }
"""
    assert check(tmp_path, source) == []


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("f() {} f() {}", "error: duplicate function f"),
        ("f() { maps\\mp\\o::g(1, 2); }", "error: g takes 1 arguments, got 2"),
        ("f() { nope(); }", "error: unresolved function or unknown builtin nope"),
        ("f() { x = ::nope; }", "error: unresolved function or unknown builtin nope"),
        ("f() { maps\\mp\\o::nope(); }", "error: unresolved function or unknown builtin maps"),
        ("f() { maps\\mp\\gone::g(); }", "error: unknown script maps\\mp\\gone"),
        ("#include maps\\mp\\gone;\n", "error: unresolved #include maps\\mp\\gone"),
        ("f() { for(;;) { x = 1; } }", "error: endless loop without a wait"),
        ("f() { while(true) { getTime(); } }", "warning: endless loop without a wait"),
        ("f() { x = y; }", "warning: local 'y' is never assigned"),
        ("f() {", "error: unexpected"),
    ],
)
def test_findings(tmp_path: Path, source: str, expected: str) -> None:
    findings = check(tmp_path, source)
    assert len(findings) == 1
    assert findings[0].startswith(expected)


def test_loop_with_script_call_may_wait(tmp_path: Path) -> None:
    assert check(tmp_path, "f() { while(1) { g(); } } g() { wait 1; }") == []


def test_exit_code(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "a.gsc").write_text("f() { nope(); }")
    assert main([str(tmp_path)]) == 1
    assert "a.gsc:1:7: error" in capsys.readouterr().out
