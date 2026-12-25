"""Helpers shared by the controller tests (holds no tests itself)."""

from pathlib import Path
from typing import Any

from myers4_service.core import Core, Settings
from myers4_service.maps import load_maps
from myers4_service.protocol import parse_sync
from myers4_service.store import Store

POOL = load_maps(Path(__file__).resolve().parents[1] / "shared" / "maps.json")
TOKEN = "k3Jq9ZsV2mNx7TrB1cWd8LpF4hGy6AeU"
BOOT = "b48213377"
STAMP = "2026-12-25T10:00:00Z"


class Clock:
    def __init__(self) -> None:
        self.now = 1_800_000_000.0

    def __call__(self) -> float:
        return self.now


class Rig:
    def __init__(self, path: Path) -> None:
        self.clock = Clock()
        self.path = path
        self.store = Store(path)
        self.core = Core(self.store, POOL, Settings("home-rgh"), self.clock)
        self.seq = 0
        self.events = 0

    def restart(self) -> None:
        self.store.close()
        self.store = Store(self.path)
        self.core = Core(self.store, POOL, Settings("home-rgh"), self.clock)

    def sync(self, snapshot: Any = None, events: Any = (), acks: Any = ()) -> dict[str, Any]:
        return self.core.handle_sync(parse_sync(body(snapshot, events, acks), POOL))

    def snap(self, match: int = 1, **over: Any) -> dict[str, Any]:
        self.seq += 1
        return snapshot(self.seq, match_id=f"{BOOT}-{match}", **over)

    def event(self, kind: str, match: int | None = 1, **payload: Any) -> dict[str, Any]:
        self.events += 1
        return {
            "event_id": f"{BOOT}-e{self.events}",
            "boot_id": BOOT,
            "sequence": self.events,
            "match_id": None if match is None else f"{BOOT}-{match}",
            "type": kind,
            "payload": payload,
            "observed_at": STAMP,
        }

    def end(self, match: int = 1, outcome: str = "humans_win") -> dict[str, Any]:
        return self.event(
            "round_end", match, outcome=outcome, reason="time_expired", duration_seconds=900
        )

    def rows(self, table: str) -> list[dict[str, Any]]:
        return [dict(r) for r in self.store.all(f"SELECT * FROM {table}")]


def snapshot(sequence: int = 1, **over: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "schema_version": 1,
        "host_id": "home-rgh",
        "boot_id": BOOT,
        "sequence": sequence,
        "observed_at": STAMP,
        "match_id": f"{BOOT}-1",
        "phase": "HUNT",
        "map_id": "mp_crash",
        "mode": "myers4",
        "seconds_remaining": 600,
        "human_count": 2,
        "bot_count": 0,
        "next_map": None,
        "player_roles": [{"name": "Alice", "role": "hunter", "alive": True, "is_bot": False}],
        "health": "ok",
        "health_detail": "",
    }
    data.update(over)
    return data


def body(snap: Any = None, events: Any = (), acks: Any = ()) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "host_id": "home-rgh",
        "agent_version": "1.0.0",
        "sent_at": STAMP,
        "link": {"state": "ok", "detail": ""},
        "snapshot": snap,
        "events": list(events),
        "acks": list(acks),
    }


def ack(command_id: str, state: str, reason: str = "") -> dict[str, Any]:
    return {
        "command_id": command_id,
        "state": state,
        "reason": reason,
        "applied_match_id": f"{BOOT}-1",
        "timestamp": STAMP,
    }
