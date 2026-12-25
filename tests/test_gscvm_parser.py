import pytest
from gscvm import parser as ast
from gscvm.parser import GscSyntaxError, parse


def body(source: str) -> list[ast.Stmt]:
    return parse("f() { " + source + " }").functions["f"].body.body


def test_directives_functions_and_case() -> None:
    script = parse(
        '#include maps\\mp\\_Utility;\n#using_animtree("x");\n'
        "/# dev() { broken( #/\n/* c */ Foo(A, b) // c\n{ }\nfoo() {}"
    )
    assert script.includes == ["maps\\mp\\_utility"]
    assert script.functions["foo"].params == ["a", "b"]
    assert [f.name for f in script.duplicates] == ["foo"]


def test_all_statement_and_call_forms_parse() -> None:
    parse(
        """
f(x)
{
    for(;;) { break; }
    for(i = 0; i < 3; i++) continue;
    while(x && !x || x % 2 == 1) x--;
    switch(x) { case "a": case 2: break; default: return; }
    wait .05; wait(1); waittillframeend;
    a = []; a[a.size] = (1, -2, x); s = &"MP_X"; r = ::f; q = maps\\mp\\_x::g;
    maps\\mp\\_x::g(); [[r]](1); self [[r]](); level.cb = q; [[level.cb]]();
    self f(); self thread f(); thread f(); level thread maps\\mp\\_x::g(a[a[0]]);
    y = self getAngles()[1]; self.pers["t"] += 1; self waittill("e", p, q);
    x = ~x & 3 | 4 ^ 1 << 2 >> 1;
}
"""
    )


def test_precedence_and_method_binding() -> None:
    stmt = body("a = 1 + 2 * 3 == 7 && !self f();")[0]
    assert isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.Binary)
    assert stmt.value.op == "&&"
    assert isinstance(stmt.value.right, ast.Unary)
    assert isinstance(stmt.value.right.operand, ast.Call)


@pytest.mark.parametrize(
    ("source", "message"),
    [
        ("x = a ? 1 : 2;", "?:"),
        ("foreach(a in b) {}", "foreach"),
        ("do { } while(1);", "do"),
        ("x = (1, 2);", "three components"),
        ("x + 1;", "assignment or a call"),
        ("x = 1", "expected ';'"),
        ("/* open", "unterminated"),
    ],
)
def test_rejections(source: str, message: str) -> None:
    with pytest.raises(GscSyntaxError, match=message.replace("?", "\\?")):
        body(source)


def test_error_position() -> None:
    with pytest.raises(GscSyntaxError) as info:
        parse("f()\n{\n  x = ;\n}", "a.gsc")
    assert (info.value.file, info.value.line, info.value.col) == ("a.gsc", 3, 7)


def test_preprocessor_only_when_asked() -> None:
    source = "f() {\n#if defined(A)\n x = 1;\n#else\n x = 2;\n#endif\n}"
    stmt = parse(source, defines=frozenset({"A"})).functions["f"].body.body[0]
    assert stmt.line == 3
    with pytest.raises(GscSyntaxError):
        parse(source)
