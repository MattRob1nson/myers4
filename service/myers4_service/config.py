"""Configuration from MYERS4_* environment variables. Errors name the variable, never the value."""

import ipaddress
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from .maps import default_maps_path

PREFIX = "MYERS4_"
_PLACEHOLDERS = ("change", "replace", "placeholder", "example", "your", "xxxx", "<", ">")


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Config:
    host_id: str
    agent_tokens: tuple[str, ...] = field(repr=False)
    discord_enabled: bool
    discord_token: str = field(repr=False)
    guild_id: int
    channel_id: int
    admin_role_ids: frozenset[int]
    admin_user_ids: frozenset[int]
    voter_role_id: int | None
    listen_host: str
    listen_port: int
    tls_cert: Path | None
    tls_key: Path | None
    db_path: Path
    maps_file: Path
    stale_after: int
    offline_after: int
    vote_candidates: int
    vote_close_seconds: int
    recent_maps: int
    history_days: int


def is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _is_placeholder(token: str) -> bool:
    lowered = token.lower()
    return len(set(token)) < 8 or any(word in lowered for word in _PLACEHOLDERS)


class _Env:
    def __init__(self, env: Mapping[str, str]) -> None:
        self._env = env

    def text(self, name: str, default: str = "") -> str:
        return self._env.get(PREFIX + name, "").strip() or default

    def number(self, name: str, default: int, low: int, high: int) -> int:
        raw = self.text(name, str(default))
        if not re.fullmatch(r"[0-9]{1,10}", raw) or not low <= int(raw) <= high:
            raise ConfigError(f"{PREFIX}{name} must be a whole number from {low} to {high}")
        return int(raw)

    def ids(self, name: str) -> frozenset[int]:
        parts = [p.strip() for p in self.text(name).split(",") if p.strip()]
        if not all(re.fullmatch(r"[0-9]{1,20}", p) and int(p) > 0 for p in parts):
            raise ConfigError(f"{PREFIX}{name} must be a comma-separated list of Discord ids")
        return frozenset(int(p) for p in parts)

    def single_id(self, name: str, required: bool) -> int:
        values = self.ids(name)
        if len(values) > 1 or (required and not values):
            raise ConfigError(f"{PREFIX}{name} must be exactly one Discord id")
        return next(iter(values), 0)

    def flag(self, name: str, default: bool) -> bool:
        raw = self.text(name, "true" if default else "false").lower()
        if raw not in ("true", "false", "1", "0"):
            raise ConfigError(f"{PREFIX}{name} must be true or false")
        return raw in ("true", "1")


def load_config(environ: Mapping[str, str]) -> Config:
    env = _Env(environ)

    host_id = env.text("HOST_ID")
    if not re.fullmatch(r"[a-z0-9-]{1,32}", host_id):
        raise ConfigError(f"{PREFIX}HOST_ID must be 1-32 characters of a-z, 0-9 or -")

    tokens = tuple(t.strip() for t in env.text("AGENT_TOKENS").split(",") if t.strip())
    if not tokens or not all(
        re.fullmatch(r"[\x21-\x7e]{32,256}", t) and not _is_placeholder(t) for t in tokens
    ):
        raise ConfigError(
            f"{PREFIX}AGENT_TOKENS needs one or more random tokens of at least 32 characters"
        )

    enabled = env.flag("DISCORD_ENABLED", True)
    discord_token = env.text("DISCORD_TOKEN")
    if enabled and (len(discord_token) < 32 or _is_placeholder(discord_token)):
        raise ConfigError(f"{PREFIX}DISCORD_TOKEN is missing or is a placeholder")

    listen_host = env.text("LISTEN_HOST", "127.0.0.1")
    cert, key = env.text("TLS_CERT"), env.text("TLS_KEY")
    if bool(cert) != bool(key):
        raise ConfigError(f"{PREFIX}TLS_CERT and {PREFIX}TLS_KEY must be set together")
    if not cert and not is_loopback(listen_host):
        raise ConfigError(f"{PREFIX}LISTEN_HOST is not loopback, so TLS_CERT/TLS_KEY are required")

    stale_after = env.number("STALE_AFTER", 15, 5, 3600)
    offline_after = env.number("OFFLINE_AFTER", 60, 5, 86400)
    if offline_after < stale_after:
        raise ConfigError(f"{PREFIX}OFFLINE_AFTER must not be less than {PREFIX}STALE_AFTER")

    voter_role = env.single_id("VOTER_ROLE_ID", required=False)
    maps_file = env.text("MAPS_FILE")
    return Config(
        host_id=host_id,
        agent_tokens=tokens,
        discord_enabled=enabled,
        discord_token=discord_token if enabled else "",
        guild_id=env.single_id("GUILD_ID", required=enabled),
        channel_id=env.single_id("CHANNEL_ID", required=enabled),
        admin_role_ids=env.ids("ADMIN_ROLE_IDS"),
        admin_user_ids=env.ids("ADMIN_USER_IDS"),
        voter_role_id=voter_role or None,
        listen_host=listen_host,
        listen_port=env.number("LISTEN_PORT", 8787, 1, 65535),
        tls_cert=Path(cert) if cert else None,
        tls_key=Path(key) if key else None,
        db_path=Path(env.text("DB_PATH", "myers4.db")),
        maps_file=Path(maps_file) if maps_file else default_maps_path(),
        stale_after=stale_after,
        offline_after=offline_after,
        vote_candidates=env.number("VOTE_CANDIDATES", 3, 1, 5),
        vote_close_seconds=env.number("VOTE_CLOSE_SECONDS", 30, 5, 600),
        recent_maps=env.number("RECENT_MAPS", 3, 0, 15),
        history_days=env.number("HISTORY_DAYS", 90, 1, 3650),
    )
