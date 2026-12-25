"""Link state and bounded relaunch, on a fake clock."""

from myers4_agent.watchdog import Decision, Watchdog


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


def make(enabled: bool = True) -> tuple[Watchdog, Clock]:
    clock = Clock()
    return Watchdog(90, enabled, clock), clock


def run(
    dog: Watchdog,
    clock: Clock,
    seconds: int,
    up: bool = True,
    running: bool = True,
    new: bool = False,
) -> list[tuple[float, Decision]]:
    seen = []
    for _ in range(seconds):
        clock.now += 1
        seen.append((clock.now, dog.observe(up, running, new)))
    return seen


def relaunches(seen: list[tuple[float, Decision]]) -> list[float]:
    return [when for when, decision in seen if decision.relaunch]


def events(seen: list[tuple[float, Decision]]) -> list[str]:
    return [code for _, decision in seen for code in decision.events]


def test_moving_sequence_is_healthy_and_mod_missing_is_not_stalled() -> None:
    dog, clock = make()
    assert run(dog, clock, 500, new=False)[-1][1].state == "mod_missing"
    seen = run(dog, clock, 500, new=True)  # an idle game with a moving sequence
    assert {d.state for _, d in seen} == {"ok"} and not events(seen)


def test_stall_after_limit_then_bounded_relaunch() -> None:
    dog, clock = make()
    run(dog, clock, 5, new=True)
    seen = run(dog, clock, 89)
    assert seen[-1][1].state == "ok"
    seen = run(dog, clock, 1000, running=True)
    assert seen[0][1].state == "game_stalled" and events(seen)[0] == "game_stalled"
    assert events(seen).count("relaunch_attempt") <= 3


def test_dashboard_backoff_gives_up_and_healthy_period_resets() -> None:
    dog, clock = make()
    run(dog, clock, 5, new=True)
    start = clock.now
    seen = run(dog, clock, 600, running=False)
    # the fault is confirmed on the second bad poll (debounce)
    assert relaunches(seen) == [start + 32, start + 92, start + 212]
    assert events(seen).count("relaunch_gave_up") == 1
    assert dog.manual_relaunch() == "relaunch_limit"
    run(dog, clock, 601, new=True)
    assert dog.manual_relaunch() == ""
    assert dog.manual_relaunch() == "relaunch_backoff"


def test_single_glitch_is_debounced() -> None:
    dog, clock = make()
    run(dog, clock, 5, new=True)
    assert run(dog, clock, 1, up=False)[0][1].state == "ok"
    assert run(dog, clock, 1, new=True)[0][1].state == "ok"
    assert run(dog, clock, 2, up=False)[-1][1].state == "host_offline"
    assert run(dog, clock, 1)[0][1].state == "ok"  # fresh stall window after an outage


def test_never_relaunch_unseen_title_offline_or_disabled() -> None:
    dog, clock = make()
    assert not relaunches(run(dog, clock, 600, running=False))  # CoD4 never seen healthy
    assert not relaunches(run(dog, clock, 600, up=False))
    off, other = make(enabled=False)
    run(off, other, 5, new=True)
    assert not relaunches(run(off, other, 600))
    assert off.state == "game_stalled" and off.manual_relaunch() == "relaunch_disabled"
