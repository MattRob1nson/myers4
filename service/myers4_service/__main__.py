"""`python -m myers4_service [--check-config | --health | --backup PATH]`."""

import argparse
import asyncio
import contextlib
import http.client
import logging
import os
import signal
import sqlite3
import ssl
import sys
import time
from pathlib import Path

from .config import Config, ConfigError, load_config
from .core import Core, Settings
from .http_api import HttpApi, server_tls_context
from .maps import load_maps
from .store import Store, backup_database

log = logging.getLogger("myers4_service")


def build_core(config: Config, store: Store) -> Core:
    settings = Settings(
        host_id=config.host_id,
        stale_after=config.stale_after,
        offline_after=config.offline_after,
        vote_candidates=config.vote_candidates,
        vote_close_seconds=config.vote_close_seconds,
        recent_maps=config.recent_maps,
        history_days=config.history_days,
    )
    return Core(store, load_maps(config.maps_file), settings, time.time)


def _tls(config: Config) -> ssl.SSLContext | None:
    if config.tls_cert is None or config.tls_key is None:
        return None
    try:
        return server_tls_context(config.tls_cert, config.tls_key)
    except (OSError, ssl.SSLError) as exc:
        raise ConfigError("MYERS4_TLS_CERT / MYERS4_TLS_KEY cannot be loaded") from exc


def check_health(config: Config) -> bool:
    host = {"0.0.0.0": "127.0.0.1", "::": "::1"}.get(config.listen_host, config.listen_host)  # noqa: S104
    connection: http.client.HTTPConnection
    try:
        if config.tls_cert is None:
            connection = http.client.HTTPConnection(host, config.listen_port, timeout=5)
        else:
            # Trust the configured certificate. Its name need not match the local address.
            context = ssl.create_default_context()
            context.load_verify_locations(config.tls_cert)
            context.check_hostname = False
            connection = http.client.HTTPSConnection(
                host, config.listen_port, timeout=5, context=context
            )
        try:
            connection.request("GET", "/healthz")
            return connection.getresponse().status == 200
        finally:
            connection.close()
    except (OSError, http.client.HTTPException):
        return False


async def serve(config: Config, core: Core) -> None:
    api = HttpApi(core, config.agent_tokens)
    port = await api.start(config.listen_host, config.listen_port, _tls(config))
    log.info("listening on port %d (%s)", port, "TLS" if config.tls_cert else "plain, loopback")

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for number in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(number, stop.set)

    bot: asyncio.Task[None] | None = None
    if config.discord_enabled:
        try:
            from .discord_bot import run_bot

            bot = asyncio.create_task(run_bot(config, core))
        except ImportError:
            log.error("discord.py is not installed; running without Discord")

    try:
        while not stop.is_set():
            try:
                core.tick()
            except sqlite3.Error as exc:
                log.error("housekeeping failed: %s", type(exc).__name__)
            if bot is None:
                core.drain_notifications()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), 1)
    finally:
        if bot is not None:
            bot.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await bot
        await api.stop()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="myers4_service")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--check-config", action="store_true")
    group.add_argument("--health", action="store_true")
    group.add_argument("--backup", metavar="PATH", type=Path)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

    try:
        config = load_config(os.environ)
        if args.health:
            healthy = check_health(config)
            print("ok" if healthy else "not healthy")
            return 0 if healthy else 1
        if args.backup is not None:
            backup_database(config.db_path, args.backup)
            print("backup written")
            return 0
        load_maps(config.maps_file)
        _tls(config)
        if args.check_config:
            print("configuration ok")
            return 0
        store = Store(config.db_path)
        try:
            asyncio.run(serve(config, build_core(config, store)))
        finally:
            store.close()
    except ConfigError as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return 2
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
