"""Strict validation of the sync request and building of the response (docs/protocol.md).

Unknown keys are rejected at the top level and ignored in nested objects.
"""

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from .maps import MapPool

SCHEMA_VERSION = 1
PHASES = ("IDLE", "GRACE", "HUNT", "LAST_HUMAN", "ENDING")
ACTIVE_PHASES = ("GRACE", "HUNT", "LAST_HUMAN")
ROLES = ("hunter", "human", "eliminated", "spectator")
HEALTH = ("ok", "degraded", "paused")
OUTCOMES = ("humans_win", "hunter_win", "draw", "aborted")
LINK_STATES = ("ok", "host_offline", "title_not_running", "game_stalled", "mod_missing")
EVENT_TYPES = (
    "host_ready",
    "player_join",
    "player_leave",
    "round_start",
    "round_end",
    "map_loaded",
    "error",
)
ACK_STATES = ("accepted", "applied", "rejected")

MAX_EVENTS = 50
MAX_ACKS = 20
MAX_PLAYERS = 32
MAX_NAME = 32
_MAX_INT = 2**53

_BOOT = r"b[0-9]{1,9}"
_MATCH = r"b[0-9]{1,9}-[0-9]{1,9}"
_EVENT_ID = r"(b[0-9]{1,9}-e[0-9]{1,9}|agent-[0-9a-f]{1,32}-e[0-9]{1,9})"
_COMMAND_ID = r"[A-Za-z0-9_-]{1,40}"
_CODE = r"[A-Za-z0-9_.-]{0,64}"
_TOP_KEYS = {
    "schema_version",
    "host_id",
    "agent_version",
    "sent_at",
    "link",
    "snapshot",
    "events",
    "acks",
}


class ProtocolError(ValueError):
    pass


@dataclass(frozen=True)
class Player:
    name: str
    role: str
    alive: bool
    is_bot: bool


@dataclass(frozen=True)
class Snapshot:
    boot_id: str
    sequence: int
    match_id: str | None
    phase: str
    map_id: str | None
    mode: str
    seconds_remaining: int
    human_count: int
    bot_count: int
    next_map: str | None
    players: tuple[Player, ...]
    health: str
    health_detail: str


@dataclass(frozen=True)
class Event:
    event_id: str
    boot_id: str
    sequence: int
    match_id: str | None
    type: str
    payload: dict[str, str | int]
    observed_at: str


@dataclass(frozen=True)
class Ack:
    command_id: str
    state: str
    reason: str


@dataclass(frozen=True)
class SyncRequest:
    host_id: str
    link_state: str
    link_detail: str
    snapshot: Snapshot | None
    events: tuple[Event, ...]
    acks: tuple[Ack, ...]


def iso_time(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _obj(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ProtocolError("expected an object")
    return value


def _list(value: Any, limit: int) -> list[Any]:
    if not isinstance(value, list) or len(value) > limit:
        raise ProtocolError("expected a bounded list")
    return value


def _str(obj: dict[str, Any], key: str, limit: int = 64) -> str:
    value = obj.get(key)
    if not isinstance(value, str) or len(value) > limit:
        raise ProtocolError("expected a bounded string")
    # A lone surrogate is valid JSON but cannot be stored or sent on.
    if any("\ud800" <= c <= "\udfff" for c in value):
        raise ProtocolError("invalid text")
    return value


def _match(obj: dict[str, Any], key: str, pattern: str) -> str:
    value = _str(obj, key, 80)
    if not re.fullmatch(pattern, value):
        raise ProtocolError("malformed identifier")
    return value


def _optional(obj: dict[str, Any], key: str, pattern: str) -> str | None:
    if key not in obj:
        raise ProtocolError("missing field")
    return None if obj[key] is None else _match(obj, key, pattern)


def _enum(obj: dict[str, Any], key: str, allowed: tuple[str, ...]) -> str:
    value = _str(obj, key)
    if value not in allowed:
        raise ProtocolError("unknown enum value")
    return value


def _int(obj: dict[str, Any], key: str, high: int = _MAX_INT) -> int:
    value = obj.get(key)
    if type(value) is not int or not 0 <= value <= high:  # bool is not an int here
        raise ProtocolError("expected a bounded integer")
    return value


def _bool(obj: dict[str, Any], key: str) -> bool:
    value = obj.get(key)
    if not isinstance(value, bool):
        raise ProtocolError("expected a boolean")
    return value


def _time(obj: dict[str, Any], key: str) -> str:
    return _match(obj, key, r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{1,6})?Z")


def _version(obj: dict[str, Any]) -> None:
    if _int(obj, "schema_version") != SCHEMA_VERSION:
        raise ProtocolError("unsupported schema version")


def _map(obj: dict[str, Any], key: str, pool: MapPool) -> str:
    value = _str(obj, key)
    if value not in pool.names:
        raise ProtocolError("map is not allowlisted")
    return value


def _optional_map(obj: dict[str, Any], key: str, pool: MapPool) -> str | None:
    if key not in obj:
        raise ProtocolError("missing field")
    return None if obj[key] is None else _map(obj, key, pool)


def _player(raw: Any) -> Player:
    obj = _obj(raw)
    return Player(
        _str(obj, "name", MAX_NAME),
        _enum(obj, "role", ROLES),
        _bool(obj, "alive"),
        _bool(obj, "is_bot"),
    )


def _snapshot(raw: Any, host_id: str, pool: MapPool) -> Snapshot:
    obj = _obj(raw)
    _version(obj)
    if _str(obj, "host_id", 32) != host_id:
        raise ProtocolError("snapshot host differs")
    _time(obj, "observed_at")
    return Snapshot(
        boot_id=_match(obj, "boot_id", _BOOT),
        sequence=_int(obj, "sequence"),
        match_id=_optional(obj, "match_id", _MATCH),
        phase=_enum(obj, "phase", PHASES),
        map_id=_optional_map(obj, "map_id", pool),
        mode=_str(obj, "mode", 32),
        seconds_remaining=_int(obj, "seconds_remaining", 86400),
        human_count=_int(obj, "human_count", 64),
        bot_count=_int(obj, "bot_count", 64),
        next_map=_optional_map(obj, "next_map", pool),
        players=tuple(_player(p) for p in _list(obj.get("player_roles"), MAX_PLAYERS)),
        health=_enum(obj, "health", HEALTH),
        health_detail=_str(obj, "health_detail"),
    )


def _payload(kind: str, raw: Any, pool: MapPool) -> dict[str, str | int]:
    obj = _obj(raw)
    if kind in ("player_join", "player_leave"):
        return {"name": _str(obj, "name", MAX_NAME)}
    if kind == "round_start":
        return {
            "map_id": _map(obj, "map_id", pool),
            "human_count": _int(obj, "human_count", 64),
            "bot_count": _int(obj, "bot_count", 64),
        }
    if kind == "round_end":
        return {
            "outcome": _enum(obj, "outcome", OUTCOMES),
            "reason": _match(obj, "reason", _CODE),
            "duration_seconds": _int(obj, "duration_seconds", 86400),
        }
    if kind == "map_loaded":
        return {"map_id": _map(obj, "map_id", pool)}
    if kind == "error":
        return {"code": _match(obj, "code", _CODE)}
    return {}


def _event(raw: Any, pool: MapPool) -> Event:
    obj = _obj(raw)
    kind = _enum(obj, "type", EVENT_TYPES)
    return Event(
        event_id=_match(obj, "event_id", _EVENT_ID),
        boot_id=_match(obj, "boot_id", f"{_BOOT}|agent"),
        sequence=_int(obj, "sequence"),
        match_id=_optional(obj, "match_id", _MATCH),
        type=kind,
        payload=_payload(kind, obj.get("payload"), pool),
        observed_at=_time(obj, "observed_at"),
    )


def _ack(raw: Any) -> Ack:
    obj = _obj(raw)
    _time(obj, "timestamp")
    _optional(obj, "applied_match_id", f"{_MATCH}|-?")
    return Ack(
        _match(obj, "command_id", _COMMAND_ID),
        _enum(obj, "state", ACK_STATES),
        _match(obj, "reason", _CODE),
    )


def parse_sync(raw: Any, pool: MapPool) -> SyncRequest:
    obj = _obj(raw)
    if set(obj) != _TOP_KEYS:
        raise ProtocolError("unexpected or missing top-level key")
    _version(obj)
    host_id = _match(obj, "host_id", r"[a-z0-9-]{1,32}")
    _str(obj, "agent_version", 32)
    _time(obj, "sent_at")
    link = _obj(obj["link"])
    snapshot = obj["snapshot"]
    return SyncRequest(
        host_id=host_id,
        link_state=_enum(link, "state", LINK_STATES),
        link_detail=_str(link, "detail"),
        snapshot=None if snapshot is None else _snapshot(snapshot, host_id, pool),
        events=tuple(_event(e, pool) for e in _list(obj["events"], MAX_EVENTS)),
        acks=tuple(_ack(a) for a in _list(obj["acks"], MAX_ACKS)),
    )


def build_response(
    now: float, event_ids: list[str], acks: list[Ack], commands: list[dict[str, Any]]
) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "server_time": iso_time(now),
        "accepted_event_ids": event_ids,
        "accepted_acks": [{"command_id": a.command_id, "state": a.state} for a in acks],
        "commands": commands,
    }
