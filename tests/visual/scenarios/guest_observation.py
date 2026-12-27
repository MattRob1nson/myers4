"""Parse the opt-in real guest observation sidecar, independently of status."""
from dataclasses import dataclass


@dataclass(frozen=True)
class ObservedPlayer:
    entity: int
    role: str
    bot: bool
    session: str
    health: int
    max_health: int
    position: tuple[int, int, int]
    angles: tuple[int, int, int]
    weapon: str
    clip: int
    stock: int
    weapons: int
    mantles: int
    impacts: int
    denied: int
    forwarded: int
    hit_tick: int | None
    hit_decision: str
    hit_attacker: int | None
    hit_means: str
    hit_amount: int | None
    hit_health: int | None
    slow_until: int
    name: str


@dataclass(frozen=True)
class Observation:
    boot: str
    sequence: int
    match: str
    phase: str
    tick: int
    players: tuple[ObservedPlayer, ...]


def optional_int(value: str) -> int | None:
    return None if value == "-" else int(value)


def parse_observation(raw: bytes) -> Observation | None:
    """Reject incomplete, malformed or duplicate-entity snapshots."""
    try:
        if not raw.endswith(b"\n"):
            return None
        lines = raw.decode("utf-8").splitlines()
        if len(lines) < 7 or lines[0] != "M4OBSERVE=1":
            return None
        keys = ("boot", "seq", "match", "phase", "tick")
        pairs = [line.partition("=") for line in lines[1:6]]
        if tuple(key for key, sep, _ in pairs if sep == "=") != keys:
            return None
        boot, sequence, match, phase, tick = (value for _, _, value in pairs)
        seq, game_tick = int(sequence), int(tick)
        if (
            not boot or not match or seq <= 0 or game_tick < 0
            or lines[-1] != f"end={seq}"
            or phase not in ("IDLE", "GRACE", "HUNT", "LAST_HUMAN", "ENDING")
        ):
            return None
        players = []
        entities = set()
        for line in lines[6:-1]:
            if not line.startswith("p="):
                return None
            f = line[2:].split("|", 27)
            if len(f) != 28:
                return None
            entity = int(f[0])
            if (
                entity < 0 or entity in entities or f[2] not in ("0", "1")
                or f[21] not in ("-", "impact", "denied", "forwarded")
                or f[1] not in ("human", "hunter", "spectator", "eliminated")
                or f[3] not in ("playing", "dead", "spectator", "intermission")
                or not f[27]
            ):
                return None
            values = [int(value) for value in f[13:20]]
            if any(value < 0 for value in values):
                return None
            entities.add(entity)
            players.append(ObservedPlayer(
                entity, f[1], f[2] == "1", f[3], int(f[4]), int(f[5]),
                (int(f[6]), int(f[7]), int(f[8])),
                (int(f[9]), int(f[10]), int(f[11])),
                f[12], *values, optional_int(f[20]), f[21], optional_int(f[22]),
                f[23], optional_int(f[24]), optional_int(f[25]), int(f[26]), f[27],
            ))
        return Observation(boot, seq, match, phase, game_tick, tuple(players))
    except (UnicodeError, TypeError, ValueError):
        return None
