import pytest
from myers4_agent.hostfiles import parse_status as agent_parse
from myers4_agent.hostfiles import render_command, render_none
from stubs.harness import REPO, World, parse_status

FIXTURE = parse_status((REPO / "shared" / "fixtures" / "status_hunt.txt").read_text())


def end_round(world: World) -> None:
    hunter = world.hunter()
    for victim in world.humans():
        world.knife(victim, hunter)
    world.run(0.5)


def next_level(world: World) -> None:
    loaded = len(world.engine.levels_loaded)
    world.until(lambda: len(world.engine.levels_loaded) > loaded, 40)
    world.run(0.5)


def test_status_has_the_shape_of_the_fixture() -> None:
    world = World()
    world.hunt("Alice", "Second|Player", "Cara")
    world.knife(world.humans()[-1], world.hunter())
    world.run(3)
    status = world.status()
    assert FIXTURE is not None
    assert status["keys"] == FIXTURE["keys"]
    assert ("human", "1", "0", "Second|Player") in status["p"]
    assert status["mode"] == "myers4" and status["phase"] == "LAST_HUMAN"
    assert status["boot"].startswith("b") and status["boot"][1:].isdigit()
    assert status["match"] == f"{status['boot']}-1"
    assert all(len(e) == 4 for e in status["ev"])


def test_status_alternates_between_the_two_files() -> None:
    world = World()
    for name, parity in (("io/status0.txt", 0), ("io/status1.txt", 1)):
        status = parse_status(world.files[name])
        assert status is not None and int(status["seq"]) % 2 == parity


def test_vote_is_accepted_then_applied() -> None:
    world = World()
    world.hunt("Alice", "Bob")
    world.command("set_next_map", map_id="mp_strike")
    assert world.ack("c_1") == ("accepted", "-")
    assert world.status()["next"] == "mp_strike"
    end_round(world)
    next_level(world)
    assert world.engine.console == ["map mp_strike"]
    assert world.ack("c_1") == ("applied", "-")
    assert world.status()["next"] == "-"
    assert world.payloads("map_loaded") == ["mp_strike"]


def test_vote_during_intermission_counts() -> None:
    world = World(intermission_seconds=8)
    world.hunt("Alice", "Bob")
    end_round(world)
    world.command("set_next_map", map_id="mp_bog")
    assert world.ack("c_1") == ("accepted", "-")
    next_level(world)
    assert world.engine.console == ["map mp_bog"]


@pytest.mark.parametrize(
    ("kwargs", "reason"),
    [
        ({"boot": "b1", "map_id": "mp_strike"}, "stale_boot"),
        ({"match": "b1-99", "map_id": "mp_strike"}, "stale_match"),
        ({"map_id": "mp_nowhere"}, "bad_map"),
        ({}, "bad_map"),
    ],
)
def test_rejected_votes(kwargs: dict[str, str], reason: str) -> None:
    world = World()
    world.hunt("Alice", "Bob")
    world.command("set_next_map", **kwargs)
    assert world.ack("c_1") == ("rejected", reason)
    assert world.status()["next"] == "-"


def test_vote_for_a_map_outside_the_configured_pool() -> None:
    world = World(maps="mp_crash,mp_bog")
    world.hunt("Alice", "Bob")
    world.command("set_next_map", map_id="mp_strike")
    assert world.ack("c_1") == ("rejected", "bad_map")


def test_unknown_type_and_incomplete_files() -> None:
    world = World()
    world.hunt("Alice", "Bob")
    world.command("reboot")
    assert world.ack("c_1") == ("rejected", "bad_type")
    world.files["io/cmd.txt"] = "M4CMD=1\nid=c_2\ntype=restart_round\n"  # no end line
    world.run(2)
    world.files["io/cmd.txt"] = "M4CMD=1\nid=none\nend=none\n"
    world.run(2)
    assert [a[0] for a in world.status()["ack"]] == ["c_1"]


def test_duplicate_id_is_answered_once() -> None:
    world = World()
    world.hunt("Alice", "Bob")
    world.command("set_next_map", map_id="mp_strike")
    world.command("set_next_map", map_id="mp_bog")
    assert world.ack("c_1") == ("accepted", "-")
    assert world.status()["next"] == "mp_strike"
    end_round(world)
    next_level(world)
    world.run(3)  # the same file is still there after the map change
    assert world.ack("c_1") == ("applied", "-")


def test_restart_round() -> None:
    world = World()
    world.command("restart_round", "c_idle")
    assert world.ack("c_idle") == ("rejected", "not_running")
    world.hunt("Alice", "Bob")
    world.command("restart_round")
    assert world.ack("c_1") == ("applied", "-")
    assert world.results() == [("aborted", "admin_restart")]
    next_level(world)
    assert world.engine.levels_loaded == ["mp_crash", "mp_crash"]


def test_map_change_failure_is_reported_and_recovered() -> None:
    world = World()
    world.hunt("Alice", "Bob")
    world.engine.map_change_fails = True
    world.command("set_next_map", map_id="mp_strike")
    end_round(world)
    world.until(lambda: world.engine.console, 10)
    world.command("set_next_map", "c_late", map_id="mp_bog")
    assert world.ack("c_late") == ("rejected", "too_late")
    next_level(world)
    assert world.engine.levels_loaded == ["mp_crash", "mp_crash"]
    assert ("map_restart", (0,)) in world.engine.calls
    assert world.payloads("error") == ["map_change_failed"]
    assert world.ack("c_1") == ("rejected", "map_change_failed")
    status = world.status()
    assert (status["health"], status["detail"]) == ("degraded", "map_change_failed")
    world.wait_phase("GRACE")
    world.run(2.5)
    assert world.status()["health"] == "ok"


def test_counters_continue_over_a_map_change() -> None:
    world = World()
    world.hunt("Alice", "Bob")
    before = world.status()
    end_round(world)
    next_level(world)
    world.wait_phase("GRACE")
    after = world.status()
    assert after["boot"] == before["boot"]
    assert int(after["seq"]) > int(before["seq"])
    assert after["match"] == f"{after['boot']}-2"
    assert sorted(world.events) == list(range(1, len(world.events) + 1))
    assert world.payloads("host_ready") == ["-"]


@pytest.mark.parametrize(
    ("online", "private", "allow_private"),
    [
        ("1", "0", "0"),
        ("1", "0", "1"),
        ("1", "1", "0"),
        ("1", "1", "2"),
        ("1", "1", "invalid"),
        ("1", "2", "1"),
        ("2", "1", "1"),
    ],
)
def test_disallowed_online_match_leaves_stock_behaviour_alone(
    online: str, private: str, allow_private: str
) -> None:
    world = World(
        dvars={"onlinegame": online, "xblive_privatematch": private},
        allow_private_lobbies=allow_private,
    )
    (alice,) = world.join("Alice")
    world.run(60)
    assert world.bots() == []
    status = world.status()
    assert (status["health"], status["detail"], status["p"]) == ("paused", "online_blocked", [])
    assert "stubopenedmenu" in alice.fields
    assert world.engine.dvars.get("scr_war_timelimit") != "0"
    assert world.engine.dvars["g_teamname_axis"] == "OpFor"
    assert world.engine.dvars["onlinegame"] == online
    assert world.engine.dvars["xblive_privatematch"] == private
    world.command("set_next_map", map_id="mp_strike")
    assert world.status()["ack"] == []
    assert len([p for p in world.engine.prints if p.startswith("Myers4")]) == 1
    seq = int(status["seq"])
    world.run(5)
    assert int(world.status()["seq"]) > seq


def test_opted_in_private_match_runs_rounds_and_map_vote() -> None:
    world = World(
        dvars={"onlinegame": "1", "xblive_privatematch": "1"},
        allow_private_lobbies=1,
    )
    world.hunt("Alice", "Bob")
    assert world.status()["health"] == "ok"
    assert world.status()["humans"] == "2"
    assert len(world.bots()) == 0
    world.command("set_next_map", map_id="mp_strike")
    assert world.ack("c_1") == ("accepted", "-")
    end_round(world)
    next_level(world)
    assert world.ack("c_1") == ("applied", "-")
    assert world.status()["health"] == "ok"
    assert world.engine.dvars["onlinegame"] == "1"
    assert world.engine.dvars["xblive_privatematch"] == "1"


def test_opted_in_private_match_solo_bot() -> None:
    world = World(
        dvars={"onlinegame": "1", "xblive_privatematch": "1"},
        allow_private_lobbies=1,
    )
    world.hunt("Alice")
    assert world.status()["health"] == "ok"
    assert world.status()["humans"] == "1"
    assert world.status()["bots"] == "1"
    assert world.hunter().isbot


def test_private_match_guard_rejects_ranked_or_missing_rank_state() -> None:
    world = World(
        dvars={"onlinegame": "1", "xblive_privatematch": "1"},
        allow_private_lobbies=1,
    )
    main = "maps/mp/myers4/_main"
    assert world.engine.call(main, "matchAllowed")
    world.engine.level.fields["rankedmatch"] = 1
    assert not world.engine.call(main, "matchAllowed")
    del world.engine.level.fields["rankedmatch"]
    assert not world.engine.call(main, "matchAllowed")


def config(text: str) -> object:
    world = World(files={"config/myers4.cfg": text})
    return world.engine.level.m4.cfg


def test_config_defaults_when_the_file_is_empty() -> None:
    cfg = config("")
    assert cfg.round_seconds == 900 and cfg.grace_seconds == 30  # type: ignore[attr-defined]
    assert cfg.intermission_seconds == 10 and cfg.max_humans == 12  # type: ignore[attr-defined]
    assert cfg.bot_skill == 3 and cfg.status_interval == 2  # type: ignore[attr-defined]
    assert len(cfg.maps) == 16  # type: ignore[attr-defined]
    assert not cfg.allow_private_lobbies  # type: ignore[attr-defined]


def test_config_clamps_and_ignores_rubbish() -> None:
    cfg = config(
        "round_seconds=5\ngrace_seconds=999\nintermission_seconds=60\nbot_skill=40\n"
        "max_humans=abc\n status_interval = 4 \nsolo_role=hunter\nmaps=mp_bog,evil\nnonsense\n"
    )
    assert (cfg.round_seconds, cfg.grace_seconds) == (30, 120)  # type: ignore[attr-defined]
    assert (cfg.intermission_seconds, cfg.bot_skill) == (10, 7)  # type: ignore[attr-defined]
    assert (cfg.max_humans, cfg.status_interval) == (12, 4)  # type: ignore[attr-defined]
    assert cfg.solo_role == "survivor"  # type: ignore[attr-defined]
    assert [cfg.maps[0], len(cfg.maps)] == ["mp_bog", 1]  # type: ignore[attr-defined]


def test_oldschool_is_switched_on() -> None:
    world = World()
    assert world.engine.dvars["scr_oldschool"] == "1"
    assert world.engine.level.oldschool
    assert world.engine.dvars["jump_height"] == "64"


def test_no_file_handles_leak_over_many_status_writes() -> None:
    world = World(status_interval=1)
    world.hunt("Alice", "Bob")
    start = int(world.status()["seq"])
    world.command("set_next_map", map_id="mp_strike")
    world.run(210)
    assert int(world.status()["seq"]) - start >= 200
    assert world.engine.handles == {}


def test_agent_command_and_status_round_trip() -> None:
    """The real agent code writes the command and reads every status line back."""
    world = World()
    world.hunt("Alice", "Bob")
    status = world.status()
    world.files["io/cmd.txt"] = render_command(
        {
            "command_id": "c_7",
            "boot_id": status["boot"],
            "match_id": status["match"],
            "type": "set_next_map",
            "arguments": {"map_id": "mp_strike"},
        }
    ).decode()
    world.run(1.5)
    world.files["io/cmd.txt"] = render_none().decode()
    end_round(world)
    next_level(world)
    text = world.files[max(("io/status0.txt", "io/status1.txt"), key=lambda f: _seq(world, f))]
    parsed = agent_parse(text.encode())
    assert parsed is not None
    assert [(a.command_id, a.state) for a in parsed.acks] == [("c_7", "applied")]
    current = world.status()
    assert len(parsed.events) == len(current["ev"])


def _seq(world: World, name: str) -> int:
    parsed = parse_status(world.files[name])
    return int(parsed["seq"]) if parsed else -1
