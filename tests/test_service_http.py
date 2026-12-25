import asyncio
import json
import shutil
import ssl
import subprocess
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest
from myers4_service import http_api
from myers4_service.__main__ import check_health
from myers4_service.config import load_config
from test_service_support import TOKEN, Rig, body

Scenario = Callable[[int], Awaitable[None]]


def serve(tmp_path: Path, scenario: Scenario, **kwargs: object) -> None:
    async def run() -> None:
        api = http_api.HttpApi(Rig(tmp_path / "db").core, [TOKEN, TOKEN[::-1]], **kwargs)
        port = await api.start("127.0.0.1", 0)
        try:
            await scenario(port)
        finally:
            await api.stop()

    asyncio.run(run())


async def raw(port: int, data: bytes, tls: ssl.SSLContext | None = None) -> tuple[int, bytes]:
    reader, writer = await asyncio.open_connection("127.0.0.1", port, ssl=tls)
    writer.write(data)
    await writer.drain()
    reply = await asyncio.wait_for(reader.read(), 5)
    writer.close()
    return (int(reply.split()[1]) if reply else 0), reply


def request(
    payload: bytes,
    token: str = TOKEN,
    method: str = "POST",
    path: str = "/v1/agent/sync",
    extra: str = "",
    length: str | None = None,
) -> bytes:
    size = f"Content-Length: {len(payload)}\r\n" if length is None else length
    head = (
        f"{method} {path} HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer {token}\r\n"
        f"Content-Type: application/json\r\n{size}{extra}\r\n"
    )
    return head.encode() + payload


GOOD = json.dumps(body()).encode()


def test_sync_and_health(tmp_path: Path) -> None:
    async def scenario(port: int) -> None:
        for token in (TOKEN, TOKEN[::-1]):
            status, reply = await raw(port, request(GOOD, token))
            assert status == 200 and b'"commands":[]' in reply
        status, reply = await raw(port, b"GET /healthz HTTP/1.1\r\nHost: x\r\n\r\n")
        assert status == 200 and reply.endswith(b'{"ok":true}')

    serve(tmp_path, scenario)


def test_rejections(tmp_path: Path) -> None:
    def mutated(**over: object) -> bytes:
        return json.dumps(body() | over).encode()

    bad_bool = body()
    bad_bool["schema_version"] = True
    cases = [
        (request(GOOD, path="/nope"), 404),
        (request(GOOD, method="PUT"), 405),
        (request(GOOD, length=""), 411),
        (request(b"", length="Content-Length: 70000\r\n"), 413),
        (request(b"x" * 70000), 413),
        (request(GOOD, extra="X-Pad: " + "a" * 9000 + "\r\n"), 413),
        (request(GOOD, extra="Transfer-Encoding: chunked\r\n"), 400),
        (request(GOOD, extra="Content-Length: 1\r\n"), 400),
        (request(b"{not json SECRET"), 400),
        (request(b"[" * 5000), 400),
        (request(mutated(surprise="SECRET")), 400),
        (request(json.dumps(bad_bool).encode()), 400),
        (request(mutated(host_id="other-host")), 403),
        (b"garbage\r\n\r\n", 400),
    ]

    async def scenario(port: int) -> None:
        for data, expected in cases:
            # A fresh server per case would hide nothing here; only the rate limit is reset.
            api_status, reply = await raw(port, data)
            assert api_status == expected, data[:80]
            assert b"SECRET" not in reply
            await asyncio.sleep(0)

    class Ticking:
        now = 0.0

        def __call__(self) -> float:
            self.now += 10
            return self.now

    serve(tmp_path, scenario, monotonic=Ticking())


def test_auth_and_rate_limits(tmp_path: Path) -> None:
    async def scenario(port: int) -> None:
        results = [(await raw(port, request(GOOD, "wrong" * 8)))[0] for _ in range(12)]
        assert results[:10] == [401] * 10 and results[10] == 429
        # Failed attempts must not lock out the real agent.
        results = [await raw(port, request(GOOD)) for _ in range(6)]
        assert [r[0] for r in results] == [200] * 5 + [429]
        assert b"Retry-After: 1" in results[5][1]

    serve(tmp_path, scenario, monotonic=lambda: 100.0)


def test_slow_and_excess_connections(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(http_api, "MAX_CONNECTIONS", 2)

    async def scenario(port: int) -> None:
        idle = [await asyncio.open_connection("127.0.0.1", port) for _ in range(2)]
        idle[0][1].write(b"POST /v1/agent/sync HTTP/1.1\r\n")
        await asyncio.sleep(0.05)
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        assert await asyncio.wait_for(reader.read(), 0.2) == b""  # over the limit
        writer.close()
        for slow_reader, slow_writer in idle:
            assert await asyncio.wait_for(slow_reader.read(), 3) == b""  # timed out
            slow_writer.close()
        assert (await raw(port, request(GOOD)))[0] == 200

    serve(tmp_path, scenario, read_timeout=0.5)


@pytest.mark.skipif(shutil.which("openssl") is None, reason="openssl is not installed")
def test_tls(tmp_path: Path) -> None:
    cert, key = tmp_path / "cert.pem", tmp_path / "key.pem"
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1"]
        + ["-subj", "/CN=localhost", "-addext", "subjectAltName=IP:127.0.0.1"]
        + ["-keyout", str(key), "-out", str(cert)],
        check=True,
        capture_output=True,
    )

    async def run() -> None:
        api = http_api.HttpApi(Rig(tmp_path / "db").core, [TOKEN])
        port = await api.start("127.0.0.1", 0, http_api.server_tls_context(cert, key))
        config = load_config(
            {
                "MYERS4_HOST_ID": "home-rgh",
                "MYERS4_AGENT_TOKENS": TOKEN,
                "MYERS4_DISCORD_ENABLED": "false",
                "MYERS4_LISTEN_PORT": str(port),
                "MYERS4_TLS_CERT": str(cert),
                "MYERS4_TLS_KEY": str(key),
            }
        )
        try:
            trusted = ssl.create_default_context(cafile=str(cert))
            assert (await raw(port, request(GOOD), trusted))[0] == 200
            assert await asyncio.to_thread(check_health, config)
            with pytest.raises(ssl.SSLCertVerificationError):
                await raw(port, request(GOOD), ssl.create_default_context())
        finally:
            await api.stop()

    asyncio.run(run())
