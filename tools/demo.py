"""Run the controller (Discord off) and the agent with its mock console over loopback.

Offline, temporary files only. Exits non-zero unless live status reaches the controller.
"""

import json
import os
import secrets
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import IO

REPO = Path(__file__).resolve().parents[1]
RUN_SECONDS = 20
HOST_ID = "demo-host"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
        return port


def environment(temp: Path) -> dict[str, str]:
    # Real settings in the caller's shell must not leak into the demo.
    env = {k: v for k, v in os.environ.items() if not k.startswith("MYERS4_")}
    port = free_port()
    token = secrets.token_urlsafe(32)
    env.update(
        PYTHONPATH=os.pathsep.join([str(REPO / "service"), str(REPO / "agent")]),
        PYTHONUNBUFFERED="1",
        MYERS4_HOST_ID=HOST_ID,
        MYERS4_DISCORD_ENABLED="false",
        MYERS4_AGENT_TOKENS=token,
        MYERS4_AGENT_TOKEN=token,
        MYERS4_LISTEN_PORT=str(port),
        MYERS4_CONTROLLER_URL=f"http://127.0.0.1:{port}",
        MYERS4_DB_PATH=str(temp / "demo.db"),
        MYERS4_STATE_DIR=str(temp / "agent-state"),
    )
    return env


def read_status(database: Path) -> tuple[str, dict[str, object]] | None:
    """The controller's stored (link state, last snapshot), if any yet."""
    if not database.is_file():
        return None
    try:
        db = sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)
        try:
            row = db.execute(
                "SELECT link_state, snapshot FROM host_state WHERE host_id=?", (HOST_ID,)
            ).fetchone()
        finally:
            db.close()
    except sqlite3.Error:
        return None
    if row is None or row[1] is None:
        return None
    return str(row[0]), json.loads(row[1])


def start(args: list[str], env: dict[str, str], log: IO[str]) -> "subprocess.Popen[str]":
    command = [sys.executable, "-m", *args]
    return subprocess.Popen(  # noqa: S603
        command, env=env, cwd=REPO, stdout=log, stderr=subprocess.STDOUT, text=True
    )


def watch(database: Path, processes: list["subprocess.Popen[str]"]) -> list[int]:
    sequences: list[int] = []
    deadline = time.monotonic() + RUN_SECONDS
    while time.monotonic() < deadline:
        time.sleep(2)
        if any(p.poll() is not None for p in processes):
            print("a process stopped early")
            return []
        found = read_status(database)
        if found is None:
            print("waiting for the first status")
            continue
        link, snapshot = found
        sequences.append(int(str(snapshot["sequence"])))
        print(
            f"link={link} phase={snapshot['phase']} map={snapshot['map_id']} "
            f"left={snapshot['seconds_remaining']}s humans={snapshot['human_count']} "
            f"sequence={snapshot['sequence']}"
        )
        if link != "ok":
            sequences.clear()
    return sequences


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="myers4-demo-") as name:
        temp = Path(name)
        env = environment(temp)
        logs = [temp / "controller.log", temp / "agent.log"]
        processes: list[subprocess.Popen[str]] = []
        with logs[0].open("w") as controller_log, logs[1].open("w") as agent_log:
            try:
                processes.append(start(["myers4_service"], env, controller_log))
                time.sleep(1)
                processes.append(start(["myers4_agent", "--mock"], env, agent_log))
                sequences = watch(temp / "demo.db", processes)
            finally:
                for process in reversed(processes):
                    process.terminate()
                for process in processes:
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.kill()
        passed = len(sequences) >= 2 and sequences[-1] > sequences[0]
        if not passed:
            for log in logs:
                print(f"--- {log.name}\n{log.read_text()[-3000:]}")
    print("demo passed (mock console, no Discord)" if passed else "demo FAILED")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
