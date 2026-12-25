"""All controller rules. Time comes from an injected clock (epoch seconds).

Every method is synchronous and called from one event loop, so no locking is needed.
"""

import json
import logging
import secrets
import sqlite3
from collections.abc import Callable
from dataclasses import asdict, dataclass

from . import voting
from .maps import MapPool
from .protocol import (
    ACTIVE_PHASES,
    Ack,
    Event,
    Player,
    Snapshot,
    SyncRequest,
    build_response,
    iso_time,
)
from .store import Store

log = logging.getLogger(__name__)

COMMAND_GRACE = 60  # set_next_map lives this long past the end of the round
RESTART_TTL = 30
ACCEPTED_GRACE = 120  # an accepted command waits for the map to load before "applied"
PRUNE_EVERY = 3600
_TERMINAL = ("applied", "rejected", "expired")
_RANK = {"pending": 0, "accepted": 1, "applied": 2, "rejected": 2, "expired": 2}
_ALERT_CODES = ("game_stalled", "relaunch_attempt", "relaunch_gave_up", "map_change_failed")


@dataclass(frozen=True)
class Settings:
    host_id: str
    stale_after: int = 15
    offline_after: int = 60
    vote_candidates: int = 3
    vote_close_seconds: int = 30
    recent_maps: int = 3
    history_days: int = 90


@dataclass(frozen=True)
class Notification:
    kind: str  # poll_opened, poll_closed, outcome, map_changed, alert
    key: str
    detail: str = ""


@dataclass(frozen=True)
class PollView:
    match_id: str
    state: str  # open or closed
    candidates: tuple[str, ...]
    counts: dict[str, int]
    winner: str | None
    actual_map: str | None
    note: str | None  # cancelled, superseded, round_aborted
    outcome: str | None
    message_id: int | None


@dataclass(frozen=True)
class StatusView:
    freshness: str  # live, stale or offline
    age: int | None  # seconds since the last new snapshot
    seen_at: float | None
    link_state: str | None
    snapshot: Snapshot | None
    poll: PollView | None


@dataclass(frozen=True)
class RotationView:
    current: str | None
    next_map: str | None
    recent: tuple[str, ...]
    status: StatusView


def _split(match_id: str) -> tuple[str, int]:
    boot, number = match_id.rsplit("-", 1)
    return boot, int(number)


def _decode_snapshot(text: str) -> Snapshot:
    data = json.loads(text)
    data["players"] = tuple(Player(**p) for p in data["players"])
    return Snapshot(**data)


class Core:
    def __init__(
        self, store: Store, pool: MapPool, settings: Settings, clock: Callable[[], float]
    ) -> None:
        self.store = store
        self.pool = pool
        self.settings = settings
        self.clock = clock
        self._outbox: dict[tuple[str, str], Notification] = {}
        self._last_prune = 0.0

    def _notify(self, kind: str, key: str, detail: str = "") -> None:
        # Coalesced: only the latest notification per (kind, key) is kept.
        self._outbox[(kind, key)] = Notification(kind, key, detail)

    def drain_notifications(self) -> list[Notification]:
        items = list(self._outbox.values())
        self._outbox.clear()
        return items

    # --- ingest -------------------------------------------------------

    def handle_sync(self, request: SyncRequest) -> dict[str, object]:
        now = self.clock()
        with self.store.transaction():
            self._ingest_link(request, now)
            for ack in request.acks:
                self._apply_ack(ack, now)
            for event in request.events:
                self._apply_event(event, now)
            if request.snapshot is not None:
                self._ingest_snapshot(request.snapshot, now)
            # Polls are settled only after everything is in, so that a backlog holding both
            # the end of one round and the start of the next never issues a stale command.
            self._settle_polls(now)
            self._open_poll(now)
            self._expire(now)
            self._check_freshness(now)
            commands = self._pending_commands()
        return build_response(
            now, [e.event_id for e in request.events], list(request.acks), commands
        )

    def _host(self) -> sqlite3.Row | None:
        return self.store.one("SELECT * FROM host_state WHERE host_id=?", (self.settings.host_id,))

    def _snapshot(self) -> Snapshot | None:
        row = self._host()
        if row is None or row["snapshot"] is None:
            return None
        return _decode_snapshot(row["snapshot"])

    def _ingest_link(self, request: SyncRequest, now: float) -> None:
        self.store.run(
            "INSERT INTO host_state (host_id, last_contact, link_state, link_detail) "
            "VALUES (?,?,?,?) ON CONFLICT(host_id) DO UPDATE SET "
            "last_contact=excluded.last_contact, link_state=excluded.link_state, "
            "link_detail=excluded.link_detail",
            (self.settings.host_id, now, request.link_state, request.link_detail),
        )

    def _ingest_snapshot(self, snapshot: Snapshot, now: float) -> None:
        old = self._snapshot()
        if old and old.boot_id == snapshot.boot_id and snapshot.sequence <= old.sequence:
            return
        self.store.run(
            "UPDATE host_state SET boot_id=?, snapshot=?, received_at=? WHERE host_id=?",
            (snapshot.boot_id, json.dumps(asdict(snapshot)), now, self.settings.host_id),
        )
        if snapshot.match_id and snapshot.phase in ACTIVE_PHASES:
            self._see_match(snapshot.match_id, snapshot.map_id, now)

    def _see_match(self, match_id: str, map_id: str | None, now: float) -> None:
        boot, number = _split(match_id)
        self.store.run(
            "INSERT INTO matches (match_id, boot_id, number, map, started) VALUES (?,?,?,?,?) "
            "ON CONFLICT(match_id) DO UPDATE SET map=COALESCE(matches.map, excluded.map)",
            (match_id, boot, number, map_id, now),
        )

    def _apply_event(self, event: Event, now: float) -> None:
        if not self.store.add_event(
            event.event_id, event.type, event.match_id, event.payload, event.observed_at, now
        ):
            return
        if event.type == "round_start" and event.match_id:
            self._see_match(event.match_id, str(event.payload["map_id"]), now)
        elif event.type == "round_end" and event.match_id:
            self._see_match(event.match_id, None, now)
            outcome, reason = str(event.payload["outcome"]), str(event.payload["reason"])
            self.store.run(
                "UPDATE matches SET ended=?, outcome=?, reason=? WHERE match_id=?",
                (now, outcome, reason, event.match_id),
            )
            if outcome == "aborted":
                self._withdraw_command(event.match_id, now)
            self._notify("outcome", event.match_id, outcome)
        elif event.type == "map_loaded":
            self._record_actual_map(event, str(event.payload["map_id"]), now)
        elif event.type == "error" and event.payload["code"] in _ALERT_CODES:
            self._notify("alert", str(event.payload["code"]), str(event.payload["code"]))

    def _withdraw_command(self, match_id: str, now: float) -> None:
        """A round turned out to be aborted after its poll had already closed."""
        changed = self.store.run(
            "UPDATE commands SET state='rejected', reason='round_aborted' "
            "WHERE match_id=? AND type='set_next_map' AND state='pending'",
            (match_id,),
        )
        if changed:
            self.store.run(
                "UPDATE polls SET note='round_aborted', updated_at=? WHERE match_id=?",
                (now, match_id),
            )

    def _record_actual_map(self, event: Event, map_id: str, now: float) -> None:
        number = _split(event.match_id)[1] if event.match_id else None
        row = self.store.one(
            "SELECT p.match_id, p.winner FROM polls p JOIN matches m USING (match_id) "
            "WHERE p.state='closed' AND p.winner IS NOT NULL AND p.actual_map IS NULL "
            "AND p.note IS NULL AND m.boot_id=? AND (? IS NULL OR m.number=?) "
            "ORDER BY m.number DESC LIMIT 1",
            (event.boot_id, number, number),
        )
        if row is None:
            return
        self.store.run(
            "UPDATE polls SET actual_map=?, updated_at=? WHERE match_id=?",
            (map_id, now, row["match_id"]),
        )
        self._notify("map_changed", row["match_id"], map_id)

    def _apply_ack(self, ack: Ack, now: float) -> None:
        row = self.store.one("SELECT state FROM commands WHERE id=?", (ack.command_id,))
        if row is None or _RANK[ack.state] <= _RANK[row["state"]]:
            return
        self.store.run(
            "UPDATE commands SET state=?, reason=? WHERE id=?",
            (ack.state, ack.reason, ack.command_id),
        )
        self.store.run("UPDATE polls SET updated_at=? WHERE command_id=?", (now, ack.command_id))

    # --- polls --------------------------------------------------------

    def _superseded(self, match_id: str) -> bool:
        boot, number = _split(match_id)
        host = self._host()
        if host is not None and host["boot_id"] not in (None, boot):
            return True
        newer = self.store.one("SELECT 1 FROM matches WHERE boot_id=? AND number>?", (boot, number))
        return newer is not None

    def _settle_polls(self, now: float) -> None:
        snapshot = self._snapshot()
        for poll in self.store.all("SELECT match_id FROM polls WHERE state='open'"):
            match_id = poll["match_id"]
            match = self.store.one("SELECT * FROM matches WHERE match_id=?", (match_id,))
            current = snapshot if snapshot and snapshot.match_id == match_id else None
            if match is not None and match["outcome"] == "aborted":
                self._close_poll(match_id, now, note="cancelled")
            elif self._superseded(match_id):
                self._close_poll(match_id, now, note="superseded")
            elif (match is not None and match["ended"] is not None) or (
                current and current.phase == "ENDING"
            ):
                self._close_poll(match_id, now, remaining=0)
            elif (
                current
                and current.phase in ACTIVE_PHASES
                and current.seconds_remaining <= self.settings.vote_close_seconds
            ):
                self._close_poll(match_id, now, remaining=current.seconds_remaining)

    def _close_poll(
        self, match_id: str, now: float, remaining: int = 0, note: str | None = None
    ) -> None:
        winner: str | None = None
        command_id: str | None = None
        if note != "cancelled":
            row = self.store.one("SELECT candidates FROM polls WHERE match_id=?", (match_id,))
            assert row is not None
            votes = self.store.all("SELECT map_id FROM votes WHERE match_id=?", (match_id,))
            winner = voting.tally(
                json.loads(row["candidates"]),
                [v["map_id"] for v in votes],
                self.pool.ids,
                self._last_played(),
                self.pool.fallback,
            )
        if note is None:
            assert winner is not None
            command_id = self._add_command(
                "set_next_map",
                {"map_id": winner},
                match_id,
                now + remaining + COMMAND_GRACE,
                "vote",
                now,
            )
        self.store.run(
            "UPDATE polls SET state='closed', winner=?, note=?, command_id=?, closed_at=?, "
            "updated_at=? WHERE match_id=? AND state='open'",
            (winner, note, command_id, now, now, match_id),
        )
        self._notify("poll_closed", match_id, winner or "")

    def _last_played(self) -> dict[str, float]:
        rows = self.store.all(
            "SELECT map, MAX(rowid) AS latest FROM matches WHERE map IS NOT NULL GROUP BY map"
        )
        return {r["map"]: float(r["latest"]) for r in rows}

    def _recent_maps(self, current: str | None) -> list[str]:
        """Distinct maps most recently played before the current one, newest first."""
        played = self._last_played()
        ordered = sorted(played, key=lambda m: played[m], reverse=True)
        return [m for m in ordered if m != current][: self.settings.recent_maps]

    def _open_poll(self, now: float) -> None:
        snapshot = self._snapshot()
        if (
            snapshot is None
            or snapshot.match_id is None
            or snapshot.phase not in ACTIVE_PHASES
            or snapshot.seconds_remaining <= self.settings.vote_close_seconds
        ):
            return
        match_id = snapshot.match_id
        match = self.store.one("SELECT ended FROM matches WHERE match_id=?", (match_id,))
        if (match is not None and match["ended"] is not None) or self._superseded(match_id):
            return
        if self.store.one("SELECT 1 FROM polls WHERE match_id=?", (match_id,)):
            return
        candidates = voting.choose_candidates(
            self.pool.ids,
            snapshot.map_id,
            self._recent_maps(snapshot.map_id),
            self._last_played(),
            self.settings.vote_candidates,
        )
        self.store.run(
            "INSERT INTO polls (match_id, candidates, state, opened_at, updated_at) "
            "VALUES (?,?,'open',?,?)",
            (match_id, json.dumps(candidates), now, now),
        )
        self._notify("poll_opened", match_id)

    def cast_vote(self, user_id: int, match_id: str, map_id: str) -> str:
        """Return ok, changed, closed or bad_map."""
        with self.store.transaction():
            poll = self.store.one("SELECT * FROM polls WHERE match_id=?", (match_id,))
            if poll is None or poll["state"] != "open":
                return "closed"
            if map_id not in json.loads(poll["candidates"]) or map_id not in self.pool.names:
                return "bad_map"
            had = self.store.one(
                "SELECT 1 FROM votes WHERE match_id=? AND user_id=?", (match_id, user_id)
            )
            now = self.clock()
            self.store.run(
                "INSERT OR REPLACE INTO votes VALUES (?,?,?,?)", (match_id, user_id, map_id, now)
            )
            self.store.run("UPDATE polls SET updated_at=? WHERE match_id=?", (now, match_id))
        return "changed" if had else "ok"

    # --- commands -----------------------------------------------------

    def _add_command(
        self,
        kind: str,
        args: dict[str, str],
        match_id: str,
        expires: float,
        actor: str,
        now: float,
    ) -> str:
        command_id = "c_" + secrets.token_hex(8)
        self.store.run(
            "INSERT INTO commands (id, type, args, match_id, boot_id, state, created_at, "
            "expires_at, issued_by) VALUES (?,?,?,?,?,'pending',?,?,?)",
            (
                command_id,
                kind,
                json.dumps(args),
                match_id,
                _split(match_id)[0],
                now,
                expires,
                actor,
            ),
        )
        return command_id

    def _pending_commands(self) -> list[dict[str, object]]:
        rows = self.store.all("SELECT * FROM commands WHERE state='pending' ORDER BY rowid")
        return [
            {
                "command_id": r["id"],
                "host_id": self.settings.host_id,
                "boot_id": r["boot_id"],
                "match_id": r["match_id"],
                "type": r["type"],
                "arguments": json.loads(r["args"]),
                "expires_at": iso_time(r["expires_at"]),
            }
            for r in rows
        ]

    def request_restart(self, actor: str) -> str:
        """Return ok, not_live, not_running or already_pending. Callers check admin rights."""
        now = self.clock()
        with self.store.transaction():
            self._expire(now)
            status = self.status_view()
            snapshot = status.snapshot
            if status.freshness != "live" or snapshot is None:
                result = "not_live"
            elif snapshot.match_id is None or snapshot.phase not in ACTIVE_PHASES:
                result = "not_running"
            elif self.store.one(
                "SELECT 1 FROM commands WHERE type='restart_round' "
                "AND state IN ('pending','accepted')"
            ):
                result = "already_pending"
            else:
                self._add_command(
                    "restart_round", {}, snapshot.match_id, now + RESTART_TTL, actor, now
                )
                result = "ok"
            self.store.audit(now, actor, "restart_round", result)
        return result

    def audit(self, actor: str, action: str, detail: str) -> None:
        with self.store.transaction():
            self.store.audit(self.clock(), actor, action, detail)

    def _expire(self, now: float) -> None:
        for row in self.store.all(
            "SELECT id, state, expires_at FROM commands WHERE state NOT IN (?,?,?)", _TERMINAL
        ):
            grace = ACCEPTED_GRACE if row["state"] == "accepted" else 0
            if now > row["expires_at"] + grace:
                self.store.run(
                    "UPDATE commands SET state='expired', reason='expired' WHERE id=?",
                    (row["id"],),
                )
                self.store.run("UPDATE polls SET updated_at=? WHERE command_id=?", (now, row["id"]))

    # --- freshness and housekeeping -----------------------------------

    def _freshness(self, row: sqlite3.Row | None, now: float) -> str:
        if (
            row is None
            or row["last_contact"] is None
            or now - row["last_contact"] >= self.settings.offline_after
            or row["link_state"] == "host_offline"
        ):
            return "offline"
        received = row["received_at"]
        if (
            row["link_state"] == "ok"
            and received is not None
            and now - received <= self.settings.stale_after
        ):
            return "live"
        return "stale"

    def _check_freshness(self, now: float) -> None:
        state = self._freshness(self._host(), now)
        previous = self.store.get_meta("freshness")
        if state == previous:
            return
        self.store.set_meta("freshness", state)
        # Stale blips are not worth a message; going offline and coming back are.
        if state == "offline" and previous is not None:
            self.store.set_meta("was_offline", "1")
            self._notify("alert", "freshness", "offline")
        elif state == "live" and self.store.get_meta("was_offline") == "1":
            self.store.set_meta("was_offline", "0")
            self._notify("alert", "freshness", "live")

    def tick(self) -> None:
        now = self.clock()
        with self.store.transaction():
            self._expire(now)
            self._check_freshness(now)
            if now - self._last_prune >= PRUNE_EVERY:
                self._last_prune = now
                self.store.prune(now - self.settings.history_days * 86400)

    # --- views --------------------------------------------------------

    def _poll_view(self, row: sqlite3.Row) -> PollView:
        candidates = tuple(json.loads(row["candidates"]))
        votes = [
            v["map_id"]
            for v in self.store.all("SELECT map_id FROM votes WHERE match_id=?", (row["match_id"],))
        ]
        match = self.store.one("SELECT outcome FROM matches WHERE match_id=?", (row["match_id"],))
        return PollView(
            match_id=row["match_id"],
            state=row["state"],
            candidates=candidates,
            counts={m: votes.count(m) for m in candidates},
            winner=row["winner"],
            actual_map=row["actual_map"],
            note=row["note"],
            outcome=None if match is None else match["outcome"],
            message_id=row["message_id"],
        )

    def polls_to_publish(self, window: float = 3600) -> list[PollView]:
        """Open polls, and recently changed closed polls that already have a message."""
        rows = self.store.all(
            "SELECT * FROM polls WHERE state='open' "
            "OR (message_id IS NOT NULL AND updated_at>=?) ORDER BY opened_at",
            (self.clock() - window,),
        )
        return [self._poll_view(r) for r in rows]

    def set_message_id(self, match_id: str, message_id: int | None) -> None:
        self.store.run("UPDATE polls SET message_id=? WHERE match_id=?", (message_id, match_id))

    def status_view(self) -> StatusView:
        now = self.clock()
        row = self._host()
        snapshot = self._snapshot()
        received = None if row is None else row["received_at"]
        poll = None
        if snapshot and snapshot.match_id:
            found = self.store.one("SELECT * FROM polls WHERE match_id=?", (snapshot.match_id,))
            poll = None if found is None else self._poll_view(found)
        return StatusView(
            freshness=self._freshness(row, now),
            age=None if received is None else max(0, int(now - received)),
            seen_at=received,
            link_state=None if row is None else row["link_state"],
            snapshot=snapshot,
            poll=poll,
        )

    def players_view(self) -> StatusView:
        return self.status_view()

    def rotation_view(self) -> RotationView:
        status = self.status_view()
        snapshot = status.snapshot
        current = snapshot.map_id if snapshot else None
        next_map = snapshot.next_map if snapshot else None
        if next_map is None and status.poll is not None and status.poll.note is None:
            next_map = status.poll.winner
        return RotationView(current, next_map, tuple(self._recent_maps(current)), status)
