"""The agent: a poll task (console) and a sync task (controller) sharing bounded state.

All state is touched on the event loop only; blocking I/O runs in threads.
"""

import asyncio
import contextlib
import json
import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from . import __version__
from .config import Config
from .hostfiles import (
    MAP_IDS,
    HostStatus,
    StatusTracker,
    event_json,
    parse_status,
    render_command,
    render_none,
    snapshot_json,
)
from .state import State
from .uplink import Backoff, SyncResponse, Uplink, UplinkError
from .watchdog import Watchdog
from .xbdm import XbdmClient, XbdmError

MAX_SEND_EVENTS = 50
MAX_SEND_ACKS = 20
SNAPSHOT_MAX_AGE = 10.0
HEARTBEAT_SECONDS = 15.0
_AGENT_COMMANDS = ("get_status", "relaunch_game")
_MOD_COMMANDS = ("set_next_map", "restart_round")

log = logging.getLogger(__name__)


def utc_now() -> datetime:
    return datetime.now(UTC)


def stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def is_game_title(running: str, title_path: str | None) -> bool:
    # XBDM may report a device path rather than the configured drive alias, so compare
    # the file name only. Not verified on hardware.
    wanted = (title_path or "default_mp.xex").rsplit("\\", 1)[-1]
    return running.rsplit("\\", 1)[-1].lower() == wanted.lower()


class Agent:
    def __init__(
        self,
        config: Config,
        console: XbdmClient,
        uplink: Uplink,
        state: State,
        clock: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] = utc_now,
    ) -> None:
        self.config = config
        self.console = console
        self.uplink = uplink
        self.state = state
        self.clock = clock
        self.now = now
        self.watchdog = Watchdog(config.stall_seconds, config.relaunch_enabled, clock)
        self.tracker = StatusTracker()
        self.sync_now = asyncio.Event()
        self._snapshot: tuple[dict[str, Any], float] | None = None
        self._clear_slot_file = False
        self._controller_ok_at: float | None = None
        self._heartbeat: tuple[str, float] = ("", 0.0)
        self._uplink_problem = ""
        self._isolating = False  # sending one queued item at a time to find a refused one

    # Console side

    async def poll_once(self) -> None:
        up, running = True, False
        statuses: dict[int, HostStatus] = {}
        try:
            title = await asyncio.to_thread(self.console.running_title)
            running = is_game_title(title, self.config.title_path)
            if running:
                for slot in (0, 1):
                    data = await asyncio.to_thread(self.console.read_status, slot)
                    status = parse_status(data) if data is not None else None
                    if status:
                        statuses[slot] = status
        except XbdmError as error:
            log.debug("console unavailable: %s", error)
            up = False

        fresh = self.tracker.update(statuses)
        previous = self.watchdog.state
        decision = self.watchdog.observe(up, running, fresh is not None)
        if decision.state != previous:
            log.info("link state: %s -> %s", previous, decision.state)
        if fresh:
            self._take(fresh)
        for code in decision.events:
            self.state.add_agent_event(code, stamp(self.now()))
        self._expire_slot()
        self.state.save()
        if up:
            await self._write_slot()
        if decision.relaunch:
            await self._launch()
        self._write_health()

    def _take(self, status: HostStatus) -> None:
        observed = stamp(self.now())
        self._snapshot = (snapshot_json(status, self.config.host_id, observed), self.clock())
        for event in status.events:
            self.state.add_event(event_json(status.boot_id, event, observed))
        for ack in status.acks:
            slot = self.state.slot
            stored = self.state.answered.get(ack.command_id)
            waiting = slot is not None and slot["command_id"] == ack.command_id
            progressed = (
                stored is not None and stored["state"] == "accepted" and ack.state != "accepted"
            )
            if not (waiting or progressed):
                continue
            self._answer(ack.command_id, ack.state, ack.reason, ack.match_id)
            if waiting:
                self.state.slot = None

    async def _write_slot(self) -> None:
        slot = self.state.slot
        try:
            if slot and not slot.get("written"):
                await asyncio.to_thread(self.console.write_command, render_command(slot))
                slot["written"] = True
                self._clear_slot_file = False
            elif self._clear_slot_file:
                await asyncio.to_thread(self.console.write_command, render_none())
                self._clear_slot_file = False
        except XbdmError as error:
            log.debug("could not write the command file: %s", error)

    async def _launch(self) -> bool:
        log.warning("relaunching the title")
        try:
            await asyncio.to_thread(self.console.launch_title)
        except XbdmError as error:
            log.error("relaunch failed: %s", error)
            return False
        return True

    # Commands

    def _answer(
        self, command_id: str, state: str, reason: str = "", match_id: str | None = None
    ) -> None:
        self.state.answer(
            {
                "command_id": command_id,
                "state": state,
                "reason": reason,
                "applied_match_id": match_id,
                "timestamp": stamp(self.now()),
            }
        )

    def _expired(self, command: dict[str, Any]) -> bool:
        return datetime.fromisoformat(command["expires_at"]) <= self.now()

    def _expire_slot(self) -> None:
        slot = self.state.slot
        if slot and self._expired(slot):
            self._answer(slot["command_id"], "rejected", "expired")
            self.state.slot = None
            self._clear_slot_file = True

    async def handle_command(self, command: dict[str, Any]) -> None:
        command_id, kind = command["command_id"], command["type"]
        # A repeated id is only ever re-acknowledged, whatever else it now says.
        stored = self.state.answered.get(command_id)
        if stored:
            self.state.queue_ack(stored)
            return
        map_id = command["arguments"].get("map_id")
        if kind not in _AGENT_COMMANDS + _MOD_COMMANDS:
            self._answer(command_id, "rejected", "bad_type")
        elif command["host_id"] != self.config.host_id:
            self._answer(command_id, "rejected", "wrong_host")
        elif kind == "set_next_map" and not (isinstance(map_id, str) and map_id in MAP_IDS):
            self._answer(command_id, "rejected", "bad_map")
        elif self._expired(command):
            self._answer(command_id, "rejected", "expired")
            if self.state.slot and self.state.slot["command_id"] == command_id:
                self.state.slot = None
                self._clear_slot_file = True
        elif kind == "get_status":
            self._answer(command_id, "applied")
            self.sync_now.set()
        elif kind == "relaunch_game":
            await self._manual_relaunch(command_id)
        elif self.state.slot is None:  # otherwise the controller offers it again later
            try:
                render_command(command)
            except ValueError:
                self._answer(command_id, "rejected", "bad_command")
                return
            self.state.slot = {**command, "written": False}

    async def _manual_relaunch(self, command_id: str) -> None:
        refusal = self.watchdog.manual_relaunch()
        if refusal:
            self._answer(command_id, "rejected", refusal)
            return
        # Recorded before acting so that a crash cannot lead to a second relaunch.
        self._answer(command_id, "accepted")
        self.state.add_agent_event("relaunch_attempt", stamp(self.now()))
        self.state.save()
        if await self._launch():
            self._answer(command_id, "applied")
        else:
            self._answer(command_id, "rejected", "launch_failed")

    # Controller side

    def build_request(self) -> dict[str, Any]:
        snapshot = None
        if self._snapshot and self.clock() - self._snapshot[1] <= SNAPSHOT_MAX_AGE:
            snapshot = self._snapshot[0]
        return {
            "schema_version": 1,
            "host_id": self.config.host_id,
            "agent_version": __version__,
            "sent_at": stamp(self.now()),
            "link": {"state": self.watchdog.state, "detail": ""},
            "snapshot": snapshot,
            "events": self.state.events[:MAX_SEND_EVENTS],
            "acks": self.state.acks[:MAX_SEND_ACKS],
        }

    async def sync_once(self) -> None:
        """One request. Raises UplinkError; queued data then stays queued."""
        request = self.build_request()
        if self._isolating:
            request["snapshot"] = None
            request["events"] = request["events"][:1]
            request["acks"] = [] if request["events"] else request["acks"][:1]
        try:
            response: SyncResponse = await asyncio.to_thread(self.uplink.post, request)
        except UplinkError as error:
            if error.malformed:
                self._isolate(request)
            raise
        self._controller_ok_at = time.time()
        if self._snapshot and self._snapshot[0] is request["snapshot"]:
            self._snapshot = None
        self.state.accepted(response.accepted_event_ids, response.accepted_acks)
        if not (self.state.events or self.state.acks):
            self._isolating = False
        for command in response.commands:
            await self.handle_command(command)
        self._expire_slot()
        self.state.save()

    def _isolate(self, request: dict[str, Any]) -> None:
        """One item the controller will never accept must not block the queue forever."""
        items = request["events"] + request["acks"]
        if len(items) == 1:
            item = items[0]
            log.error("controller refused %s; dropping it", item.get("event_id", "an ack"))
            self.state.events = [e for e in self.state.events if e is not item]
            self.state.acks = [a for a in self.state.acks if a is not item]
        self._isolating = len(items) > 1

    # Loops

    def _write_health(self) -> None:
        link, written = self._heartbeat
        if link == self.watchdog.state and self.clock() - written < HEARTBEAT_SECONDS:
            return
        self._heartbeat = (self.watchdog.state, self.clock())
        health = {
            "updated": time.time(),
            "link": self.watchdog.state,
            "controller_ok_at": self._controller_ok_at,
            "dropped_events": self.state.dropped_events,
        }
        path = self.config.state_dir / "health.json"
        temporary = path.with_suffix(".tmp-health")
        temporary.write_text(json.dumps(health), "utf-8")
        temporary.replace(path)

    async def _poll_loop(self, stop: asyncio.Event) -> None:
        while not stop.is_set():
            await self.poll_once()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), self.config.poll_seconds)

    async def _sync_loop(self, stop: asyncio.Event) -> None:
        backoff = Backoff()
        while not stop.is_set():
            self.sync_now.clear()
            try:
                await self.sync_once()
            except UplinkError as error:
                delay = backoff.delay(error)
                if str(error) != self._uplink_problem:  # one line per problem, not per retry
                    self._uplink_problem = str(error)
                    hint = " (check the token and host id)" if error.operator else ""
                    log.warning("controller sync failed: %s%s", error, hint)
                await _first(stop.wait(), asyncio.sleep(delay))
            else:
                if self._uplink_problem:
                    log.info("controller sync restored")
                    self._uplink_problem = ""
                backoff.reset()
                await _first(
                    stop.wait(), self.sync_now.wait(), asyncio.sleep(self.config.sync_seconds)
                )

    async def run(self, stop: asyncio.Event) -> None:
        tasks = [
            asyncio.create_task(self._poll_loop(stop)),
            asyncio.create_task(self._sync_loop(stop)),
        ]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            stop.set()
            await asyncio.gather(*tasks)  # re-raises if a loop crashed
        finally:
            for task in tasks:
                task.cancel()
            self.state.save()
            self.console.close()


async def _first(*waits: Any) -> None:
    tasks = [asyncio.ensure_future(wait) for wait in waits]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            task.cancel()
