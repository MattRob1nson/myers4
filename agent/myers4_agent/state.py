"""Bounded state that survives restarts, written atomically and only when it changed."""

import json
import logging
import os
import secrets
from pathlib import Path
from typing import Any

MAX_EVENTS = 200
MAX_ACKS = 200
MAX_IDS = 200

log = logging.getLogger(__name__)


class State:
    def __init__(self, directory: Path) -> None:
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = directory / "state.json"
        self.events: list[dict[str, Any]] = []  # not yet accepted by the controller
        self.acks: list[dict[str, Any]] = []  # not yet accepted by the controller
        self.answered: dict[str, dict[str, Any]] = {}  # command id -> latest ack
        self.seen_events: list[str] = []  # the mod repeats events; never queue one twice
        self.slot: dict[str, Any] | None = None  # command waiting for the mod's answer
        self.dropped_events = 0
        self.agent_id = secrets.token_hex(4)
        self.event_counter = 0
        self._written = ""
        self._load()

    def _load(self) -> None:
        try:
            text = self.path.read_text("utf-8")
        except FileNotFoundError:
            return
        try:
            data = json.loads(text)
            self.events = list(data["events"])[-MAX_EVENTS:]
            self.acks = list(data["acks"])[-MAX_ACKS:]
            self.answered = dict(data["answered"])
            self.seen_events = list(data["seen_events"])[-MAX_IDS:]
            self.slot = data["slot"]
            self.dropped_events = int(data["dropped_events"])
            self.agent_id = str(data["agent_id"])
            self.event_counter = int(data["event_counter"])
            self._written = text
        except (ValueError, KeyError, TypeError):
            log.error("state file is damaged; starting empty and keeping it as state.json.bad")
            os.replace(self.path, self.path.with_suffix(".json.bad"))

    def add_event(self, event: dict[str, Any]) -> None:
        if event["event_id"] in self.seen_events:
            return
        self.seen_events = [*self.seen_events, event["event_id"]][-MAX_IDS:]
        self.events.append(event)
        overflow = len(self.events) - MAX_EVENTS
        if overflow > 0:
            del self.events[:overflow]
            self.dropped_events += overflow
            log.warning("event queue full; %d events dropped so far", self.dropped_events)

    def add_agent_event(self, code: str, observed_at: str) -> None:
        self.event_counter += 1
        self.add_event(
            {
                "event_id": f"agent-{self.agent_id}-e{self.event_counter}",
                "boot_id": "agent",
                "sequence": self.event_counter,
                "match_id": None,
                "type": "error",
                "payload": {"code": code},
                "observed_at": observed_at,
            }
        )

    def answer(self, ack: dict[str, Any]) -> None:
        """Remember the latest answer to a command and queue it for the controller."""
        command_id = ack["command_id"]
        self.answered.pop(command_id, None)
        self.answered[command_id] = ack
        while len(self.answered) > MAX_IDS:
            del self.answered[next(iter(self.answered))]
        self.queue_ack(ack)

    def queue_ack(self, ack: dict[str, Any]) -> None:
        if ack not in self.acks:
            self.acks = [*self.acks, ack][-MAX_ACKS:]

    def accepted(self, event_ids: list[str], acks: list[tuple[str, str]]) -> None:
        done_events, done_acks = set(event_ids), set(acks)
        self.events = [e for e in self.events if e["event_id"] not in done_events]
        self.acks = [a for a in self.acks if (a["command_id"], a["state"]) not in done_acks]

    def save(self) -> None:
        text = json.dumps(
            {
                "events": self.events,
                "acks": self.acks,
                "answered": self.answered,
                "seen_events": self.seen_events,
                "slot": self.slot,
                "dropped_events": self.dropped_events,
                "agent_id": self.agent_id,
                "event_counter": self.event_counter,
            },
            separators=(",", ":"),
        )
        if text == self._written:
            return
        temporary = self.path.with_suffix(".tmp")
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, self.path)
        if os.name == "posix":
            directory = os.open(self.path.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        self._written = text
