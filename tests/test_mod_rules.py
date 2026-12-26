import json

import pytest
from gscvm.engine import Engine
from gscvm.vm import GArray
from stubs.harness import MOD, REPO, STUBS

FIXTURES = json.loads((REPO / "shared" / "fixtures" / "rules.json").read_text())
MAPS = [m["id"] for m in json.loads((REPO / "shared" / "maps.json").read_text())["maps"]]
RULES = "maps/mp/myers4/_rules"


def call(func: str, *args: object) -> object:
    return Engine([MOD, STUBS]).call(RULES, func, *args)


@pytest.mark.parametrize("case", FIXTURES["damage"], ids=lambda c: c["name"])
def test_damage(case: dict[str, object]) -> None:
    allowed = call("damageAllowed", case["phase"], case["attacker"], case["victim"], case["means"])
    assert bool(allowed) is case["allow"]


@pytest.mark.parametrize(
    ("phase", "attacker", "victim", "means", "allowed"),
    [
        ("HUNT", "human", "hunter", "MOD_RIFLE_BULLET", True),
        ("HUNT", "hunter", "human", "MOD_PISTOL_BULLET", True),
        ("LAST_HUMAN", "human", "hunter", "MOD_HEAD_SHOT", True),
        ("LAST_HUMAN", "human", "hunter", "MOD_IMPACT", True),
        ("HUNT", "human", "hunter", "MOD_MELEE", True),
        ("LAST_HUMAN", "human", "hunter", "MOD_MELEE", False),
        ("LAST_HUMAN", "hunter", "human", "MOD_MELEE", False),
        ("GRACE", "human", "hunter", "MOD_GRENADE_SPLASH", False),
        ("IDLE", "hunter", "human", "MOD_RIFLE_BULLET", False),
        ("ENDING", "human", "hunter", "MOD_RIFLE_BULLET", False),
        ("HUNT", "human", "human", "MOD_GRENADE_SPLASH", False),
        ("HUNT", "self", "hunter", "MOD_GRENADE_SPLASH", False),
        ("HUNT", "none", "hunter", "MOD_FALLING", False),
        ("HUNT", "spectator", "hunter", "MOD_PISTOL_BULLET", False),
        ("HUNT", "eliminated", "hunter", "MOD_PROJECTILE", False),
    ],
)
def test_nonlethal_impact(phase: str, attacker: str, victim: str, means: str, allowed: bool) -> None:
    assert bool(call("impactAllowed", phase, attacker, victim, means)) is allowed
    if allowed:
        assert not call("damageAllowed", phase, attacker, victim, means)


@pytest.mark.parametrize("case", FIXTURES["evaluate"], ids=lambda c: c["name"])
def test_evaluate(case: dict[str, object]) -> None:
    result = call(
        "evaluateRound",
        case["phase"],
        case["humans_alive"],
        case["hunter_state"],
        int(bool(case["time_up"])),
    )
    assert (result[0], result[1]) == (case["outcome"], case["reason"])  # type: ignore[index]


def test_built_in_pool_matches_shared_maps() -> None:
    pool = Engine([MOD, STUBS]).call("maps/mp/myers4/_config", "allMaps")
    assert [pool[i] for i in range(len(pool))] == MAPS


def strings(*values: str) -> object:
    return GArray(enumerate(values))


@pytest.mark.parametrize(
    ("recent", "expected"),
    [((), 0), (("A",), 1), (("B", "A"), 2), (("A", "B", "C"), 0), (("C", "A", "B", "C"), 0)],
)
def test_pick_hunter(recent: tuple[str, ...], expected: int) -> None:
    assert call("pickHunter", strings("A", "B", "C"), strings(*recent)) == expected


@pytest.mark.parametrize(
    ("pool", "current", "recent", "expected"),
    [
        (MAPS, "mp_crash", ["mp_crash"], "mp_crossfire"),
        (MAPS, "mp_crash", ["mp_crossfire", "mp_crash"], "mp_backlot"),
        (MAPS, "mp_shipment", ["mp_shipment"], "mp_crash"),
        (["mp_bog", "mp_farm"], "mp_crash", ["mp_crash"], "mp_bog"),
        (["mp_bog"], "mp_bog", ["mp_bog"], "mp_crash"),
    ],
)
def test_fallback_map(pool: list[str], current: str, recent: list[str], expected: str) -> None:
    args = (strings(*MAPS), strings(*pool), current, strings(*recent), "mp_crash")
    assert call("fallbackMap", *args) == expected
