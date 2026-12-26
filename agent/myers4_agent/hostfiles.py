"""Status and command files of docs/protocol.md section 2, and their protocol JSON forms."""

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_MAPS = json.loads(
    (Path(__file__).resolve().parents[2] / "shared" / "maps.json").read_text("utf-8")
)
MAP_IDS: frozenset[str] = frozenset(entry["id"] for entry in _MAPS["maps"])
FALLBACK_MAP: str = _MAPS["fallback"]

PHASES = ("IDLE", "GRACE", "HUNT", "LAST_HUMAN", "ENDING")
ROLES = ("hunter", "human", "eliminated", "spectator")
HEALTH = ("ok", "degraded", "paused")
OUTCOMES = ("humans_win", "hunter_win", "draw", "aborted")
ACK_STATES = ("accepted", "applied", "rejected")

BOOT_ID = re.compile(r"b[0-9]{1,9}")
MATCH_ID = re.compile(r"b[0-9]{1,9}-[0-9]{1,9}")
COMMAND_ID = re.compile(r"[A-Za-z0-9_-]{1,40}")
_CODE = re.compile(r"[a-z0-9_]{1,40}")
_NUMBER = re.compile(r"[0-9]{1,9}")
_MAX_ENTRIES = 32


@dataclass(frozen=True)
class PlayerRole:
    name: str
    role: str
    alive: bool
    is_bot: bool


@dataclass(frozen=True)
class ModEvent:
    number: int
    type: str
    match_id: str | None
    payload: dict[str, Any]


@dataclass(frozen=True)
class ModAck:
    command_id: str
    state: str
    reason: str
    match_id: str | None


@dataclass(frozen=True)
class HostStatus:
    boot_id: str
    sequence: int
    match_id: str | None
    phase: str
    map_id: str
    mode: str
    seconds_remaining: int
    human_count: int
    bot_count: int
    next_map: str | None
    health: str
    health_detail: str
    players: tuple[PlayerRole, ...]
    events: tuple[ModEvent, ...]
    acks: tuple[ModAck, ...]


def clean_name(name: str) -> str:
    # Controls go first so that removing them cannot join up a new colour code.
    name = "".join(char for char in name if char.isprintable())
    previous = None
    while previous != name:
        previous, name = name, re.sub(r"\^[0-9]", "", name)
    return name[:32]


def _number(text: str) -> int:
    if not _NUMBER.fullmatch(text):
        raise ValueError("not a number")
    return int(text)


def _one_of(text: str, allowed: tuple[str, ...] | frozenset[str]) -> str:
    if text not in allowed:
        raise ValueError("unexpected value")
    return text


def _match(text: str) -> str | None:
    if text == "-":
        return None
    if not MATCH_ID.fullmatch(text):
        raise ValueError("bad match id")
    return text


def _code(text: str) -> str:
    if text == "-":
        return ""
    if not _CODE.fullmatch(text):
        raise ValueError("bad code")
    return text


def _payload(kind: str, text: str) -> dict[str, Any]:
    if kind == "host_ready":
        return {}
    if kind in ("player_join", "player_leave"):
        return {"name": clean_name(text)}
    if kind == "round_start":
        map_id, humans, bots = text.split(",")
        return {
            "map_id": _one_of(map_id, MAP_IDS),
            "human_count": _number(humans),
            "bot_count": _number(bots),
        }
    if kind == "round_end":
        outcome, reason, duration = text.split(",")
        return {
            "outcome": _one_of(outcome, OUTCOMES),
            "reason": _code(reason),
            "duration_seconds": _number(duration),
        }
    if kind == "map_loaded":
        return {"map_id": _one_of(text, MAP_IDS)}
    if kind == "error":
        return {"code": _code(text)}
    raise ValueError("unknown event type")


def _player(text: str) -> PlayerRole:
    role, alive, is_bot, name = text.split("|", 3)
    return PlayerRole(
        clean_name(name),
        _one_of(role, ROLES),
        _one_of(alive, ("0", "1")) == "1",
        _one_of(is_bot, ("0", "1")) == "1",
    )


def _event(text: str) -> ModEvent:
    number, kind, match_id, payload = text.split("|", 3)
    return ModEvent(_number(number), kind, _match(match_id), _payload(kind, payload))


def _ack(text: str) -> ModAck:
    command_id, state, reason, match_id = text.split("|", 3)
    if not COMMAND_ID.fullmatch(command_id):
        raise ValueError("bad command id")
    return ModAck(command_id, _one_of(state, ACK_STATES), _code(reason), _match(match_id))


def parse_status(data: bytes) -> HostStatus | None:
    """Return None for anything torn or invalid. A bad event or ack line is only skipped."""
    # The Xbox CRT writes text-mode fs_writeline records with CRLF.
    # Normalize paired line terminators only; retain strict sentinel checks.
    lines = data.replace(b"\r\n", b"\n").decode("latin-1").split("\n")
    while lines and not lines[-1]:
        lines.pop()
    if len(lines) < 3 or lines[0] != "M4STATUS=1":
        return None
    values: dict[str, str] = {}
    repeated: dict[str, list[str]] = {"p": [], "ev": [], "ack": []}
    for line in lines[1:-1]:
        key, separator, value = line.partition("=")
        if not separator:
            continue
        if key in repeated:
            repeated[key].append(value)
        else:
            values[key] = value
    if lines[-1] != f"end={values.get('seq')}":
        return None

    events: list[ModEvent] = []
    acks: list[ModAck] = []
    for text in repeated["ev"][-_MAX_ENTRIES:]:
        try:
            events.append(_event(text))
        except ValueError:
            continue
    for text in repeated["ack"][-_MAX_ENTRIES:]:
        try:
            acks.append(_ack(text))
        except ValueError:
            continue
    try:
        boot = values["boot"]
        if not BOOT_ID.fullmatch(boot):
            return None
        next_map = values["next"]
        return HostStatus(
            boot_id=boot,
            sequence=_number(values["seq"]),
            match_id=_match(values["match"]),
            phase=_one_of(values["phase"], PHASES),
            map_id=_one_of(values["map"], MAP_IDS),
            mode=_code(values["mode"]),
            seconds_remaining=_number(values["left"]),
            human_count=_number(values["humans"]),
            bot_count=_number(values["bots"]),
            next_map=None if next_map == "-" else _one_of(next_map, MAP_IDS),
            health=_one_of(values["health"], HEALTH),
            health_detail=_code(values["detail"]),
            players=tuple(_player(text) for text in repeated["p"][:_MAX_ENTRIES]),
            events=tuple(events),
            acks=tuple(acks),
        )
    except (KeyError, ValueError):
        return None


def snapshot_json(status: HostStatus, host_id: str, observed_at: str) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "host_id": host_id,
        "boot_id": status.boot_id,
        "sequence": status.sequence,
        "observed_at": observed_at,
        "match_id": status.match_id,
        "phase": status.phase,
        "map_id": status.map_id,
        "mode": status.mode,
        "seconds_remaining": status.seconds_remaining,
        "human_count": status.human_count,
        "bot_count": status.bot_count,
        "next_map": status.next_map,
        "player_roles": [
            {"name": p.name, "role": p.role, "alive": p.alive, "is_bot": p.is_bot}
            for p in status.players
        ],
        "health": status.health,
        "health_detail": status.health_detail,
    }


def event_json(boot_id: str, event: ModEvent, observed_at: str) -> dict[str, Any]:
    return {
        "event_id": f"{boot_id}-e{event.number}",
        "boot_id": boot_id,
        "sequence": event.number,
        "match_id": event.match_id,
        "type": event.type,
        "payload": event.payload,
        "observed_at": observed_at,
    }


def render_command(command: Mapping[str, Any]) -> bytes:
    """Render a set_next_map or restart_round command. Raises ValueError on unsafe fields."""
    command_id, boot, match_id = command["command_id"], command["boot_id"], command["match_id"]
    kind = command["type"]
    if not (
        COMMAND_ID.fullmatch(command_id)
        and BOOT_ID.fullmatch(boot or "")
        and (match_id is None or MATCH_ID.fullmatch(match_id))
    ):
        raise ValueError("bad command identifiers")
    lines = [
        "M4CMD=1",
        f"id={command_id}",
        f"boot={boot}",
        f"match={match_id or '-'}",
        f"type={_one_of(kind, ('set_next_map', 'restart_round'))}",
    ]
    if kind == "set_next_map":
        lines.append(f"map={_one_of(command['arguments'].get('map_id'), MAP_IDS)}")
    lines.append(f"end={command_id}")
    return ("\n".join(lines) + "\n").encode("ascii")


def render_none() -> bytes:
    return b"M4CMD=1\nid=none\ntype=none\nend=none\n"


class StatusTracker:
    """Choose the newest status from the two alternating files.

    The first sight of a file is only a baseline: it may be left over from an earlier run,
    so nothing counts as new until a file is seen to change.
    """

    def __init__(self) -> None:
        self._seen: dict[int, tuple[str, int]] = {}
        self._current: tuple[str, int] | None = None

    def update(self, statuses: Mapping[int, HostStatus]) -> HostStatus | None:
        changed: list[HostStatus] = []
        for slot, status in statuses.items():
            key = (status.boot_id, status.sequence)
            if slot in self._seen and self._seen[slot] != key:
                changed.append(status)
            self._seen[slot] = key
        if not changed:
            return None
        best = max(changed, key=lambda s: s.sequence)
        current = self._current
        if current and current[0] == best.boot_id and best.sequence <= current[1]:
            return None
        self._current = (best.boot_id, best.sequence)
        return best
