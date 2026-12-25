"""SQLite persistence. No rules live here."""

import json
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

MIGRATIONS: tuple[tuple[str, ...], ...] = (
    (
        """CREATE TABLE host_state (
            host_id TEXT PRIMARY KEY, boot_id TEXT, snapshot TEXT, received_at REAL,
            last_contact REAL, link_state TEXT, link_detail TEXT)""",
        """CREATE TABLE events (
            event_id TEXT PRIMARY KEY, type TEXT NOT NULL, match_id TEXT, payload TEXT NOT NULL,
            observed_at TEXT NOT NULL, received_at REAL NOT NULL)""",
        """CREATE TABLE matches (
            match_id TEXT PRIMARY KEY, boot_id TEXT NOT NULL, number INTEGER NOT NULL, map TEXT,
            started REAL NOT NULL, ended REAL, outcome TEXT, reason TEXT)""",
        """CREATE TABLE polls (
            match_id TEXT PRIMARY KEY, candidates TEXT NOT NULL, state TEXT NOT NULL,
            winner TEXT, actual_map TEXT, note TEXT, opened_at REAL NOT NULL, closed_at REAL,
            updated_at REAL NOT NULL, command_id TEXT, message_id INTEGER)""",
        """CREATE TABLE votes (
            match_id TEXT NOT NULL REFERENCES polls(match_id) ON DELETE CASCADE,
            user_id INTEGER NOT NULL, map_id TEXT NOT NULL, cast_at REAL NOT NULL,
            PRIMARY KEY (match_id, user_id))""",
        """CREATE TABLE commands (
            id TEXT PRIMARY KEY, type TEXT NOT NULL, args TEXT NOT NULL, match_id TEXT,
            boot_id TEXT, state TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '',
            created_at REAL NOT NULL, expires_at REAL NOT NULL, issued_by TEXT NOT NULL)""",
        "CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
    ),
    (
        """CREATE TABLE audit (
            id INTEGER PRIMARY KEY, at REAL NOT NULL, actor TEXT NOT NULL,
            action TEXT NOT NULL, detail TEXT NOT NULL)""",
        "CREATE INDEX events_received ON events(received_at)",
        "CREATE INDEX commands_state ON commands(state)",
    ),
)

MAX_EVENTS = 20000


class Store:
    def __init__(self, path: Path | str) -> None:
        self.db = sqlite3.connect(path, isolation_level=None, timeout=5.0)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA busy_timeout=5000")
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self._migrate()

    def _migrate(self) -> None:
        version = int(self.db.execute("PRAGMA user_version").fetchone()[0])
        if version > len(MIGRATIONS):
            raise RuntimeError("database was written by a newer version")
        for number, statements in enumerate(MIGRATIONS[version:], start=version + 1):
            with self.transaction():
                for statement in statements:
                    self.db.execute(statement)
                self.db.execute(f"PRAGMA user_version={number}")

    @contextmanager
    def transaction(self) -> Iterator[None]:
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        self.db.execute("COMMIT")

    def close(self) -> None:
        self.db.close()

    def one(self, sql: str, args: Sequence[Any] = ()) -> sqlite3.Row | None:
        row: sqlite3.Row | None = self.db.execute(sql, args).fetchone()
        return row

    def all(self, sql: str, args: Sequence[Any] = ()) -> list[sqlite3.Row]:
        return self.db.execute(sql, args).fetchall()

    def run(self, sql: str, args: Sequence[Any] = ()) -> int:
        return self.db.execute(sql, args).rowcount

    def get_meta(self, key: str) -> str | None:
        row = self.one("SELECT value FROM meta WHERE key=?", (key,))
        return None if row is None else str(row["value"])

    def set_meta(self, key: str, value: str) -> None:
        self.run(
            "INSERT INTO meta VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )

    def add_event(
        self,
        event_id: str,
        kind: str,
        match_id: str | None,
        payload: dict[str, str | int],
        observed_at: str,
        now: float,
    ) -> bool:
        """Return False for a duplicate."""
        return bool(
            self.run(
                "INSERT OR IGNORE INTO events VALUES (?,?,?,?,?,?)",
                (event_id, kind, match_id, json.dumps(payload), observed_at, now),
            )
        )

    def audit(self, now: float, actor: str, action: str, detail: str) -> None:
        self.run(
            "INSERT INTO audit (at, actor, action, detail) VALUES (?,?,?,?)",
            (now, actor, action, detail),
        )

    def prune(self, cutoff: float) -> None:
        self.run("DELETE FROM events WHERE received_at<?", (cutoff,))
        self.run(
            "DELETE FROM events WHERE rowid <= (SELECT MAX(rowid) FROM events) - ?", (MAX_EVENTS,)
        )
        self.run("DELETE FROM polls WHERE state='closed' AND updated_at<?", (cutoff,))
        self.run("DELETE FROM matches WHERE started<?", (cutoff,))
        self.run("DELETE FROM commands WHERE expires_at<?", (cutoff,))
        self.run("DELETE FROM audit WHERE at<?", (cutoff,))


def backup_database(source: Path, destination: Path) -> None:
    """Online backup; safe while the controller is running."""
    if not source.is_file():
        raise FileNotFoundError("database does not exist")
    if destination.resolve() == source.resolve():
        raise ValueError("backup destination is the live database")
    src = sqlite3.connect(source, timeout=5.0)
    try:
        dst = sqlite3.connect(destination)
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
