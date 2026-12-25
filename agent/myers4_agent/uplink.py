"""One HTTPS POST to the controller, with strict response checking and backoff."""

import http.client
import json
import random
import ssl
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from .hostfiles import ACK_STATES, COMMAND_ID

MAX_RESPONSE = 64 * 1024
BACKOFF_MIN = 3.0
BACKOFF_MAX = 60.0
_RETRY_AFTER_MAX = 300.0


class UplinkError(Exception):
    def __init__(
        self,
        reason: str,
        retry_after: float | None = None,
        operator: bool = False,
        malformed: bool = False,
    ) -> None:
        super().__init__(reason)
        self.retry_after = retry_after
        self.malformed = malformed  # the controller refused the content
        self.operator = operator  # needs a configuration fix, not a quick retry


@dataclass(frozen=True)
class SyncResponse:
    accepted_event_ids: list[str]
    accepted_acks: list[tuple[str, str]]
    commands: list[dict[str, Any]]


class Backoff:
    def __init__(self) -> None:
        self._failures = 0

    def reset(self) -> None:
        self._failures = 0

    def delay(self, error: UplinkError) -> float:
        base = min(BACKOFF_MAX, BACKOFF_MIN * 2.0 ** min(self._failures, 10))
        self._failures += 1
        if error.operator:
            return BACKOFF_MAX
        jittered = max(BACKOFF_MIN, base * random.uniform(0.75, 1.0))  # noqa: S311
        return max(jittered, error.retry_after or 0.0)


def _require(condition: bool) -> None:
    if not condition:
        raise UplinkError("invalid response")


def _command(raw: Any) -> dict[str, Any]:
    _require(isinstance(raw, dict))
    for key in ("command_id", "host_id", "type", "expires_at"):
        _require(isinstance(raw.get(key), str))
    for key in ("boot_id", "match_id"):
        _require(raw.get(key) is None or isinstance(raw.get(key), str))
    _require(COMMAND_ID.fullmatch(raw["command_id"]) is not None)
    _require(isinstance(raw.get("arguments"), dict))
    try:
        expires = datetime.fromisoformat(raw["expires_at"])
    except ValueError:
        raise UplinkError("invalid response") from None
    _require(expires.tzinfo is not None)
    keys = ("command_id", "host_id", "boot_id", "match_id", "type", "arguments", "expires_at")
    return {key: raw.get(key) for key in keys}


def parse_response(body: bytes) -> SyncResponse:
    try:
        data = json.loads(body)
    except (ValueError, RecursionError):
        raise UplinkError("response is not JSON") from None
    _require(isinstance(data, dict) and data.get("schema_version") == 1)
    ids, acks, commands = (
        data.get(key) for key in ("accepted_event_ids", "accepted_acks", "commands")
    )
    _require(isinstance(ids, list) and all(isinstance(item, str) for item in ids))
    _require(
        isinstance(acks, list)
        and all(
            isinstance(a, dict)
            and isinstance(a.get("command_id"), str)
            and a.get("state") in ACK_STATES
            for a in acks
        )
    )
    _require(isinstance(commands, list) and len(commands) <= 50)
    return SyncResponse(
        ids, [(a["command_id"], a["state"]) for a in acks], [_command(c) for c in commands]
    )


class Uplink:
    def __init__(
        self, url: str, token: str, ca_file: str | None = None, timeout: float = 10.0
    ) -> None:
        parts = urlsplit(url)
        self._host = parts.hostname or ""
        self._port = parts.port
        self._path = parts.path.rstrip("/") + "/v1/agent/sync"
        self._token = token
        self._timeout = timeout
        self._context: ssl.SSLContext | None = None
        if parts.scheme == "https":
            self._context = ssl.create_default_context(cafile=ca_file)

    def post(self, payload: dict[str, Any]) -> SyncResponse:
        connection: http.client.HTTPConnection
        if self._context:
            connection = http.client.HTTPSConnection(
                self._host, self._port, timeout=self._timeout, context=self._context
            )
        else:  # config allows this for loopback only
            connection = http.client.HTTPConnection(self._host, self._port, timeout=self._timeout)
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self._token}",
        }
        try:
            connection.request("POST", self._path, json.dumps(payload).encode(), headers)
            response = connection.getresponse()
            status = response.status
            retry = response.getheader("Retry-After", "")
            body = response.read(MAX_RESPONSE + 1)
        except (OSError, http.client.HTTPException) as error:
            raise UplinkError(f"request failed: {type(error).__name__}") from error
        finally:
            connection.close()
        if status in (401, 403):
            raise UplinkError(f"HTTP {status}", operator=True)
        if status != 200:
            after = min(float(retry), _RETRY_AFTER_MAX) if retry.isdecimal() else None
            raise UplinkError(f"HTTP {status}", retry_after=after, malformed=status == 400)
        if len(body) > MAX_RESPONSE:
            raise UplinkError("response too large")
        return parse_response(body)
