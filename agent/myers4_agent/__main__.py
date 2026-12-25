"""python -m myers4_agent [--mock] [--check-config | --health | --probe]"""

import argparse
import asyncio
import json
import logging
import os
import signal
import sys
import time

from .config import Config, ConfigError, load
from .hostfiles import parse_status
from .mock_console import MOCK_MOD_PATH, MOCK_TITLE_PATH, MockConsole
from .runner import Agent, is_game_title
from .state import State
from .uplink import Uplink
from .xbdm import XbdmClient, XbdmError

HEALTH_MAX_AGE = 90.0


def console_client(config: Config) -> XbdmClient:
    return XbdmClient(config.console_host, config.console_port, config.mod_path, config.title_path)


def health(config: Config) -> int:
    try:
        data = json.loads((config.state_dir / "health.json").read_text("utf-8"))
        age = time.time() - data["updated"]
        ok_at = data["controller_ok_at"]
        sync_age = None if ok_at is None else time.time() - ok_at
        link, dropped = data["link"], data["dropped_events"]
    except (OSError, ValueError, KeyError, TypeError):
        print("unhealthy: no readable health file (is the agent running?)")
        return 1
    # controller_ok_at is as of the last heartbeat, so allow for that delay.
    healthy = age <= HEALTH_MAX_AGE and sync_age is not None and sync_age <= HEALTH_MAX_AGE
    seen = "never" if sync_age is None else f"{sync_age:.0f}s ago"
    print(
        f"{'healthy' if healthy else 'unhealthy'}: heartbeat {age:.0f}s ago, "
        f"controller sync {seen}, link {link}, dropped events {dropped}"
    )
    return 0 if healthy else 1


def probe(config: Config) -> int:
    console = console_client(config)
    try:
        title = console.running_title()
        game = is_game_title(title, config.title_path)
        print("console: answers")
        print(f"running title: {title!r} ({'CoD4' if game else 'not CoD4'})")
        for slot in (0, 1):
            data = console.read_status(slot)
            if data is None:
                result = "missing or locked"
            elif status := parse_status(data):
                result = f"readable, boot {status.boot_id}, sequence {status.sequence}"
            else:
                result = "readable but invalid or torn"
            print(f"status{slot}.txt: {result}")
    except XbdmError as error:
        print(f"console: no answer ({error})")
        return 1
    finally:
        console.close()
    return 0


async def serve(env: dict[str, str], mock: bool) -> None:
    mock_console = None
    if mock:
        mock_console = MockConsole(mod_path=env.get("MYERS4_MOD_PATH") or MOCK_MOD_PATH)
        env["MYERS4_CONSOLE_PORT"] = str(await mock_console.start())
    config = load(env)
    agent = Agent(
        config,
        console_client(config),
        Uplink(config.controller_url, config.agent_token, config.ca_file),
        State(config.state_dir),
    )
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for number in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(number, stop.set)
    logging.getLogger(__name__).info("agent started for host %s", config.host_id)
    try:
        await agent.run(stop)
    finally:
        if mock_console:
            await mock_console.stop()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="myers4_agent")
    parser.add_argument("--mock", action="store_true", help="use the built-in mock console")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--check-config", action="store_true")
    action.add_argument("--health", action="store_true")
    action.add_argument("--probe", action="store_true", help="read-only console check")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    env = dict(os.environ)
    if args.mock:
        if args.probe:
            parser.error("--probe checks a real console; do not combine it with --mock")
        env["MYERS4_CONSOLE_HOST"] = "127.0.0.1"
        env.setdefault("MYERS4_MOD_PATH", MOCK_MOD_PATH)
        env.setdefault("MYERS4_TITLE_PATH", MOCK_TITLE_PATH)
    try:
        config = load(env)
        if args.check_config:
            print("configuration ok")
            return 0
        if args.health:
            return health(config)
        if args.probe:
            return probe(config)
        asyncio.run(serve(env, args.mock))
    except ConfigError as error:
        print(f"configuration error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
