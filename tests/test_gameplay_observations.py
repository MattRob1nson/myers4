"""The diagnostic channel is opt-in and reflects only actual script state."""
from stubs.harness import World
from visual.scenarios.guest_observation import parse_observation


def observed(world):
    parsed = [
        parse_observation(world.files[f"io/observe{slot}.txt"].encode())
        for slot in (0, 1)
        if f"io/observe{slot}.txt" in world.files
    ]
    return max((p for p in parsed if p is not None), key=lambda p: p.sequence)


def test_observation_disabled_by_default() -> None:
    world = World()
    world.hunt("Alice")
    world.run(2)
    assert not any(name.startswith("io/observe") for name in world.files)


def test_spawn_observation_is_real_and_read_only() -> None:
    world = World(observe_gameplay=1)
    world.hunt("Alice")
    player = world.player("Alice")
    player.current_weapon = "skorpion_mp"
    world.run(3)
    snap = observed(world)
    values = {p.name: p for p in snap.players}
    assert snap.match == world.status()["match"]
    assert snap.phase == "LAST_HUMAN"
    assert snap.sequence % 2 in (0, 1)
    assert values["Alice"].health == values["Alice"].max_health == 1
    assert values["Alice"].clip == player.weapons["skorpion_mp"].clip == 20
    bot = values["[BOT] Mike Myers"]
    assert bot.bot and bot.health == bot.max_health == 1
    assert bot.clip == bot.stock == 0
    assert world.player("Alice").health == 1
    assert world.bots()[0].health == 1


def test_combat_observation_reports_actual_gate_decision() -> None:
    world = World(observe_gameplay=1, status_interval=1)
    world.start("Alice", "Bob", "Cara")
    hunter = world.hunter()
    first, _ = world.humans()
    world.engine.damage(hunter, first, "MOD_RIFLE_BULLET", amount=100)
    world.run(1)
    snap = observed(world)
    hunter_obs = next(p for p in snap.players if p.name == hunter.name)
    assert hunter_obs.denied == 1
    assert hunter_obs.hit_decision == "denied"
    assert hunter_obs.hit_means == "MOD_RIFLE_BULLET"
    assert hunter_obs.hit_health == 1
    assert hunter_obs.hit_attacker == first.entnum
    world.wait_phase("HUNT")
    world.engine.damage(hunter, first, "MOD_RIFLE_BULLET", amount=100)
    world.run(1.1)
    hunter_obs = next(p for p in observed(world).players if p.name == hunter.name)
    assert hunter_obs.impacts == 1
    assert hunter_obs.hit_decision == "impact"
    assert hunter_obs.hit_health == hunter.health == 1
    assert hunter_obs.hit_amount == 100
    world.engine.damage(first, hunter, "MOD_MELEE", amount=135)
    world.run(0.5)
    victim = next(p for p in observed(world).players if p.name == first.name)
    assert victim.forwarded == 1
    assert victim.hit_means == "MOD_MELEE"
    assert victim.hit_decision == "forwarded"
    assert victim.health <= 0 and victim.hit_health == 1


def test_torn_observations_rejected() -> None:
    world = World(observe_gameplay=1)
    world.hunt("Alice")
    snap = observed(world)
    raw = world.files[f"io/observe{snap.sequence % 2}.txt"].encode()
    assert parse_observation(raw.replace(b"\n", b"\r\n")) == snap
    assert parse_observation(raw[: raw.rfind(b"end=")]) is None
    assert parse_observation(raw.replace(b"M4OBSERVE=1", b"M4OBSERVE=2")) is None
    assert parse_observation(raw.replace(b"seq=", b"bad=")) is None
