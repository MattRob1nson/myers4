"""XBDM client against the mock console, and the HTTPS uplink against a local server."""

import asyncio
import json
import shutil
import ssl
import subprocess
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest
from myers4_agent.hostfiles import parse_status
from myers4_agent.mock_console import MOCK_MOD_PATH, MOCK_TITLE_PATH, MockConsole
from myers4_agent.uplink import Backoff, Uplink, UplinkError
from myers4_agent.xbdm import XbdmClient, XbdmError

GOOD = {
    "schema_version": 1,
    "server_time": "2026-12-25T10:00:00Z",
    "accepted_event_ids": ["b1-e1"],
    "accepted_acks": [{"command_id": "c_1", "state": "applied"}],
    "commands": [],
}


def client(port: int, timeout: float = 2.0) -> XbdmClient:
    return XbdmClient("127.0.0.1", port, MOCK_MOD_PATH, MOCK_TITLE_PATH, timeout)


def test_xbdm_round_trip_with_split_packets() -> None:
    async def scenario() -> None:
        mock = MockConsole(speed=0)
        mock.chunk_size = 3
        xbdm = client(await mock.start())
        try:
            assert await asyncio.to_thread(xbdm.running_title) == MOCK_TITLE_PATH
            mock.advance(4)
            data = await asyncio.to_thread(xbdm.read_status, mock.sequence % 2)
            assert data is not None and parse_status(data) is not None
            await asyncio.to_thread(xbdm.write_command, b"M4CMD=1\nid=none\nend=none\n")
            assert mock.files[(MOCK_MOD_PATH + "\\io\\cmd.txt").lower()].startswith(b"M4CMD")
            mock.files.clear()
            assert await asyncio.to_thread(xbdm.read_status, 0) is None
            await asyncio.to_thread(xbdm.launch_title)
            assert mock.launches == 1
        finally:
            xbdm.close()
            await mock.stop()

    asyncio.run(scenario())


def test_xbdm_timeout_refusal_oversize_and_reconnect() -> None:
    async def scenario() -> None:
        mock = MockConsole(speed=0)
        port = await mock.start()
        xbdm = client(port, timeout=0.3)
        try:
            mock.hang = True
            with pytest.raises(XbdmError):
                await asyncio.to_thread(xbdm.running_title)
            mock.hang, mock.refuse = False, True
            with pytest.raises(XbdmError):
                await asyncio.to_thread(xbdm.running_title)
            mock.refuse = False
            assert await asyncio.to_thread(xbdm.running_title)
            mock.files[(MOCK_MOD_PATH + "\\io\\status0.txt").lower()] = b"x" * 20000
            with pytest.raises(XbdmError, match="too large"):
                await asyncio.to_thread(xbdm.read_status, 0)
            assert await asyncio.to_thread(xbdm.running_title)
        finally:
            xbdm.close()
            await mock.stop()

    asyncio.run(scenario())


def test_xbdm_surface_is_narrow() -> None:
    public = {name for name in dir(XbdmClient) if not name.startswith("_")}
    assert public == {"read_status", "write_command", "running_title", "launch_title", "close"}
    with pytest.raises(ValueError):
        XbdmClient("127.0.0.1", 730, 'Hdd:\\a"b')


@contextmanager
def server(
    status: int,
    body: bytes,
    headers: dict[str, str] | None = None,
    tls: ssl.SSLContext | None = None,
) -> Iterator[tuple[str, list[dict[str, Any]]]]:
    seen: list[dict[str, Any]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers["Content-Length"])
            seen.append(
                {
                    "path": self.path,
                    "auth": self.headers["Authorization"],
                    "body": json.loads(self.rfile.read(length)),
                }
            )
            self.send_response(status)
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:
            pass

    class Server(HTTPServer):
        def handle_error(self, request: Any, client_address: Any) -> None:
            pass  # expected when the client gives up on an oversize or untrusted reply

    httpd = Server(("127.0.0.1", 0), Handler)
    if tls:
        httpd.socket = tls.wrap_socket(httpd.socket, server_side=True)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    scheme = "https" if tls else "http"
    try:
        yield f"{scheme}://127.0.0.1:{httpd.server_port}", seen
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_uplink_success() -> None:
    with server(200, json.dumps(GOOD).encode()) as (url, seen):
        response = Uplink(url, "secret").post({"schema_version": 1})
    assert response.accepted_acks == [("c_1", "applied")]
    assert seen[0]["path"] == "/v1/agent/sync" and seen[0]["auth"] == "Bearer secret"


@pytest.mark.parametrize(
    ("status", "body", "headers", "operator", "retry_after"),
    [
        (401, b'{"error":"x"}', None, True, None),
        (403, b"", None, True, None),
        (429, b"", {"Retry-After": "20"}, False, 20.0),
        (500, b"oops", None, False, None),
        (200, b"<html>", None, False, None),
        (200, b'{"schema_version":1}', None, False, None),
        (200, b" " * 70000, None, False, None),
        (302, b"", {"Location": "https://elsewhere.example/"}, False, None),
    ],
)
def test_uplink_failures(
    status: int,
    body: bytes,
    headers: dict[str, str] | None,
    operator: bool,
    retry_after: float | None,
) -> None:
    with server(status, body, headers) as (url, _), pytest.raises(UplinkError) as error:
        Uplink(url, "secret").post({})
    assert error.value.operator is operator and error.value.retry_after == retry_after
    assert "secret" not in str(error.value)


def test_backoff_grows_within_bounds_and_honours_retry_after() -> None:
    backoff = Backoff()
    delays = [backoff.delay(UplinkError("x")) for _ in range(8)]
    assert delays[0] == 3 and all(3 <= d <= 60 for d in delays) and delays[-1] >= 45
    assert backoff.delay(UplinkError("x", retry_after=120)) == 120
    assert backoff.delay(UplinkError("x", operator=True)) == 60
    backoff.reset()
    assert backoff.delay(UplinkError("x")) == 3


@pytest.mark.skipif(shutil.which("openssl") is None, reason="openssl not installed")
def test_https_is_verified(tmp_path: Path) -> None:
    key, cert = tmp_path / "key.pem", tmp_path / "cert.pem"
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
         "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1",
         "-keyout", str(key), "-out", str(cert)],
        check=True,
        capture_output=True,
    )  # fmt: skip
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(cert, key)
    with server(200, json.dumps(GOOD).encode(), tls=tls) as (url, seen):
        with pytest.raises(UplinkError, match="SSLCertVerificationError"):
            Uplink(url, "secret").post({})
        assert not seen
        assert Uplink(url, "secret", str(cert)).post({}).accepted_event_ids == ["b1-e1"]
