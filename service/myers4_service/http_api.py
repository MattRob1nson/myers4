"""Minimal strict HTTP/1.1 server: POST /v1/agent/sync and GET /healthz, one request each."""

import asyncio
import contextlib
import hashlib
import hmac
import json
import logging
import math
import ssl
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from .core import Core
from .protocol import ProtocolError, parse_sync

log = logging.getLogger(__name__)

HEADER_CAP = 8192
BODY_CAP = 65536
READ_TIMEOUT = 10.0
MAX_CONNECTIONS = 32
SYNC_PATH = "/v1/agent/sync"
HEALTH_PATH = "/healthz"
_REASONS = {
    200: "OK",
    400: "Bad Request",
    401: "Unauthorized",
    403: "Forbidden",
    404: "Not Found",
    405: "Method Not Allowed",
    411: "Length Required",
    413: "Content Too Large",
    429: "Too Many Requests",
    500: "Internal Server Error",
}


class _Reject(Exception):
    def __init__(self, status: int, code: str, retry_after: int | None = None) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.retry_after = retry_after


class Bucket:
    def __init__(self, burst: int, rate: float, clock: Callable[[], float]) -> None:
        self.burst, self.rate, self.clock = burst, rate, clock
        self.level = float(burst)
        self.at = clock()

    def take(self) -> int:
        """Return 0 if allowed, otherwise the whole seconds to wait."""
        now = self.clock()
        self.level = min(float(self.burst), self.level + (now - self.at) * self.rate)
        self.at = now
        if self.level >= 1:
            self.level -= 1
            return 0
        return max(1, math.ceil((1 - self.level) / self.rate))


def server_tls_context(cert: Path, key: Path) -> ssl.SSLContext:
    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cert, key)
    return context


class HttpApi:
    def __init__(
        self,
        core: Core,
        tokens: Sequence[str],
        read_timeout: float = READ_TIMEOUT,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.core = core
        self.read_timeout = read_timeout
        self._digests = [hashlib.sha256(t.encode()).digest() for t in tokens]
        self._buckets = [Bucket(5, 1.0, monotonic) for _ in tokens]
        # Only failures draw from this, so a flood of bad tokens cannot lock out the agent.
        self._failures = Bucket(10, 0.5, monotonic)
        self._open = 0
        self._server: asyncio.Server | None = None

    async def start(self, host: str, port: int, tls: ssl.SSLContext | None = None) -> int:
        self._server = await asyncio.start_server(
            self._serve,
            host,
            port,
            ssl=tls,
            limit=HEADER_CAP,
            ssl_handshake_timeout=self.read_timeout if tls else None,
        )
        bound: int = self._server.sockets[0].getsockname()[1]
        return bound

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        if self._open >= MAX_CONNECTIONS:
            writer.close()
            return
        self._open += 1
        try:
            await self._exchange(reader, writer)
        except (OSError, TimeoutError, asyncio.IncompleteReadError, ssl.SSLError):
            pass  # the peer went away or was too slow
        finally:
            self._open -= 1
            writer.close()
            with contextlib.suppress(OSError, TimeoutError, ssl.SSLError):
                await asyncio.wait_for(writer.wait_closed(), 2)

    async def _exchange(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        retry: int | None = None
        try:
            async with asyncio.timeout(self.read_timeout):
                status, body = 200, await self._handle(reader)
        except _Reject as reject:
            status, body, retry = reject.status, {"error": reject.code}, reject.retry_after
        except (OSError, TimeoutError, asyncio.IncompleteReadError):
            raise
        except Exception as exc:  # type only: the message could echo input
            log.error("request failed: %s", type(exc).__name__)
            status, body = 500, {"error": "internal"}
        payload = json.dumps(body, separators=(",", ":")).encode()
        head = [
            f"HTTP/1.1 {status} {_REASONS[status]}",
            "Content-Type: application/json",
            f"Content-Length: {len(payload)}",
            "Cache-Control: no-store",
            "Connection: close",
        ]
        if retry is not None:
            head.append(f"Retry-After: {retry}")
        writer.write("\r\n".join(head).encode() + b"\r\n\r\n" + payload)
        await asyncio.wait_for(writer.drain(), self.read_timeout)
        if status != 200:
            # Discard unread input so that closing does not reset the connection
            # before the client has seen the error.
            if writer.can_write_eof():
                writer.write_eof()
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(1):
                    left = BODY_CAP * 4
                    while left > 0 and (chunk := await reader.read(4096)):
                        left -= len(chunk)

    async def _handle(self, reader: asyncio.StreamReader) -> Any:
        method, path, headers = await self._head(reader)
        if path not in (SYNC_PATH, HEALTH_PATH):
            raise _Reject(404, "not_found")
        if method != ("POST" if path == SYNC_PATH else "GET"):
            raise _Reject(405, "method_not_allowed")
        if path == HEALTH_PATH:
            return {"ok": True}

        self._authenticate(headers.get("authorization", ""))
        if "transfer-encoding" in headers:
            raise _Reject(400, "bad_request")
        length = headers.get("content-length")
        if length is None:
            raise _Reject(411, "length_required")
        if not (length.isascii() and length.isdigit()):
            raise _Reject(400, "bad_request")
        if len(length) > 9 or int(length) > BODY_CAP:
            raise _Reject(413, "too_large")
        if headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
            raise _Reject(400, "bad_content_type")
        raw = await reader.readexactly(int(length))
        try:
            data = json.loads(raw.decode("utf-8"))
            if isinstance(data, dict):
                host = data.get("host_id")
                if isinstance(host, str) and host != self.core.settings.host_id:
                    raise _Reject(403, "wrong_host")
            request = parse_sync(data, self.core.pool)
        except (UnicodeDecodeError, json.JSONDecodeError, RecursionError, ProtocolError) as exc:
            raise _Reject(400, "bad_request") from exc
        except ValueError as exc:  # e.g. an integer with too many digits
            raise _Reject(400, "bad_request") from exc
        return self.core.handle_sync(request)

    async def _head(self, reader: asyncio.StreamReader) -> tuple[str, str, dict[str, str]]:
        try:
            block = await reader.readuntil(b"\r\n\r\n")
        except asyncio.LimitOverrunError as exc:
            raise _Reject(413, "too_large") from exc
        if len(block) > HEADER_CAP:
            raise _Reject(413, "too_large")
        lines = block[:-4].decode("latin-1").split("\r\n")
        parts = lines[0].split(" ")
        if len(parts) != 3 or parts[2] not in ("HTTP/1.1", "HTTP/1.0"):
            raise _Reject(400, "bad_request")
        headers: dict[str, str] = {}
        for line in lines[1:]:
            name, colon, value = line.partition(":")
            key = name.lower()
            if not colon or not name or name != name.strip() or "\n" in line:
                raise _Reject(400, "bad_request")
            if key in headers and key in ("authorization", "content-length", "content-type"):
                raise _Reject(400, "bad_request")
            headers[key] = value.strip()
        return parts[0], parts[1], headers

    def _authenticate(self, header: str) -> None:
        scheme, _, token = header.partition(" ")
        offered = hashlib.sha256(token.encode("latin-1")).digest()
        found = -1
        for index, digest in enumerate(self._digests):  # no early exit
            if hmac.compare_digest(offered, digest):
                found = index
        if scheme != "Bearer" or found < 0:
            wait = self._failures.take()
            if wait:
                raise _Reject(429, "rate_limited", wait)
            log.warning("rejected a request with a bad or missing token")
            raise _Reject(401, "unauthorized")
        wait = self._buckets[found].take()
        if wait:
            raise _Reject(429, "rate_limited", wait)
