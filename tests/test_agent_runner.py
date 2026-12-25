"""The agent against the mock console: status, events, commands and restarts."""

import asyncio
import contextlib
from collections.abc import Awaitable, Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

from myers4_agent.config import Config, load
from myers4_agent.mock_console import MOCK_MOD_PATH, MOCK_TITLE_PATH, MockConsole
from myers4_agent.runner import Agent, stamp, utc_now
from myers4_agent.state import State
from myers4_agent.uplink import SyncResponse, Uplink, UplinkError
from myers4_agent.xbdm import XbdmClient


class FakeUplink(Uplink):
    def __init__(self) -> None:
        self.commands: list[dict[str, Any]] = []
        self.requests: list[dict[str, Any]] = []
        self.down = False

    def post(self, payload: dict[str, Any]) -> SyncResponse:
        if self.down:
            raise UplinkError("down")
        self.requests.append(payload)
        return SyncResponse(
            [e["event_id"] for e in payload["events"]],
            [(a["command_id"], a["state"]) for a in payload["acks"]],
            self.commands,
        )


def config(tmp_path: Path, port: int, **extra: str) -> Config:
    values = {
        "HOST_ID": "home-rgh",
        "CONTROLLER_URL": "https://controller.example",
        "AGENT_TOKEN": "test-token-value",
        "CONSOLE_HOST": "127.0.0.1",
        "CONSOLE_PORT": str(port),
        "MOD_PATH": MOCK_MOD_PATH,
        "TITLE_PATH": MOCK_TITLE_PATH,
        "STATE_DIR": str(tmp_path),
        **extra,
    }
    return load({f"MYERS4_{key}": value for key, value in values.items()})


def make_agent(cfg: Config, uplink: FakeUplink) -> Agent:
    xbdm = XbdmClient(cfg.console_host, cfg.console_port, cfg.mod_path, cfg.title_path, timeout=1.0)
    return Agent(cfg, xbdm, uplink, State(cfg.state_dir))


async def step(agent: Agent, mock: MockConsole, seconds: int = 2) -> None:
    mock.advance(seconds)
    await agent.poll_once()


def run(
    tmp_path: Path,
    body: Callable[[Agent, MockConsole, FakeUplink], Awaitable[None]],
    **extra: str,
) -> None:
    async def scenario() -> None:
        mock = MockConsole(speed=0)
        uplink = FakeUplink()
        agent = make_agent(config(tmp_path, await mock.start(), **extra), uplink)
        try:
            mock.advance(16)  # past IDLE and GRACE
            await step(agent, mock)  # baseline
            await step(agent, mock)
            await body(agent, mock, uplink)
        finally:
            agent.console.close()
            await mock.stop()

    asyncio.run(scenario())


def command(mock: MockConsole, command_id: str, kind: str, **overrides: Any) -> dict[str, Any]:
    local = kind in ("get_status", "relaunch_game")
    return {
        "command_id": command_id,
        "host_id": "home-rgh",
        "boot_id": None if local else mock.boot_id,
        "match_id": None if local else mock.match_id,
        "type": kind,
        "arguments": {"map_id": "mp_strike"} if kind == "set_next_map" else {},
        "expires_at": stamp(utc_now() + timedelta(minutes=5)),
        **overrides,
    }


def ack_states(uplink: FakeUplink, command_id: str) -> list[tuple[str, str]]:
    return [
        (a["state"], a["reason"])
        for request in uplink.requests
        for a in request["acks"]
        if a["command_id"] == command_id
    ]


def test_snapshot_and_events_are_sent_once(tmp_path: Path) -> None:
    async def body(agent: Agent, mock: MockConsole, uplink: FakeUplink) -> None:
        uplink.down = True
        with contextlib.suppress(UplinkError):
            await agent.sync_once()
        uplink.down = False
        await agent.sync_once()
        first = uplink.requests[-1]
        assert first["link"]["state"] == "ok" and first["snapshot"]["boot_id"] == mock.boot_id
        kinds = [e["type"] for e in first["events"]]
        assert kinds == ["host_ready", "player_join", "player_join", "round_start"]
        await step(agent, mock)  # the mod repeats its events
        await agent.sync_once()
        assert uplink.requests[-1]["events"] == []
        await agent.sync_once()
        assert uplink.requests[-1]["snapshot"] is None  # never resent as fresh

    run(tmp_path, body)


def test_next_map_is_accepted_applied_and_never_repeated(tmp_path: Path) -> None:
    async def body(agent: Agent, mock: MockConsole, uplink: FakeUplink) -> None:
        uplink.commands = [command(mock, "c_1", "set_next_map")]
        await agent.sync_once()
        await agent.poll_once()  # writes the slot
        await step(agent, mock)
        await agent.sync_once()  # reports accepted; the controller repeats the command
        await agent.sync_once()
        mock.end_round("humans_win", "time_expired")
        for _ in range(4):
            await step(agent, mock)
        await agent.sync_once()
        assert mock.history == ["mp_crash", "mp_strike"]
        states = [state for state, _ in ack_states(uplink, "c_1")]
        assert states[0] == "accepted" and states[-1] == "applied"

        restarted = make_agent(agent.config, uplink)  # same state directory
        await restarted.sync_once()
        assert restarted.state.slot is None and restarted.state.acks[0]["state"] == "applied"
        restarted.console.close()

    run(tmp_path, body)


def test_stale_wrong_host_expired_and_unknown(tmp_path: Path) -> None:
    async def body(agent: Agent, mock: MockConsole, uplink: FakeUplink) -> None:
        past = stamp(utc_now() - timedelta(seconds=1))
        uplink.commands = [
            command(mock, "c_host", "set_next_map", host_id="other"),
            command(mock, "c_map", "set_next_map", arguments={"map_id": "mp_no"}),
            command(mock, "c_old", "restart_round", expires_at=past),
            command(mock, "c_type", "reboot"),
            command(mock, "c_boot", "restart_round", boot_id="b1"),
        ]
        await agent.sync_once()
        await agent.poll_once()
        await step(agent, mock)
        await agent.sync_once()
        assert ack_states(uplink, "c_host")[0] == ("rejected", "wrong_host")
        assert ack_states(uplink, "c_map")[0] == ("rejected", "bad_map")
        assert ack_states(uplink, "c_old")[0] == ("rejected", "expired")
        assert ack_states(uplink, "c_type")[0] == ("rejected", "bad_type")
        assert ack_states(uplink, "c_boot")[0] == ("rejected", "stale_boot")

    run(tmp_path, body)


def test_command_expiring_in_the_slot_is_cleared(tmp_path: Path) -> None:
    async def body(agent: Agent, mock: MockConsole, uplink: FakeUplink) -> None:
        mock.freeze = True
        uplink.commands = [command(mock, "c_1", "restart_round")]
        await agent.sync_once()
        await agent.poll_once()
        agent.now = lambda: utc_now() + timedelta(hours=1)
        await agent.poll_once()
        assert agent.state.slot is None
        assert agent.state.answered["c_1"]["reason"] == "expired"
        assert b"id=none" in mock.files[(MOCK_MOD_PATH + "\\io\\cmd.txt").lower()]

    run(tmp_path, body)


def test_faults_boot_change_and_agent_commands(tmp_path: Path) -> None:
    async def body(agent: Agent, mock: MockConsole, uplink: FakeUplink) -> None:
        uplink.commands = [
            command(mock, "c_get", "get_status"),
            command(mock, "c_run", "relaunch_game"),
        ]
        await agent.sync_once()
        assert agent.sync_now.is_set()
        assert agent.state.answered["c_run"]["reason"] == "relaunch_disabled"
        uplink.commands = []

        mock.torn = True
        before = agent._snapshot
        await step(agent, mock)
        await step(agent, mock)
        assert agent._snapshot == before
        mock.torn = False

        mock.new_boot()
        for _ in range(4):
            await step(agent, mock)
        assert agent.build_request()["snapshot"]["boot_id"] == mock.boot_id

        mock.title = "\\Device\\Flash\\dash.xex"
        await agent.poll_once()
        await agent.poll_once()
        assert agent.watchdog.state == "title_not_running"
        mock.refuse = True
        agent.console.close()
        await agent.poll_once()
        assert agent.watchdog.state == "host_offline"
        await agent.sync_once()  # the console being gone never blocks syncing

    run(tmp_path, body)


def test_manual_relaunch(tmp_path: Path) -> None:
    async def body(agent: Agent, mock: MockConsole, uplink: FakeUplink) -> None:
        uplink.commands = [command(mock, "c_run", "relaunch_game")]
        await agent.sync_once()
        await agent.sync_once()
        assert mock.launches == 1
        assert [state for state, _ in ack_states(uplink, "c_run")] == ["accepted", "applied"]
        assert any(
            e["payload"] == {"code": "relaunch_attempt"}
            for request in uplink.requests
            for e in request["events"]
        )

    run(tmp_path, body, RELAUNCH_ENABLED="true")


def test_run_stops_cleanly_and_controller_failure_does_not_block_polling(tmp_path: Path) -> None:
    async def scenario() -> None:
        mock = MockConsole(speed=60)
        uplink = FakeUplink()
        uplink.down = True
        agent = make_agent(config(tmp_path, await mock.start(), POLL_SECONDS="0.2"), uplink)
        stop = asyncio.Event()
        task = asyncio.create_task(agent.run(stop))
        await asyncio.sleep(1.0)
        stop.set()
        await asyncio.wait_for(task, 3)
        await mock.stop()
        assert agent.state.events and (tmp_path / "state.json").exists()
        assert (tmp_path / "health.json").exists()

    asyncio.run(scenario())


def test_one_refused_event_does_not_block_the_queue(tmp_path: Path) -> None:
    class Picky(FakeUplink):
        def post(self, payload: dict[str, Any]) -> SyncResponse:
            if any(e["sequence"] == 2 for e in payload["events"]):
                raise UplinkError("HTTP 400", malformed=True)
            return super().post(payload)

    async def scenario() -> None:
        uplink = Picky()
        agent = make_agent(config(tmp_path, 1), uplink)
        for code in ("game_stalled", "relaunch_attempt", "relaunch_gave_up"):
            agent.state.add_agent_event(code, stamp(utc_now()))
        for _ in range(5):
            with contextlib.suppress(UplinkError):
                await agent.sync_once()
        sent = [e["sequence"] for r in uplink.requests for e in r["events"]]
        assert sent == [1, 3] and not agent.state.events

    asyncio.run(scenario())
