"""The real game scripts (simulated engine), the real agent and the real controller together.

Only the engine, the XBDM socket and the HTTPS socket are replaced; both sockets have their
own tests. This is still not evidence of behaviour on a console.
"""

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest
from myers4_agent.runner import Agent
from myers4_agent.state import State
from myers4_agent.uplink import SyncResponse, Uplink, UplinkError, parse_response
from myers4_agent.xbdm import XbdmClient
from myers4_service.core import Core, Settings
from myers4_service.protocol import parse_sync
from myers4_service.store import Store
from stubs.harness import World
from test_agent_runner import config
from test_service_support import POOL

START = 1_800_000_000.0


@pytest.fixture(autouse=True)
def one_thread(monkeypatch: pytest.MonkeyPatch) -> None:
    """SQLite belongs to the controller's own thread; here both programs share one."""

    async def inline(function: Any, *args: Any) -> Any:
        return function(*args)

    monkeypatch.setattr(asyncio, "to_thread", inline)


class Console:
    def __init__(self, world: World) -> None:
        self.files = world.engine.files

    def running_title(self) -> str:
        return "\\Device\\Harddisk0\\Partition1\\Games\\CoD4\\default_mp.xex"

    def read_status(self, slot: int) -> bytes | None:
        text = self.files.get(f"io/status{slot}.txt")
        return None if text is None else text.encode()

    def write_command(self, data: bytes) -> None:
        self.files["io/cmd.txt"] = data.decode()

    def launch_title(self) -> None:
        raise AssertionError("must not relaunch")

    def close(self) -> None:
        pass


class Link:
    """Stands in for HTTPS: same JSON, same validation on both sides."""

    def __init__(self, rig: "Rig") -> None:
        self.rig = rig

    def post(self, payload: dict[str, Any]) -> SyncResponse:
        if self.rig.offline:
            raise UplinkError("request failed")
        request = parse_sync(json.loads(json.dumps(payload)), POOL)
        return parse_response(json.dumps(self.rig.core.handle_sync(request)).encode())


class Rig:
    def __init__(self, path: Path, **settings: Any) -> None:
        self.world = World(**{"intermission_seconds": 10, **settings})
        self.path = path
        self.offline = False
        self.now = START
        self.restart_controller()
        self.restart_agent()

    def restart_controller(self) -> None:
        store = Store(self.path / "db.sqlite3")
        self.core = Core(store, POOL, Settings("home-rgh"), lambda: self.now)

    def restart_agent(self) -> None:
        self.agent = Agent(
            config(self.path, 1),
            cast(XbdmClient, Console(self.world)),
            cast(Uplink, Link(self)),
            State(self.path),
            clock=lambda: self.now,
            now=lambda: datetime.fromtimestamp(self.now, UTC),
        )

    def step(self) -> None:
        self.world.run(2)
        self.now += 2

        async def once() -> None:
            await self.agent.poll_once()
            try:
                await self.agent.sync_once()
            except UplinkError:
                assert self.offline

        asyncio.run(once())

    def until(self, condition: Any, seconds: int = 120) -> None:
        for _ in range(seconds // 2):
            if condition():
                return
            self.step()
        raise AssertionError("condition not reached")

    @property
    def map(self) -> str:
        return str(self.world.engine.dvars["mapname"])

    def active(self) -> bool:
        status = self.core.status_view()
        phase = status.snapshot.phase if status.snapshot else ""
        return status.freshness == "live" and phase in ("HUNT", "LAST_HUMAN")


def test_vote_reaches_the_game_and_the_result_comes_back(tmp_path: Path) -> None:
    rig = Rig(tmp_path, round_seconds=120)
    rig.world.start("Alice", "Bob")
    rig.until(rig.active)
    poll = rig.core.status_view().poll
    assert poll and poll.state == "open" and len(poll.candidates) == 3
    choice = poll.candidates[2]
    assert rig.core.cast_vote(1, poll.match_id, poll.candidates[0]) == "ok"
    assert rig.core.cast_vote(1, poll.match_id, choice) == "changed"
    rig.until(lambda: rig.map != "mp_crash", 200)
    assert rig.map == choice
    rig.until(lambda: rig.core.store.one("SELECT 1 FROM commands WHERE state='applied'"))
    assert len(rig.core.store.all("SELECT * FROM commands")) == 1
    closed = rig.core.store.one("SELECT * FROM polls WHERE match_id=?", (poll.match_id,))
    assert closed["winner"] == closed["actual_map"] == choice
    rig.until(rig.active)
    following = rig.core.status_view()
    assert following.freshness == "live"
    assert following.poll and following.poll.match_id != poll.match_id


def test_early_win_still_delivers_the_vote_in_the_intermission(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.world.start("Alice", "Bob")
    rig.until(rig.active)
    poll = rig.core.status_view().poll
    assert poll
    rig.core.cast_vote(7, poll.match_id, poll.candidates[1])
    rig.world.knife(rig.world.humans()[0], rig.world.hunter())
    rig.until(lambda: rig.map != "mp_crash", 40)
    assert rig.map == poll.candidates[1]


def test_game_continues_and_resynchronises_after_an_outage(tmp_path: Path) -> None:
    rig = Rig(tmp_path, round_seconds=60)
    rig.world.start("Alice", "Bob")
    rig.until(rig.active)
    rig.offline = True
    rig.until(lambda: rig.map != "mp_crash", 200)
    assert rig.map == "mp_crossfire"  # the host's own choice
    rig.restart_controller()
    rig.restart_agent()
    rig.offline = False
    rig.until(rig.active)
    status = rig.core.status_view()
    assert status.freshness == "live" and status.snapshot
    assert status.snapshot.map_id == rig.map
    assert not rig.core.store.all("SELECT * FROM commands WHERE state='applied'")
    ended = rig.core.store.all("SELECT * FROM events WHERE type='round_end'")
    assert len(ended) == 1


def test_admin_restart_and_solo_round(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.world.start("Alice")
    rig.until(rig.active)
    snapshot = rig.core.status_view().snapshot
    assert snapshot and (snapshot.human_count, snapshot.bot_count) == (1, 1)
    first = snapshot.match_id
    assert rig.core.request_restart("admin") == "ok"
    rig.until(lambda: rig.active() and rig.core.status_view().snapshot.match_id != first)
    assert rig.map == "mp_crash"
    state = rig.core.store.one("SELECT state FROM commands WHERE type='restart_round'")
    assert state["state"] == "applied"
    # One round was aborted, so its poll was cancelled and no map was sent.
    assert not rig.core.store.all("SELECT * FROM commands WHERE type='set_next_map'")
