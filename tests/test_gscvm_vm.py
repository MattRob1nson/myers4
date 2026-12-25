from pathlib import Path

import pytest
from gscvm.engine import Engine
from gscvm.vm import GArray, GscError, Vec

CALLBACKS = """
CodeCallback_StartGameType() {}
CodeCallback_PlayerConnect()
{
    level.connects[level.connects.size] = self.name;
    self waittill("begin");
    level.begins++;
}
CodeCallback_PlayerDisconnect() { self notify("disconnect"); level.left++; }
CodeCallback_PlayerDamage(i, attacker, damage, flags, means, weapon, point, dir, hit, offset)
{
    self finishPlayerDamage(i, attacker, damage, flags, means, weapon, point, dir, hit, offset);
}
CodeCallback_PlayerKilled(i, attacker, damage, means) { level.killed = means; }
"""

MAIN = """
main()
{
    level.connects = [];
    level.begins = 0;
    level.left = 0;
    level.ticks = 0;
    if(!isdefined(game["loads"]))
        game["loads"] = 0;
    game["loads"]++;
    level thread ticker();
}
ticker() { for(;;) { level.ticks++; wait 0.05; } }
"""


def make(tmp_path: Path, source: str = "f() {}", **kwargs: object) -> Engine:
    types = tmp_path / "maps" / "mp" / "gametypes"
    types.mkdir(parents=True, exist_ok=True)
    (types / "_callbacksetup.gsc").write_text(CALLBACKS)
    (types / "war.gsc").write_text(MAIN)
    (tmp_path / "t.gsc").write_text(source)
    engine = Engine([tmp_path], **kwargs)  # type: ignore[arg-type]
    engine.start_level()
    return engine


def run(tmp_path: Path, source: str) -> object:
    return make(tmp_path, source).call("t", "f")


def test_numbers_strings_and_comparisons(tmp_path: Path) -> None:
    source = """
f()
{
    r = [];
    r[0] = 6 / 3; r[1] = 7 / 2; r[2] = "a" + 1 + 2.5; r[3] = 1 + 2 + "a";
    r[4] = "5" == 5; r[5] = 1 == 1.0; r[6] = (1,2,3) + (1,1,1); r[7] = -7 % 3;
    r[8] = "abc"[1] + "abc".size;
    return r;
}
"""
    result = run(tmp_path, source)
    assert isinstance(result, GArray)
    assert list(result.values()) == [2, 3.5, "a12.5", "3a", 1, 1, Vec(2, 3, 4), -1, "b3"]
    assert isinstance(result[0], int)


@pytest.mark.parametrize(
    ("statement", "message"),
    [
        ("x = u.field;", "cannot read field 'field' of undefined"),
        ("u.field = 1;", "cannot set field"),
        ("if(u) return;", "cannot cast undefined to bool"),
        ("x = u + 1;", "cannot be applied"),
        ("x = u == 1;", "cannot compare"),
        ("u foo();", "on undefined"),
        ("x = 1 / 0;", "divide by zero"),
        ("notabuiltin();", "unknown function notabuiltin"),
        ('if("s") return;', "cannot cast string"),
    ],
)
def test_script_errors(tmp_path: Path, statement: str, message: str) -> None:
    with pytest.raises(GscError, match=message):
        run(tmp_path, "f() { " + statement + " } foo() {}")


def test_error_has_location_and_stack(tmp_path: Path) -> None:
    with pytest.raises(GscError) as info:
        run(tmp_path, "f()\n{\n g();\n}\ng()\n{\n x = u.a;\n}")
    assert [(name, line) for name, _, line in info.value.stack] == [("g", 7), ("f", 3)]
    assert "t.gsc:7:" in str(info.value)


def test_arrays_copy_and_structs_share(tmp_path: Path) -> None:
    source = """
f()
{
    a = []; a["n"][0] = 1;
    s = spawnstruct(); s.v = 1; s.list = a;
    b = a; b["n"][0] = 2;
    change(a, s);
    s.list["n"][0] += 10;
    return a["n"][0] + "," + b["n"][0] + "," + s.v + "," + s.list["n"][0];
}
change(x, y) { x["n"][0] = 9; y.v = 2; }
"""
    assert run(tmp_path, source) == "1,2,2,11"


def test_control_flow(tmp_path: Path) -> None:
    source = """
f()
{
    out = "";
    for(i = 0; i < 6; i++)
    {
        switch(i)
        {
            case 0: continue;
            case 1: out += "a";
            case 2: out += "b"; break;
            case 4: return out + "end";
            default: out += "d";
        }
    }
}
"""
    assert run(tmp_path, source) == "abbdend"


def test_thread_runs_until_first_wait_and_wait_quantises(tmp_path: Path) -> None:
    source = """
f() { level.log = ""; thread child(); level.log += "p"; wait 0.06; level.log += "w"; }
child() { level.log += "c"; wait 0.01; level.log += "d"; }
"""
    engine = make(tmp_path, source)
    engine.thread("t", "f")
    assert engine.level.log == "cp"
    engine.frame()
    assert engine.level.log == "cpd"
    engine.frame()
    assert engine.level.log == "cpdw"


def test_waittill_order_params_and_frame_end(tmp_path: Path) -> None:
    source = """
f()
{
    level.log = "";
    thread waiter("1"); thread waiter("2");
    thread late();
    level notify("go", "x", 3);
    level.log += "after";
}
waiter(id) { level waittill("go", a, b); level.log += id + a + b + " "; }
late() { waittillframeend; level.log += " end"; }
"""
    engine = make(tmp_path, source)
    engine.call("t", "f")
    assert engine.level.log == "1x3 2x3 after"
    engine.frame()
    assert engine.level.log == "1x3 2x3 after end"


def test_endon_covers_called_functions_only_while_on_stack(tmp_path: Path) -> None:
    source = """
f() { level.log = ""; thread a(); thread b(); thread self_kill(); }
a() { level endon("stop"); inner(); level.log += "A"; }
inner() { wait 0.1; level.log += "I"; }
b() { scoped(); wait 0.1; level.log += "B"; }
scoped() { level endon("stop"); wait 0.05; }
self_kill() { level endon("die"); level notify("die"); level.log += "never"; }
"""
    engine = make(tmp_path, source)
    engine.call("t", "f")
    engine.run(0.05)
    engine.level.log += "|"
    engine.vm.notify(engine.level, "stop", [])
    engine.run(0.5)
    assert engine.level.log == "|B"


def test_infinite_loop_guard(tmp_path: Path) -> None:
    with pytest.raises(GscError, match="infinite loop"):
        run(tmp_path, "f() { for(;;) { } }")


def test_level_threads_and_builtin_recording(tmp_path: Path) -> None:
    engine = make(tmp_path, 'f() { playFX(1, (0,0,0)); precacheShader("x"); }')
    with pytest.raises(GscError, match="unknown function playfx"):
        engine.call("t", "f")
    engine.run(0.5)
    assert engine.level.ticks == 11


def test_connect_damage_kill_and_disconnect(tmp_path: Path) -> None:
    engine = make(tmp_path)
    bot = engine.connect("bot", bot=True)
    host = engine.connect("host")
    other = engine.connect("other")
    assert (bot.entnum, host.entnum, other.entnum, bot.isbot, host.isbot) == (1, 0, 2, 1, 0)
    engine.frame()
    assert engine.level.begins == 3
    engine.damage(other, host, "MOD_MELEE")
    assert engine.level.killed is None  # spectators cannot be hurt
    other.sessionstate, other.health = "playing", 100
    engine.damage(other, host, "MOD_MELEE", amount=40)
    assert other.health == 60
    engine.damage(other, host, "MOD_MELEE")
    assert (other.health, engine.level.killed) == (0, "MOD_MELEE")
    engine.kill(host, None, "MOD_FALLING")
    assert engine.level.killed == "MOD_FALLING"
    engine.disconnect(other)
    assert engine.level.left == 1 and other not in engine.players and other.removed


def test_read_only_and_validated_fields(tmp_path: Path) -> None:
    engine = make(tmp_path, 'f(p) { p.isbot = 1; } g(p) { p.sessionstate = "alive"; }')
    player = engine.connect("a")
    with pytest.raises(GscError, match="read-only"):
        engine.call("t", "f", player)
    with pytest.raises(GscError, match="not a valid sessionstate"):
        engine.call("t", "g", player)


def test_addtestclient_and_kick(tmp_path: Path) -> None:
    source = "f() { return addTestClient(); } k(n) { kick(n); }"
    engine = make(tmp_path, source, files={"scriptdata/botnames.txt": "Named\n"})
    bot = engine.call("t", "f")
    assert bot.name == "Named"
    engine.call("t", "k", bot.entnum)
    assert bot in engine.players
    engine.frame()
    assert bot not in engine.players
    engine.addtestclient_fails = True
    assert engine.call("t", "f") is None


@pytest.mark.parametrize("preserve", [True, False])
def test_map_restart(tmp_path: Path, preserve: bool) -> None:
    source = 'f(p, keep) { p.pers["x"] = 1; p.junk = 1; setDvar("m4_a", 5); map_restart(keep); }'
    engine = make(tmp_path, source)
    player, bot = engine.connect("a"), engine.connect("b", bot=True)
    engine.frame()
    engine.call("t", "f", player, int(preserve))
    engine.run(0.1)
    assert engine.players == [player, bot]
    assert engine.game["loads"] == (2 if preserve else 1)
    assert player.pers.get("x") == (1 if preserve else None)
    assert player.junk is None
    assert engine.dvars["m4_a"] == "5"
    assert list(engine.level.connects.values()) == ["a", "b"] and engine.level.begins == 2


def test_map_change(tmp_path: Path) -> None:
    engine = make(tmp_path, 'f() { exec("map mp_strike"); }', files={"keep": "1"})
    player, _ = engine.connect("a"), engine.connect("b", bot=True)
    engine.map_change_fails = True
    engine.call("t", "f")
    engine.run(0.1)
    assert engine.levels_loaded == ["mp_crash"]
    engine.map_change_fails = False
    engine.call("t", "f")
    engine.run(0.1)
    assert engine.levels_loaded == ["mp_crash", "mp_strike"]
    assert engine.dvars["mapname"] == "mp_strike"
    assert engine.players == [player] and engine.game["loads"] == 1
    assert engine.console == ["map mp_strike", "map mp_strike"] and engine.files["keep"] == "1"


def test_files(tmp_path: Path) -> None:
    source = """
f()
{
    missing = fs_fopen("io/x.txt", "read");
    h = fs_fopen("io/x.txt", "write"); fs_writeline(h, "one"); fs_writeline(h, ""); fs_fclose(h);
    h = fs_fopen("IO\\\\X.TXT", "append"); fs_writeline(h, "two"); fs_fclose(h);
    h = fs_fopen("io/x.txt", "read"); out = missing + "";
    for(;;)
    {
        line = fs_readline(h);
        if(!isDefined(line))
            break;
        out += "[" + line + "]";
    }
    fs_fclose(h);
    return out;
}
leak() { for(i = 0; i < 9; i++) fs_fopen("y", "write"); }
bad() { fs_fclose(0); }
one() { return fs_fopen("y", "write"); }
"""
    engine = make(tmp_path, source)
    assert engine.call("t", "f") == "0[one][][two]"
    assert engine.files == {"io/x.txt": "one\n\ntwo\n"} and not engine.handles
    with pytest.raises(GscError, match="invalid filehandle"):
        engine.call("t", "bad")
    with pytest.raises(GscError, match="maximum open file handles"):
        engine.call("t", "leak")
    engine.exec("map mp_bog")
    engine.frame()
    assert engine.call("t", "one") == 1
