"""Plain-text rendering and pure helpers for Discord. No discord import."""

import re

from .core import PollView, RotationView, StatusView
from .maps import MapPool
from .protocol import Player

ZWSP = "\u200b"
LIMIT = 1900
_MARKDOWN = re.compile(r"([\\*_~`|<>\[\]()#\-])")
_CUSTOM_ID = re.compile(r"m4v:(b[0-9]{1,9}-[0-9]{1,9}):(mp_[a-z_]{1,32})")

_PHASES = {
    "IDLE": "Waiting for players",
    "GRACE": "Grace period",
    "HUNT": "Hunt",
    "LAST_HUMAN": "Last Human",
    "ENDING": "Round ending",
}
_ROLES = {
    "hunter": "Mike Myers",
    "human": "Human",
    "eliminated": "Eliminated",
    "spectator": "Spectator",
}
_OUTCOMES = {
    "humans_win": "Humans win",
    "hunter_win": "Mike Myers wins",
    "draw": "Draw",
    "aborted": "Round restarted",
}

HELP_TEXT = """**Myers4**: a private Call of Duty 4 game mode. One Mike Myers hunts the Humans.
`/status` current round, `/players` who is in it, `/rotation` maps.
`/vote` or the buttons on the poll message choose the next map.
`/restart` restarts the round (admins only, with confirmation).
Joining is by private invitation from the host. This bot cannot invite you or connect you, \
and no joining through Xbox Live is claimed."""


def escape(text: str) -> str:
    """Make untrusted text inert: no markdown, mentions or links."""
    cleaned = "".join(c for c in text if c.isprintable())
    cleaned = _MARKDOWN.sub(r"\\\1", cleaned)
    return cleaned.replace("@", "@" + ZWSP).replace("://", ":" + ZWSP + "//")


def custom_id(match_id: str, map_id: str) -> str:
    return f"m4v:{match_id}:{map_id}"


def parse_custom_id(value: str) -> tuple[str, str] | None:
    found = _CUSTOM_ID.fullmatch(value)
    return (found[1], found[2]) if found else None


def is_admin(
    user_id: int, role_ids: set[int], admin_users: frozenset[int], admin_roles: frozenset[int]
) -> bool:
    return user_id in admin_users or bool(role_ids & admin_roles)


def may_vote(role_ids: set[int], voter_role: int | None) -> bool:
    return voter_role is None or voter_role in role_ids


def _clock(seconds: int) -> str:
    return f"{seconds // 60}:{seconds % 60:02d}"


def freshness_line(status: StatusView) -> str:
    age = "never received" if status.age is None else f"last data {status.age} s ago"
    if status.freshness == "live":
        return f"Live ({age})"
    label = "STALE" if status.freshness == "stale" else "OFFLINE"
    reason = ""
    if status.link_state not in (None, "ok"):
        reason = f", {status.link_state.replace('_', ' ')}"
    return f"{label}{reason}: {age}. Anything below is the last known state, not live."


def status_text(status: StatusView, pool: MapPool) -> str:
    lines = [freshness_line(status)]
    s = status.snapshot
    if s is None:
        return "\n".join([*lines, "No game state has been received yet."])
    lines.append(f"Map: {pool.name(s.map_id)}")
    lines.append(f"Phase: {_PHASES[s.phase]}")
    if s.seconds_remaining:
        lines.append(f"Time left: {_clock(s.seconds_remaining)}")
    lines.append(f"Humans: {s.human_count}" + (f", bots: {s.bot_count}" if s.bot_count else ""))
    if s.next_map:
        lines.append(f"Next map: {pool.name(s.next_map)}")
    if s.health != "ok":
        detail = f" ({escape(s.health_detail)})" if s.health_detail else ""
        lines.append(f"Health: {s.health}{detail}")
    return "\n".join(lines)


def _player_line(player: Player) -> str:
    dead = "" if player.alive or player.role in ("eliminated", "spectator") else ", down"
    return f"• {escape(player.name)}: {_ROLES[player.role]}{dead}"


def players_text(status: StatusView) -> str:
    lines = [freshness_line(status)]
    players = status.snapshot.players if status.snapshot else ()
    lines.extend(_player_line(p) for p in players)
    if not players:
        lines.append("No players listed.")
    return "\n".join(lines)[:LIMIT]


def rotation_text(view: RotationView, pool: MapPool) -> str:
    lines = [freshness_line(view.status)]
    lines.append(f"Current map: {pool.name(view.current) if view.current else 'unknown'}")
    lines.append(f"Next map: {pool.name(view.next_map) if view.next_map else 'not decided'}")
    if view.recent:
        lines.append("Recently played: " + ", ".join(pool.name(m) for m in view.recent))
    lines.append("Pool: " + ", ".join(pool.name(m) for m in pool.ids))
    return "\n".join(lines)[:LIMIT]


def poll_text(poll: PollView, status: StatusView, pool: MapPool) -> str:
    """Stable for unchanged data, so that the message is edited only when something changes."""
    number = poll.match_id.rsplit("-", 1)[1]
    lines = [f"**Next map vote** (round {number})"]
    if poll.state == "open":
        lines.append("Voting is open until shortly before the round ends.")
        if status.freshness != "live":
            seen = f" since <t:{int(status.seen_at)}:R>" if status.seen_at else ""
            lines.append(f"Host data is {status.freshness.upper()}{seen}; this is not live.")
    for map_id in poll.candidates:
        lines.append(f"• {pool.name(map_id)}: {poll.counts.get(map_id, 0)}")
    if poll.state == "closed":
        if poll.note == "cancelled":
            lines.append("Cancelled: the round was restarted, so the map stays.")
        elif poll.note == "round_aborted":
            lines.append("The round was restarted, so no map change is sent.")
        elif poll.note == "superseded":
            lines.append("Closed too late: no map change was sent.")
        else:
            lines.append(f"Winner: {pool.name(poll.winner)}")
    if poll.outcome:
        lines.append(f"Result: {_OUTCOMES[poll.outcome]}")
    if poll.actual_map:
        if poll.actual_map == poll.winner:
            lines.append(f"Now playing: {pool.name(poll.actual_map)}")
        else:
            lines.append(
                f"Voted {pool.name(poll.winner)}, but {pool.name(poll.actual_map)} was loaded."
            )
    return "\n".join(lines)


def alert_text(detail: str) -> str:
    return {
        "offline": "The game host is offline.",
        "live": "The game host is live again.",
        "game_stalled": "The game appears to have stalled.",
        "relaunch_attempt": "The agent is trying to relaunch the game.",
        "relaunch_gave_up": "The agent gave up relaunching the game; the host needs attention.",
        "map_change_failed": "A map change failed.",
    }.get(detail, "The game host reported a problem.")


RESTART_REPLIES = {
    "ok": "Restart requested.",
    "not_live": "Not sent: the game host is not live.",
    "not_running": "Not sent: no round is running.",
    "already_pending": "A restart is already pending.",
}
VOTE_REPLIES = {
    "ok": "Vote recorded.",
    "changed": "Vote changed.",
    "closed": "That vote is closed.",
    "bad_map": "That map is not part of this vote.",
}
