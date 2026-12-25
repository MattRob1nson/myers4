"""Drives the real mod scripts in the simulated engine for the tests."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

from gscvm.engine import Engine, Player

REPO = Path(__file__).resolve().parents[2]
MOD = REPO / "mod" / "myers4"
STUBS = REPO / "tests" / "stubs"
SHIPPED_CONFIG = (REPO / "mod" / "config" / "myers4.cfg").read_text()
STATUS_FILES = ("io/status0.txt", "io/status1.txt")


def config_text(overrides: dict[str, object]) -> str:
    lines = dict(line.split("=", 1) for line in SHIPPED_CONFIG.splitlines())
    lines.update({key: str(value) for key, value in overrides.items()})
    return "".join(f"{key}={value}\n" for key, value in lines.items())


def parse_status(text: str) -> dict[str, Any] | None:
    """Parse a status file as docs/protocol.md section 2.1 describes; None if invalid."""
    lines = [line for line in text.split("\n") if line]
    if not lines or lines[0] != "M4STATUS=1":
        return None
    status: dict[str, Any] = {"p": [], "ev": [], "ack": [], "keys": []}
    for line in lines[1:]:
        key, value = line.split("=", 1)
        if key == "p":
            status["p"].append(tuple(value.split("|", 3)))
        elif key == "ev":
            status["ev"].append(tuple(value.split("|", 3)))
        elif key == "ack":
            status["ack"].append(tuple(value.split("|", 3)))
        else:
            status["keys"].append(key)
            status[key] = value
    if status.get("end") != status.get("seq") or not lines[-1].startswith("end="):
        return None
    return status


class World:
    def __init__(
        self,
        *,
        dvars: dict[str, str] | None = None,
        files: dict[str, str] | None = None,
        mapname: str = "mp_crash",
        **config: object,
    ) -> None:
        config = {"grace_seconds": 5, "intermission_seconds": 2, **config}
        self.files = {"config/myers4.cfg": config_text(config), **(files or {})}
        self.engine = Engine([MOD, STUBS], files=self.files, dvars=dvars, mapname=mapname)
        self.events: dict[int, tuple[str, ...]] = {}
        self.engine.start_level()
        self.host = self.engine.connect("Host")
        self.run(0.5)

    # --- time --------------------------------------------------------------

    def run(self, seconds: float) -> None:
        for _ in range(round(seconds * 20)):
            self.engine.frame()
            self._collect()

    def until(self, condition: Callable[[], object], timeout: float = 60) -> None:
        for _ in range(round(timeout * 20)):
            if condition():
                return
            self.run(0.05)
        raise AssertionError(f"timed out in phase {self.phase}")

    def wait_phase(self, phase: str, timeout: float = 60) -> None:
        self.until(lambda: self.phase == phase, timeout)

    # --- state -------------------------------------------------------------

    @property
    def phase(self) -> str:
        return str(self.engine.level.m4.phase)

    def player(self, name: str) -> Player:
        return next(p for p in self.engine.players if p.name == name)

    def bots(self) -> list[Player]:
        return [p for p in self.engine.players if p.isbot]

    def hunter(self) -> Player:
        return next(p for p in self.engine.players if p.fields.get("m4_role") == "hunter")

    def humans(self) -> list[Player]:
        return [p for p in self.engine.players if p.fields.get("m4_role") == "human"]

    def status(self) -> dict[str, Any]:
        parsed = [parse_status(self.files[f]) for f in STATUS_FILES if f in self.files]
        return max((s for s in parsed if s), key=lambda s: int(s["seq"]))

    def _collect(self) -> None:
        for name in STATUS_FILES:
            parsed = parse_status(self.files.get(name, ""))
            for number, *rest in parsed["ev"] if parsed else []:
                self.events[int(number)] = tuple(rest)

    def payloads(self, kind: str) -> list[str]:
        return [e[2] for _, e in sorted(self.events.items()) if e[0] == kind]

    def results(self) -> list[tuple[str, str]]:
        return [tuple(p.split(",")[:2]) for p in self.payloads("round_end")]  # type: ignore[misc]

    def ack(self, command_id: str) -> tuple[str, str]:
        found = [a for a in self.status()["ack"] if a[0] == command_id]
        assert len(found) == 1, found
        return found[0][1], found[0][2]

    # --- actions -----------------------------------------------------------

    def join(self, *names: str) -> list[Player]:
        return [self.engine.connect(name) for name in names]

    def start(self, *names: str) -> None:
        self.join(*names)
        self.wait_phase("GRACE")
        self.run(0.5)

    def hunt(self, *names: str) -> None:
        self.start(*names)
        self.until(lambda: self.phase in ("HUNT", "LAST_HUMAN"))
        self.run(0.5)

    def knife(self, victim: Player, attacker: Player) -> None:
        self.engine.damage(victim, attacker, "MOD_MELEE")

    def command(
        self,
        kind: str,
        command_id: str = "c_1",
        *,
        map_id: str | None = None,
        match: str | None = None,
        boot: str | None = None,
    ) -> None:
        status = self.status()
        lines = [
            "M4CMD=1",
            f"id={command_id}",
            f"boot={boot or status['boot']}",
            f"match={match or status['match']}",
            f"type={kind}",
        ]
        if map_id:
            lines.append(f"map={map_id}")
        lines.append(f"end={command_id}")
        self.files["io/cmd.txt"] = "\n".join(lines) + "\n"
        self.run(1.5)
