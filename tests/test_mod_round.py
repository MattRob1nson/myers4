from stubs.harness import World

BOT = "[BOT] Mike Myers"


def test_idle_with_only_the_host() -> None:
    world = World()
    world.run(30)
    assert world.phase == "IDLE"
    assert world.bots() == []
    assert world.engine.game_end_time == 0
    status = world.status()
    assert (status["match"], status["left"], status["humans"], status["p"]) == ("-", "0", "0", [])
    assert world.host.sessionstate == "spectator"


def test_solo_round_keeps_survivor_ammo_and_exactly_one_knife_only_bot() -> None:
    world = World()
    world.start("Alice")
    world.run(10)
    assert [b.name for b in world.bots()] == [BOT]
    bot, alice = world.bots()[0], world.player("Alice")
    assert world.hunter() is bot
    assert world.humans() == [alice]
    assert list(bot.weapons) == ["beretta_mp"]
    assert (bot.weapons["beretta_mp"].clip, bot.weapons["beretta_mp"].stock) == (0, 0)
    assert alice.weapons["skorpion_mp"].clip == 20
    assert alice.weapons["skorpion_mp"].stock == 40
    assert alice.weapons["frag_grenade_mp"].clip == 2
    assert world.engine.dvars["g_teamname_axis"] == "Mike Myers"
    assert alice.client_dvars["g_teamname_allies"] == "Humans"


def test_hunter_is_frozen_in_grace_and_damage_is_denied() -> None:
    world = World()
    world.start("Alice")
    bot, alice = world.bots()[0], world.player("Alice")
    world.run(1)
    assert bot.controls_frozen and bot.bot.isfrozen
    assert not alice.controls_frozen
    world.knife(alice, bot)
    world.knife(bot, alice)
    world.engine.damage(alice, None, "MOD_FALLING")
    world.run(0.5)
    assert (alice.health, bot.health) == (1, 1)
    world.wait_phase("LAST_HUMAN")
    world.run(0.5)
    assert not bot.controls_frozen and not bot.bot.isfrozen


def test_gun_and_grenade_hits_slow_both_roles_without_damage() -> None:
    world = World()
    world.hunt("Alice", "Bob", "Cara")
    hunter = world.hunter()
    victim = world.humans()[0]
    for means in ("MOD_PISTOL_BULLET", "MOD_RIFLE_BULLET", "MOD_HEAD_SHOT",
                  "MOD_GRENADE", "MOD_GRENADE_SPLASH", "MOD_PROJECTILE",
                  "MOD_PROJECTILE_SPLASH", "MOD_EXPLOSIVE", "MOD_IMPACT"):
        world.engine.damage(victim, hunter, means, amount=100000)
        world.engine.damage(hunter, victim, means, amount=100000)
        world.run(0.1)
        assert victim.health == 1 and hunter.health == 1
        assert victim.move_speed_scale == hunter.move_speed_scale == 0.7
    world.run(1)
    assert victim.move_speed_scale == hunter.move_speed_scale == 1.0
    assert world.phase == "HUNT"
    assert world.results() == []


def test_player_controlled_hunter_keeps_ammo_and_pickups() -> None:
    from gscvm.engine import Weapon

    world = World()
    world.hunt("Alice", "Bob", "Cara")
    for player in (world.hunter(), *world.humans()):
        assert player.weapons["skorpion_mp"].clip == 20
        assert player.weapons["frag_grenade_mp"].clip == 2
        player.weapons["m249saw_mp"] = Weapon(clip=30, stock=60)
        player.weapons["skorpion_mp"].clip -= 1
    world.run(2)
    for player in (world.hunter(), *world.humans()):
        assert player.weapons["skorpion_mp"].clip == 19
        assert player.weapons["m249saw_mp"].clip == 30
        assert player.weapons["m249saw_mp"].stock == 60


def test_solo_bot_can_be_slowed_by_survivor_without_losing_health() -> None:
    world = World()
    world.hunt("Alice")
    bot, human = world.bots()[0], world.player("Alice")
    world.engine.damage(bot, human, "MOD_RIFLE_BULLET", amount=100000)
    world.run(0.1)
    assert bot.move_speed_scale == 0.7
    assert bot.health == 1
    assert bot.weapons["beretta_mp"].clip == 0
    world.run(1)
    assert bot.move_speed_scale == 1.0
    assert bot.health == 1
    assert world.phase == "LAST_HUMAN"



def test_impact_refreshes_but_never_stacks_slow() -> None:
    world = World()
    world.hunt("Alice", "Bob", "Cara")
    target, attacker = world.hunter(), world.humans()[0]
    world.engine.damage(target, attacker, "MOD_RIFLE_BULLET")
    world.run(0.5)
    assert target.move_speed_scale == 0.7
    world.engine.damage(target, attacker, "MOD_RIFLE_BULLET")
    world.run(0.5)
    assert target.move_speed_scale == 0.7
    world.run(0.4)
    assert target.move_speed_scale == 1.0
    assert target.health == 1


def test_grace_friendly_fire_spectators_and_world_do_not_slow() -> None:
    world = World()
    world.start("Alice", "Bob", "Cara")
    hunter, (first, second) = world.hunter(), world.humans()
    world.engine.damage(hunter, first, "MOD_RIFLE_BULLET")
    world.engine.damage(first, hunter, "MOD_GRENADE_SPLASH")
    world.run(0.1)
    assert hunter.move_speed_scale == first.move_speed_scale == 1.0
    assert hunter.controls_frozen
    world.wait_phase("HUNT")
    world.engine.damage(first, second, "MOD_RIFLE_BULLET")
    world.engine.damage(first, world.host, "MOD_PISTOL_BULLET")
    world.engine.damage(hunter, None, "MOD_FALLING")
    world.engine.damage(hunter, hunter, "MOD_GRENADE_SPLASH")
    world.run(0.1)
    assert first.move_speed_scale == hunter.move_speed_scale == 1.0
    assert first.health == hunter.health == 1


def test_last_human_cannot_kill_hunter_with_gun_grenade_or_impact() -> None:
    world = World()
    world.hunt("Alice", "Bob")
    hunter, human = world.hunter(), world.humans()[0]
    assert world.phase == "LAST_HUMAN"
    for means in ("MOD_RIFLE_BULLET", "MOD_HEAD_SHOT", "MOD_GRENADE_SPLASH", "MOD_IMPACT"):
        world.engine.damage(hunter, human, means, amount=100000)
        world.run(0.1)
        assert hunter.health == 1 and hunter.move_speed_scale == 0.7
        assert world.results() == []
    world.knife(hunter, human)
    world.run(0.5)
    assert world.results() == [("humans_win", "hunter_knifed")]
    assert hunter.move_speed_scale == 1.0


def test_non_oldschool_impact_restores_stock_assault_speed() -> None:
    world = World(oldschool=0)
    world.hunt("Alice", "Bob")
    hunter, human = world.hunter(), world.humans()[0]
    assert human.move_speed_scale == 0.95
    assert human.weapons["m16_mp"].clip == 20
    world.engine.damage(human, hunter, "MOD_RIFLE_BULLET")
    world.run(0.1)
    assert abs(human.move_speed_scale - 0.665) < 0.0001
    world.run(1)
    assert human.move_speed_scale == 0.95
    assert human.health == 1


def test_impact_does_not_reset_existing_environmental_health_loss() -> None:
    world = World()
    world.hunt("Alice", "Bob", "Cara")
    hunter, human = world.hunter(), world.humans()[0]
    # Inject a partially damaged higher-health fixture to verify that the
    # impact handler does not heal or reset health as a side effect.
    human.maxhealth = 100
    human.health = 100
    world.engine.damage(human, None, "MOD_FALLING", amount=20)
    world.run(0.1)
    assert human.health == 80
    world.engine.damage(human, hunter, "MOD_RIFLE_BULLET", amount=100000)
    world.run(0.1)
    assert human.health == 80 and human.move_speed_scale == 0.7


def test_minuscule_health_overrides_stock_spawn_and_one_damage_knife_is_lethal() -> None:
    for oldschool in (0, 1):
        for names in (("Alice",), ("Alice", "Bob", "Cara")):
            world = World(
                oldschool=oldschool,
                dvars={"scr_oldschool": str(oldschool), "scr_player_maxhealth": "200"},
            )
            world.hunt(*names)
            hunter = world.hunter()
            assert world.engine.dvars["scr_player_maxhealth"] == "1"
            for player in (hunter, *world.humans()):
                assert player.health == player.maxhealth == 1
            # A one-damage melee kills a survivor, even under Old School.
            if len(names) > 1:
                victim = world.humans()[0]
                world.engine.damage(victim, hunter, "MOD_MELEE", amount=1)
                world.run(4)
                assert victim.health == 0
                assert world.phase == "LAST_HUMAN"
            survivor = world.humans()[0]
            # The last survivor still cannot kill the hunter with firearms.
            world.engine.damage(hunter, survivor, "MOD_RIFLE_BULLET", amount=100000)
            world.run(0.1)
            assert hunter.health == 1
            world.engine.damage(hunter, survivor, "MOD_MELEE", amount=1)
            world.run(1)
            assert world.results() == [("humans_win", "hunter_knifed")]


def test_minuscule_health_applies_after_private_restart() -> None:
    world = World(
        dvars={"onlinegame": "1", "xblive_privatematch": "1", "scr_player_maxhealth": "200"},
        allow_private_lobbies=1,
        map_rotation="restart",
    )
    world.hunt("Alice", "Bob")
    world.knife(world.hunter(), world.humans()[0])
    world.run(1)
    world.until(lambda: len(world.engine.levels_loaded) == 2)
    assert ("map_restart", (1,)) in world.engine.calls
    world.wait_phase("GRACE")
    world.run(0.5)
    for player in (world.hunter(), *world.humans()):
        assert player.health == player.maxhealth == 1


def test_solo_human_wins_by_knifing_the_hunter() -> None:
    world = World()
    world.hunt("Alice")
    assert world.phase == "LAST_HUMAN"
    world.knife(world.bots()[0], world.player("Alice"))
    world.run(1)
    assert world.results() == [("humans_win", "hunter_knifed")]


def test_solo_human_wins_when_time_runs_out() -> None:
    world = World(round_seconds=40)
    world.hunt("Alice")
    world.until(lambda: world.results(), 60)
    assert world.results() == [("humans_win", "time_expired")]


def test_solo_human_loses_when_knifed() -> None:
    world = World()
    world.hunt("Alice")
    world.knife(world.player("Alice"), world.bots()[0])
    world.run(1)
    assert world.results() == [("hunter_win", "humans_eliminated")]
    assert world.payloads("round_end")[0].startswith("hunter_win,humans_eliminated,")


def test_two_humans_use_no_bot() -> None:
    world = World()
    world.start("Alice", "Bob")
    assert world.bots() == []
    assert world.hunter().name == "Alice"
    assert [p.name for p in world.humans()] == ["Bob"]
    assert world.payloads("round_start") == ["mp_crash,2,0"]


def test_elimination_spectates_and_last_human_can_knife_back() -> None:
    world = World()
    world.hunt("Alice", "Bob", "Cara")
    hunter = world.hunter()
    first, second = world.humans()
    world.knife(hunter, second)  # not yet the last human
    world.run(0.5)
    assert hunter.health == 1
    assert hunter.move_speed_scale == 0.7
    world.knife(first, hunter)
    world.run(4)
    assert world.phase == "LAST_HUMAN"
    assert (first.fields["m4_role"], first.sessionstate) == ("eliminated", "spectator")
    world.knife(hunter, second)
    world.run(1)
    assert world.results() == [("humans_win", "hunter_knifed")]


def test_environment_deaths() -> None:
    world = World()
    world.hunt("Alice", "Bob", "Cara")
    hunter = world.hunter()
    first = world.humans()[0]
    world.engine.damage(hunter, None, "MOD_FALLING")
    world.engine.damage(first, None, "MOD_TRIGGER_HURT")
    world.run(1)
    assert hunter.health == 1
    assert first.fields["m4_role"] == "eliminated"
    assert world.phase == "LAST_HUMAN"


def test_hunter_dying_another_way_aborts_and_restarts_the_same_map() -> None:
    world = World()
    world.hunt("Alice", "Bob")
    world.engine.kill(world.hunter(), None, "MOD_SUICIDE")
    world.run(1)
    assert world.results() == [("aborted", "hunter_lost")]
    world.until(lambda: len(world.engine.levels_loaded) == 2)
    assert world.engine.levels_loaded == ["mp_crash", "mp_crash"]
    assert ("map_restart", (1,)) in world.engine.calls
    assert world.engine.console == []


def test_both_die_in_the_same_frame_is_a_draw() -> None:
    world = World()
    world.hunt("Alice")
    bot, alice = world.bots()[0], world.player("Alice")
    world.knife(bot, alice)
    world.knife(alice, bot)
    world.run(1)
    assert world.results() == [("draw", "both_eliminated")]


def test_hunter_leaving_aborts() -> None:
    world = World()
    world.hunt("Alice", "Bob", "Cara")
    world.engine.disconnect(world.hunter())
    world.run(1)
    assert world.results() == [("aborted", "hunter_left")]
    assert world.payloads("player_leave") == ["Alice"]


def test_solo_bot_disappearing_aborts() -> None:
    world = World()
    world.hunt("Alice")
    world.engine.disconnect(world.bots()[0])
    world.run(1)
    assert world.results() == [("aborted", "bot_failed")]


def test_no_humans_left_goes_idle_without_a_map_change() -> None:
    world = World()
    world.hunt("Alice")
    world.engine.disconnect(world.player("Alice"))
    world.run(20)
    assert world.results() == [("aborted", "no_humans")]
    assert world.phase == "IDLE"
    assert world.bots() == []
    assert world.engine.levels_loaded == ["mp_crash"]
    assert world.engine.console == []
    world.start("Bob")
    assert world.status()["match"].endswith("-2")


def test_late_joiner_spectates() -> None:
    world = World()
    world.hunt("Alice", "Bob")
    (late,) = world.join("Late")
    world.run(2)
    assert (late.fields["m4_role"], late.sessionstate) == ("spectator", "spectator")
    assert "stubopenedmenu" not in late.fields
    assert late.m4_hud.text == "You will join the next round"
    assert world.status()["humans"] == "3"


def test_second_human_joining_a_solo_round_removes_the_bot_next_round() -> None:
    world = World()
    world.hunt("Alice")
    world.join("Bob")
    world.run(2)
    assert len(world.bots()) == 1
    world.knife(world.player("Alice"), world.bots()[0])
    world.until(lambda: len(world.engine.levels_loaded) == 2)
    world.wait_phase("GRACE")
    assert world.bots() == []
    assert world.payloads("round_start")[-1] == "mp_crossfire,2,0"


def test_host_is_never_assigned_or_counted() -> None:
    world = World()
    world.start("Alice", "Bob")
    assert world.host.fields["m4_role"] == "spectator"
    assert world.host.sessionstate == "spectator"
    status = world.status()
    assert status["humans"] == "2"
    assert "Host" not in [p[3] for p in status["p"]]
    assert "Host" not in world.payloads("player_join")


def test_roster_is_capped_by_join_order() -> None:
    world = World(max_humans=2)
    world.start("Alice", "Bob", "Cara")
    assert world.player("Cara").fields["m4_role"] == "spectator"


def test_menu_gates() -> None:
    world = World()
    world.hunt("Alice", "Bob")
    (late,) = world.join("Late")
    world.run(1)
    level = world.engine.level
    for gate in ("autoassign", "allies", "axis", "spectator", "class"):
        world.engine.vm.spawn(level.fields[gate], late, ["x"])
    world.engine.vm.spawn(level.fields["axis"], world.player("Bob"), [])
    world.run(0.5)
    assert late.messages.count("You will join the next round") == 5
    assert late.sessionstate == "spectator"
    assert world.player("Bob").sessionteam == "allies"
    assert world.player("Bob").messages == []
    assert "stubstockmenu" not in late.fields


def test_hud_text() -> None:
    world = World()
    world.start("Alice", "Bob")
    texts = [e.text for e in world.engine.hudelems]
    for wanted in ("Myers4", "You are Mike Myers", "You are a Human", "Mike Myers is released in"):
        assert wanted in texts
    assert any(e.timer == 5 for e in world.engine.hudelems)
    world.wait_phase("LAST_HUMAN")
    world.knife(world.humans()[0], world.hunter())
    world.run(1)
    assert "Mike Myers wins" in [e.text for e in world.engine.hudelems]


def test_round_end_exactly_once_and_stock_never_ends_the_match() -> None:
    world = World()
    world.hunt("Alice", "Bob", "Cara")
    hunter = world.hunter()
    for victim in world.humans():
        world.knife(victim, hunter)
    world.run(20)
    assert world.results() == [("hunter_win", "humans_eliminated")]
    assert "stub_match_ended" not in world.engine.dvars


def test_fallback_map_when_there_is_no_vote() -> None:
    world = World()
    world.hunt("Alice", "Bob")
    world.knife(world.humans()[0], world.hunter())
    world.until(lambda: len(world.engine.levels_loaded) == 2)
    assert world.engine.console == ["map mp_crossfire"]
    world.wait_phase("GRACE")
    assert world.status()["map"] == "mp_crossfire"


def test_hunter_rotates_over_rounds() -> None:
    world = World()
    hunters = []
    world.join("Alice", "Bob", "Cara")
    for _ in range(5):
        world.wait_phase("HUNT")
        world.run(0.5)
        hunter = world.hunter()
        hunters.append(hunter.name)
        for victim in world.humans():
            world.knife(victim, hunter)
        world.wait_phase("IDLE")
    assert hunters == ["Alice", "Bob", "Cara", "Alice", "Bob"]
    assert len(world.payloads("round_end")) == 5


def test_full_length_round_expires_at_900_seconds() -> None:
    world = World(round_seconds=900)
    world.start("Alice", "Bob")
    assert world.status()["left"] in ("900", "899", "898")
    end = world.engine.game_end_time
    world.until(lambda: world.results(), 910)
    assert world.results() == [("humans_win", "time_expired")]
    duration = int(world.payloads("round_end")[0].split(",")[2])
    assert duration == 900
    assert abs(world.engine.time_ms - end) < 1000


def test_bot_unavailable_is_reported_and_retried() -> None:
    world = World()
    world.engine.addtestclient_fails = True
    world.join("Alice")
    world.until(lambda: world.status()["detail"] == "bot_unavailable", 45)
    assert world.status()["health"] == "degraded"
    assert world.phase == "IDLE"
    world.engine.addtestclient_fails = False
    world.wait_phase("GRACE", 60)
    assert (world.status()["health"], len(world.bots())) == ("ok", 1)


def test_second_human_ends_the_bot_wait_at_once() -> None:
    world = World()
    world.engine.addtestclient_fails = True
    world.join("Alice")
    world.until(lambda: world.status()["detail"] == "bot_unavailable", 45)
    world.join("Bob")
    world.wait_phase("GRACE", 8)
    assert world.status()["detail"] == "-"


def test_stuck_hunter_bot_is_moved_away_from_humans() -> None:
    world = World()
    world.hunt("Alice")
    bot = world.bots()[0]
    world.run(40)
    assert tuple(bot.origin) == (5000, 0, 0)


def test_private_match_clears_postgame_before_next_map(monkeypatch) -> None:
    world = World(
        dvars={"onlinegame": "1", "xblive_privatematch": "1"},
        allow_private_lobbies=1,
        mapname="mp_backlot",
        maps="mp_backlot,mp_crash",
    )
    world.hunt("Alice", "Bob")
    world.engine.dvars["sv_maprotation"] = "map mp_bog"
    world.engine.dvars["sv_maprotationcurrent"] = "map mp_vacant"
    observed = []
    original_map = world.engine.script_map

    def observe(target: str, preserve: int) -> None:
        observed.append((target, preserve, world.engine.vm.game["state"],
                         world.engine.dvars["sv_maprotation"],
                         world.engine.dvars["sv_maprotationcurrent"]))
        original_map(target, preserve)

    monkeypatch.setattr(world.engine, "script_map", observe)
    world.knife(world.humans()[0], world.hunter())
    world.until(lambda: len(world.engine.levels_loaded) == 2)
    assert observed == [("mp_crash", 1, "playing", "map mp_bog", "map mp_vacant")]
    assert world.engine.console == []
    assert world.engine.dvars["sv_maprotation"] == "map mp_bog"
    assert world.engine.dvars["sv_maprotationcurrent"] == "map mp_vacant"
    assert world.engine.dvars.get("m4_engine_rotation_pending", "0") == "0"
    assert world.engine.dvars["onlinegame"] == "1"
    assert world.engine.dvars["xblive_privatematch"] == "1"
    assert world.engine.levels_loaded == ["mp_backlot", "mp_crash"]
    world.wait_phase("GRACE")
    assert world.status()["map"] == "mp_crash"


def test_private_match_can_restart_same_map_without_map_command() -> None:
    world = World(
        dvars={"onlinegame": "1", "xblive_privatematch": "1"},
        allow_private_lobbies=1,
        mapname="mp_backlot",
        map_rotation="restart",
    )
    world.hunt("Alice", "Bob")
    before = world.status()["boot"]
    world.command("set_next_map", map_id="mp_crash")
    assert world.ack("c_1") == ("rejected", "rotation_disabled")
    world.knife(world.humans()[0], world.hunter())
    world.until(lambda: len(world.engine.levels_loaded) == 2)
    assert world.engine.levels_loaded == ["mp_backlot", "mp_backlot"]
    assert world.engine.console == []
    assert ("map_restart", (1,)) in world.engine.calls
    world.wait_phase("GRACE")
    assert world.status()["boot"] == before
    assert world.status()["map"] == "mp_backlot"
    assert world.status()["next"] == "-"


def test_private_solo_restart_creates_one_fresh_bot() -> None:
    world = World(
        dvars={"onlinegame": "1", "xblive_privatematch": "1"},
        allow_private_lobbies=1,
        map_rotation="restart",
    )
    world.hunt("Alice")
    old = world.bots()[0]
    world.knife(old, world.player("Alice"))
    world.until(lambda: len(world.engine.levels_loaded) == 2)
    world.wait_phase("GRACE")
    assert len(world.bots()) == 1 and world.bots()[0] is not old
    assert world.engine.console == []

def test_private_native_rotation_no_handoff_falls_back_to_verified_restart() -> None:
    world = World(
        dvars={"onlinegame": "1", "xblive_privatematch": "1",
               "sv_maprotation": "map mp_bog", "sv_maprotationcurrent": "map mp_vacant"},
        allow_private_lobbies=1, mapname="mp_backlot", maps="mp_backlot,mp_crash",
    )
    world.hunt("Alice", "Bob")
    world.command("set_next_map", map_id="mp_crash")
    world.engine.map_change_fails = True
    world.knife(world.humans()[0], world.hunter())
    world.until(lambda: len(world.engine.levels_loaded) == 2)
    assert world.engine.console == []
    assert ("map", ("mp_crash", 1)) in world.engine.calls
    assert world.engine.levels_loaded == ["mp_backlot", "mp_backlot"]
    assert ("map_restart", (1,)) in world.engine.calls
    assert world.ack("c_1") == ("rejected", "map_change_failed")
    assert world.engine.dvars["sv_maprotation"] == "map mp_bog"
    assert world.engine.dvars["sv_maprotationcurrent"] == "map mp_vacant"
    assert world.engine.dvars.get("m4_engine_rotation_pending", "0") == "0"
    world.wait_phase("GRACE")


def test_offline_can_exercise_native_rotation_without_private_flags() -> None:
    world = World(map_rotation="engine", mapname="mp_backlot", maps="mp_backlot,mp_crash")
    world.hunt("Alice", "Bob")
    world.knife(world.humans()[0], world.hunter())
    world.until(lambda: len(world.engine.levels_loaded) == 2)
    assert world.engine.console == []
    assert ("map", ("mp_crash", 1)) in world.engine.calls
    assert world.engine.levels_loaded == ["mp_backlot", "mp_crash"]
    assert world.engine.dvars.get("onlinegame", "0") == "0"
