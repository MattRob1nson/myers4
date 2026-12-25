from pathlib import Path

import pytest
from myers4_service import voting
from test_service_support import POOL, Rig, ack, snapshot


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path / "db.sqlite3")


def poll(rig: Rig) -> dict:
    return rig.rows("polls")[0]


def test_candidates_exclude_current_and_recent() -> None:
    order = POOL.ids
    got = voting.choose_candidates(order, "mp_crash", ["mp_crossfire"], {"mp_backlot": 1.0}, 3)
    assert got == ["mp_strike", "mp_overgrown", "mp_citystreets"]
    # Too few fresh maps: recent ones come back, least recently played first.
    small = order[:4]
    got = voting.choose_candidates(
        small, small[0], small[1:], {small[1]: 3, small[2]: 1, small[3]: 2}, 3
    )
    assert got == [small[2], small[3], small[1]]


def test_tally() -> None:
    order = POOL.ids
    cands = ["mp_crash", "mp_strike", "mp_vacant"]
    assert (
        voting.tally(cands, ["mp_vacant", "mp_vacant", "mp_strike"], order, {}, "x") == "mp_vacant"
    )
    played = {"mp_crash": 2.0, "mp_strike": 1.0}
    assert voting.tally(cands, ["mp_crash", "mp_strike"], order, played, "x") == "mp_strike"
    assert voting.tally(cands, [], order, played, "x") == "mp_vacant"
    assert voting.tally([], [], order, {}, "mp_crash") == "mp_crash"


def test_vote_lifecycle_and_duplicates(rig: Rig) -> None:
    start = rig.event("round_start", map_id="mp_crash", human_count=2, bot_count=0)
    rig.sync(rig.snap(), [start])
    rig.sync(rig.snap(), [start])
    assert len(rig.rows("polls")) == 1 and len(rig.rows("events")) == 1
    pick = rig.core.status_view().poll.candidates[1]
    assert rig.core.cast_vote(1, "b48213377-1", "mp_crash") == "bad_map"
    assert rig.core.cast_vote(1, "b48213377-1", pick) == "ok"
    assert rig.core.cast_vote(1, "b48213377-1", pick) == "changed"

    out = rig.sync(rig.snap(seconds_remaining=30))
    (command,) = out["commands"]
    assert command["arguments"] == {"map_id": pick}
    assert command["match_id"] == "b48213377-1"
    assert rig.core.cast_vote(2, "b48213377-1", pick) == "closed"
    # Closing again through ENDING and round_end creates nothing new.
    out = rig.sync(rig.snap(phase="ENDING", seconds_remaining=0), [rig.end()])
    assert [c["command_id"] for c in out["commands"]] == [command["command_id"]]
    assert len(rig.rows("commands")) == 1


def test_acks_never_go_backwards_and_stop_resends(rig: Rig) -> None:
    rig.sync(rig.snap())
    cid = rig.sync(rig.snap(seconds_remaining=10))["commands"][0]["command_id"]
    out = rig.sync(acks=[ack(cid, "accepted")])
    assert out["commands"] == []
    assert out["accepted_acks"] == [{"command_id": cid, "state": "accepted"}]
    rig.sync(acks=[ack(cid, "applied")])
    rig.sync(acks=[ack(cid, "accepted"), ack(cid, "rejected", "late"), ack("unknown", "applied")])
    assert rig.rows("commands")[0]["state"] == "applied"


def test_expiry_and_late_ack(rig: Rig) -> None:
    rig.sync(rig.snap())
    cid = rig.sync(rig.snap(seconds_remaining=20))["commands"][0]["command_id"]
    rig.clock.now += 79
    assert rig.sync()["commands"]
    rig.clock.now += 2
    assert rig.sync()["commands"] == []
    rig.sync(acks=[ack(cid, "applied")])
    assert rig.rows("commands")[0]["state"] == "expired"


def test_out_of_order_snapshot_ignored(rig: Rig) -> None:
    rig.sync(snapshot(10, seconds_remaining=500))
    rig.sync(snapshot(9, seconds_remaining=5))
    rig.sync(snapshot(10, seconds_remaining=5))
    assert rig.core.status_view().snapshot.seconds_remaining == 500
    assert poll(rig)["state"] == "open"


def test_early_round_end_closes_once(rig: Rig) -> None:
    rig.sync(rig.snap())
    end = rig.end(outcome="hunter_win")
    out = rig.sync(events=[end])
    assert len(out["commands"]) == 1 and poll(rig)["winner"]
    rig.sync(rig.snap(phase="ENDING"), [end])
    assert len(rig.rows("commands")) == 1


def test_aborted_round_has_no_command(rig: Rig) -> None:
    rig.sync(rig.snap())
    out = rig.sync(rig.snap(phase="ENDING"), [rig.end(outcome="aborted")])
    assert out["commands"] == [] and poll(rig)["note"] == "cancelled"


def test_abort_after_close_withdraws_command(rig: Rig) -> None:
    rig.sync(rig.snap())
    rig.sync(rig.snap(seconds_remaining=10))
    assert rig.sync(events=[rig.end(outcome="aborted")])["commands"] == []


def test_backlog_of_superseded_match_has_no_command(rig: Rig) -> None:
    rig.sync(rig.snap(1))
    start = rig.event("round_start", 2, map_id="mp_strike", human_count=2, bot_count=0)
    out = rig.sync(rig.snap(2, map_id="mp_strike"), [rig.end(1), start])
    assert out["commands"] == []
    polls = {p["match_id"]: p for p in rig.rows("polls")}
    assert polls["b48213377-1"]["note"] == "superseded"
    assert polls["b48213377-2"]["state"] == "open"


def test_new_boot_supersedes(rig: Rig) -> None:
    rig.sync(rig.snap(1))
    out = rig.sync(snapshot(1, boot_id="b5", match_id="b5-1"))
    assert out["commands"] == []
    assert rig.rows("polls")[0]["note"] == "superseded"


def test_actual_map_recorded_and_compared(rig: Rig) -> None:
    rig.sync(rig.snap())
    rig.sync(events=[rig.end()])
    winner = poll(rig)["winner"]
    other = next(m for m in POOL.ids if m != winner)
    rig.sync(events=[rig.event("map_loaded", 1, map_id=other)])
    assert poll(rig)["actual_map"] == other
    assert any(n.kind == "map_changed" for n in rig.core.drain_notifications())


def test_controller_restart_reuses_poll_and_message(rig: Rig) -> None:
    rig.sync(rig.snap())
    rig.core.set_message_id("b48213377-1", 555)
    pick = rig.core.status_view().poll.candidates[2]
    rig.core.cast_vote(7, "b48213377-1", pick)
    rig.restart()
    rig.sync(rig.snap())
    assert len(rig.rows("polls")) == 1
    assert rig.core.status_view().poll.message_id == 555
    assert rig.sync(rig.snap(seconds_remaining=1))["commands"][0]["arguments"]["map_id"] == pick


def test_no_poll_when_too_late(rig: Rig) -> None:
    rig.sync(rig.snap(seconds_remaining=30))
    rig.sync(rig.snap(phase="IDLE", seconds_remaining=0))
    assert rig.rows("polls") == []


def test_freshness_and_restart_command(rig: Rig) -> None:
    assert rig.core.request_restart("a") == "not_live"
    rig.sync(rig.snap())
    assert rig.core.status_view().freshness == "live"
    assert rig.core.request_restart("a") == "ok"
    assert rig.core.request_restart("a") == "already_pending"
    assert rig.sync()["commands"][0]["type"] == "restart_round"
    rig.clock.now += 16
    assert rig.core.status_view().freshness == "stale"
    assert rig.core.request_restart("a") == "not_live"
    rig.clock.now += 60
    rig.core.tick()
    assert rig.core.status_view().freshness == "offline"
    assert [n.detail for n in rig.core.drain_notifications() if n.kind == "alert"] == ["offline"]
    rig.sync(rig.snap())
    assert [n.detail for n in rig.core.drain_notifications() if n.kind == "alert"] == ["live"]
    assert [a["detail"] for a in rig.rows("audit")][:3] == ["not_live", "ok", "already_pending"]


def test_prune(rig: Rig) -> None:
    rig.sync(rig.snap(), [rig.end()])
    rig.clock.now += 91 * 86400
    rig.core.tick()
    for table in ("events", "polls", "matches", "commands"):
        assert rig.rows(table) == []
