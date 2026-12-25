"""MYERS4_* environment configuration. Errors name the variable, never its value."""

import ipaddress
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

_LAN_NETWORKS = tuple(
    ipaddress.ip_network(net)
    for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "127.0.0.0/8")
)


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Config:
    host_id: str
    controller_url: str
    agent_token: str = field(repr=False)
    ca_file: str | None
    console_host: str
    console_port: int
    mod_path: str
    title_path: str | None
    poll_seconds: float
    sync_seconds: float
    stall_seconds: float
    relaunch_enabled: bool
    state_dir: Path


def valid_console_path(path: str) -> bool:
    """A path that can be quoted in an XBDM command and cannot climb out of its folder."""
    return (
        0 < len(path) <= 240
        and path.isascii()
        and path.isprintable()
        and '"' not in path
        and ".." not in re.split(r"[\\/]", path)
    )


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def load(env: Mapping[str, str]) -> Config:
    def get(name: str, default: str | None = None) -> str:
        value = env.get(f"MYERS4_{name}", "").strip()
        if value:
            return value
        if default is None:
            raise ConfigError(f"MYERS4_{name} is required")
        return default

    def bad(name: str, why: str) -> ConfigError:
        return ConfigError(f"MYERS4_{name} {why}")

    def number(name: str, default: str, low: float, high: float) -> float:
        try:
            value = float(get(name, default))
        except ValueError:
            raise bad(name, "must be a number") from None
        if not low <= value <= high:
            raise bad(name, f"must be between {low:g} and {high:g}")
        return value

    host_id = get("HOST_ID")
    if not re.fullmatch(r"[a-z0-9-]{1,32}", host_id):
        raise bad("HOST_ID", "must match [a-z0-9-]{1,32}")

    url = get("CONTROLLER_URL").rstrip("/")
    try:
        parts = urlsplit(url)
        _ = parts.port  # raises on a malformed port
    except ValueError:
        raise bad("CONTROLLER_URL", "is not a valid URL") from None
    if not parts.hostname or parts.username or parts.password or parts.query or parts.fragment:
        raise bad("CONTROLLER_URL", "must be a plain URL without credentials, query or fragment")
    if not (parts.scheme == "https" or (parts.scheme == "http" and _is_loopback(parts.hostname))):
        raise bad("CONTROLLER_URL", "must use https (http only for a loopback host)")

    token = get("AGENT_TOKEN")
    if not (token.isascii() and token.isprintable() and " " not in token and len(token) <= 256):
        raise bad("AGENT_TOKEN", "must be printable ASCII without spaces, at most 256 characters")

    ca_file = get("CA_FILE", "") or None
    if ca_file and not Path(ca_file).is_file():
        raise bad("CA_FILE", "does not name a readable file")

    console_host = get("CONSOLE_HOST")
    try:
        address = ipaddress.IPv4Address(console_host)
    except ValueError:
        raise bad("CONSOLE_HOST", "must be a literal IPv4 address") from None
    if not any(address in net for net in _LAN_NETWORKS):
        raise bad("CONSOLE_HOST", "must be a private, link-local or loopback address")

    port_text = get("CONSOLE_PORT", "730")
    if not (port_text.isdigit() and 0 < int(port_text) < 65536):
        raise bad("CONSOLE_PORT", "must be a port number")

    mod_path = get("MOD_PATH").rstrip("\\")
    if not valid_console_path(mod_path):
        raise bad("MOD_PATH", "must be a console path without quotes, control characters or ..")
    title_path = get("TITLE_PATH", "") or None
    if title_path and not (
        valid_console_path(title_path) and title_path.lower().endswith("\\default_mp.xex")
    ):
        raise bad("TITLE_PATH", "must be a console path ending in \\default_mp.xex")

    relaunch = get("RELAUNCH_ENABLED", "false").lower()
    if relaunch not in ("true", "false"):
        raise bad("RELAUNCH_ENABLED", "must be true or false")
    if relaunch == "true" and not title_path:
        raise bad("TITLE_PATH", "is required when relaunch is enabled")

    return Config(
        host_id=host_id,
        controller_url=url,
        agent_token=token,
        ca_file=ca_file,
        console_host=console_host,
        console_port=int(port_text),
        mod_path=mod_path,
        title_path=title_path,
        poll_seconds=number("POLL_SECONDS", "2", 0.2, 10),
        sync_seconds=number("SYNC_SECONDS", "3", 2, 5),
        stall_seconds=number("STALL_SECONDS", "90", 10, 3600),
        relaunch_enabled=relaunch == "true",
        state_dir=Path(get("STATE_DIR", "~/.local/state/myers4-agent")).expanduser(),
    )
