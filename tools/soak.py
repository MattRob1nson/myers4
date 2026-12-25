"""Random play against the real game scripts in the simulated engine.

    PYTHONPATH=tools:tests python tools/soak.py [simulated_hours] [seed]

Checks the rules that must always hold. It is a script test, not the 72-hour console run (A14).
"""

import random
import sys
from collections import Counter

from stubs.harness import World

NAMES = [f"P{i}" for i in range(8)]
MEANS = ("MOD_MELEE", "MOD_MELEE", "MOD_MELEE", "MOD_PISTOL_BULLET", "MOD_FALLING", "MOD_SUICIDE")


def act(world: World, rng: random.Random) -> None:
    here = [p for p in world.engine.players if p is not world.host and not p.isbot]
    choice = rng.random()
    absent = [n for n in NAMES if n not in {p.name for p in here}]
    if choice < 0.25 and absent:
        world.engine.connect(rng.choice(absent))
    elif choice < 0.42 and here:
        world.engine.disconnect(rng.choice(here))
    elif choice < 0.45:
        for player in here:
            world.engine.disconnect(player)
    elif choice < 0.8:
        playing = [p for p in world.engine.players if p.sessionstate == "playing"]
        if playing:
            attacker = rng.choice([*playing, None])
            world.engine.damage(rng.choice(playing), attacker, rng.choice(MEANS))
    elif choice < 0.85 and world.bots():
        world.engine.disconnect(rng.choice(world.bots()))
    elif choice < 0.95:
        kind = rng.choice(("set_next_map", "restart_round", "nonsense"))
        map_id = rng.choice(("mp_strike", "mp_bog", "mp_nowhere"))
        world.command(kind, f"c_{rng.randrange(10**9)}", map_id=map_id)


def check(world: World) -> None:
    hunters = [p for p in world.engine.players if p.fields.get("m4_role") == "hunter"]
    if world.phase in ("GRACE", "HUNT", "LAST_HUMAN"):
        assert len(hunters) <= 1, hunters
    assert len(world.bots()) <= 1
    assert world.host not in hunters and world.host.sessionstate != "playing"


def main() -> None:
    hours = float(sys.argv[1]) if len(sys.argv) > 1 else 1.0
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    rng = random.Random(seed)  # noqa: S311
    world = World(round_seconds=90, intermission_seconds=3)
    elapsed = 0.0
    while elapsed < hours * 3600:
        pause = rng.choice((0.05, 0.5, 2, 5, 15))
        world.run(pause)
        elapsed += pause
        check(world)
        act(world, rng)
    ends = Counter(world.results())
    starts = len(world.payloads("round_start"))
    assert 0 <= starts - sum(ends.values()) <= 1, (starts, ends)
    assert not any(p.name == "" for p in world.engine.players)
    # The game must still be playable afterwards.
    if not [p for p in world.engine.players if p is not world.host and not p.isbot]:
        world.engine.connect("Last")
    world.until(lambda: world.phase in ("HUNT", "LAST_HUMAN"), 300)
    print(f"seed {seed}: {hours} simulated hours, {starts} rounds")
    for (outcome, reason), count in ends.most_common():
        print(f"  {outcome}/{reason}: {count}")
    print(f"  dvars {len(world.engine.dvars)}, hud elements {len(world.engine.hudelems)}")


if __name__ == "__main__":
    main()
