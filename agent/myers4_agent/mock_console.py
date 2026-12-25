"""A loopback stand-in for the console: the XBDM subset plus a tiny simulated mod.

It models docs/protocol.md section 2, not the real game. speed is game seconds per real
second; speed=0 means time moves only through advance().
"""

import asyncio
import contextlib
import re
import struct

from .hostfiles import FALLBACK_MAP, MAP_IDS

MOCK_MOD_PATH = "Hdd:\\Games\\CoD4\\_codxe\\mods\\myers4"
MOCK_TITLE_PATH = "Hdd:\\Games\\CoD4\\default_mp.xex"
DASHBOARD = "\\Device\\Flash\\dash.xex"

IDLE_SECONDS = 3
GRACE_SECONDS = 10
ENDING_SECONDS = 5
_TICK = 0.02
_ACTIVE = ("GRACE", "HUNT", "LAST_HUMAN")


class MockConsole:
    def __init__(
        self,
        speed: float = 1.0,
        round_seconds: int = 900,
        players: tuple[str, ...] = ("Alice", "Bob"),
        mod_path: str = MOCK_MOD_PATH,
        map_id: str = FALLBACK_MAP,
    ) -> None:
        self.speed = speed
        self.round_seconds = round_seconds
        self.players = players
        self.title = MOCK_TITLE_PATH
        # Fault switches
        self.refuse = False  # drop every connection
        self.hang = False  # read commands but never reply
        self.freeze = False  # the game stops: no clock, no writes, no answers
        self.torn = False  # status writes are cut short
        self.chunk_size = 0  # >0: send replies in pieces of this size

        self.files: dict[str, bytes] = {}
        self.launches = 0
        self.history: list[str] = [map_id]
        self.map_id = map_id
        self._io = (mod_path + "\\io\\").lower()
        self._boot_number = 1000
        self._server: asyncio.Server | None = None
        self._clock: asyncio.Task[None] | None = None
        self._writers: set[asyncio.StreamWriter] = set()
        self.new_boot()

    # Simulated mod

    @property
    def boot_id(self) -> str:
        return f"b{self._boot_number}"

    def new_boot(self) -> None:
        """The game process restarted. Old files stay until overwritten."""
        self._boot_number += 1
        self.sequence = 0
        self.match_id: str | None = None
        self.phase = "IDLE"
        self.next_map: str | None = None
        self._previous_match: str | None = None
        self._round = 0
        self._left = IDLE_SECONDS
        self._played = 0
        self._since_write = 0
        self._events: list[str] = []
        self._event_number = 0
        self._acks: list[tuple[str, str, str, str]] = []
        self._awaiting_map: list[tuple[str, str]] = []  # accepted set_next_map: (id, map)
        self._event("host_ready", "-")
        for name in self.players:
            self._event("player_join", name)

    def advance(self, seconds: int = 1) -> None:
        """Run the game for whole seconds, answering any pending command first."""
        for _second in range(seconds):
            if self.freeze:
                return
            self.poll_command()
            self._second()

    def end_round(self, outcome: str, reason: str) -> None:
        if self.phase not in _ACTIVE:
            return
        self.phase = "ENDING"
        self._left = ENDING_SECONDS
        self._event("round_end", f"{outcome},{reason},{self._played}")
        self.write_status()

    def _second(self) -> None:
        self._left -= 1
        self._since_write += 1
        if self.phase in ("HUNT", "LAST_HUMAN"):
            self._played += 1
        if self._left <= 0:
            if self.phase == "IDLE":
                self._start_round()
            elif self.phase == "GRACE":
                self.phase = "HUNT" if len(self.players) > 2 else "LAST_HUMAN"
                self._left = self.round_seconds
                self.write_status()
            elif self.phase == "ENDING":
                self._change_map()
            else:
                self.end_round("humans_win", "time_expired")
        if self._since_write >= 2:
            self.write_status()

    def _start_round(self) -> None:
        self._round += 1
        self._previous_match, self.match_id = self.match_id, f"{self.boot_id}-{self._round}"
        self.phase = "GRACE"
        self._left = GRACE_SECONDS
        self._played = 0
        humans = len(self.players)
        self._event("round_start", f"{self.map_id},{humans},0")
        self.write_status()

    def _change_map(self) -> None:
        self.map_id = self.next_map or FALLBACK_MAP
        self.next_map = None
        self.history.append(self.map_id)
        for command_id, wanted in self._awaiting_map:
            if wanted == self.map_id:
                self._ack(command_id, "applied", "-")
            else:
                self._ack(command_id, "rejected", "map_change_failed")
        self._awaiting_map.clear()
        self._event("map_loaded", self.map_id)
        self._start_round()

    def _event(self, kind: str, payload: str) -> None:
        self._event_number += 1
        line = f"ev={self._event_number}|{kind}|{self.match_id or '-'}|{payload}"
        self._events = [*self._events, line][-8:]

    def _ack(self, command_id: str, state: str, reason: str) -> None:
        self._acks = [*self._acks, (command_id, state, reason, self.match_id or "-")][-4:]

    def write_status(self) -> None:
        if self.freeze:
            return
        self.sequence += 1
        self._since_write = 0
        humans = len(self.players)
        running = self.phase in _ACTIVE
        lines = [
            "M4STATUS=1",
            f"boot={self.boot_id}",
            f"seq={self.sequence}",
            f"match={self.match_id or '-'}",
            f"phase={self.phase}",
            f"map={self.map_id}",
            "mode=myers4",
            f"left={self._left if running else 0}",
            f"humans={humans}",
            "bots=0",
            f"next={self.next_map or '-'}",
            "health=ok",
            "detail=-",
            *(
                f"p={'human' if index else 'hunter'}|1|0|{name}"
                for index, name in enumerate(self.players)
            ),
            *self._events,
            *("ack=" + "|".join(ack) for ack in self._acks),
            f"end={self.sequence}",
        ]
        data = ("\n".join(lines) + "\n").encode("latin-1", "replace")
        if self.torn:
            data = data[: len(data) // 2]
        self.files[f"{self._io}status{self.sequence % 2}.txt"] = data

    def poll_command(self) -> None:
        lines = self.files.get(self._io + "cmd.txt", b"").decode("latin-1").split("\n")
        fields = dict(line.split("=", 1) for line in lines if "=" in line)
        command_id = fields.get("id", "none")
        if (
            lines[0] != "M4CMD=1"
            or command_id == "none"
            or fields.get("end") != command_id
            or any(ack[0] == command_id for ack in self._acks)
        ):
            return
        kind, wanted = fields.get("type"), fields.get("map", "")
        match_id = fields.get("match", "-")
        current = (self.match_id or "-", self._previous_match or self.match_id or "-")
        if fields.get("boot") != self.boot_id:
            self._ack(command_id, "rejected", "stale_boot")
        elif match_id not in current:
            self._ack(command_id, "rejected", "stale_match")
        elif kind == "set_next_map":
            if wanted not in MAP_IDS:
                self._ack(command_id, "rejected", "bad_map")
            elif self.phase == "ENDING" and self._left <= 1:
                self._ack(command_id, "rejected", "too_late")
            else:
                self.next_map = wanted
                self._awaiting_map.append((command_id, wanted))
                self._ack(command_id, "accepted", "-")
        elif kind == "restart_round":
            if self.phase in _ACTIVE:
                self._ack(command_id, "applied", "-")
                self.end_round("aborted", "admin_restart")
            else:
                self._ack(command_id, "rejected", "not_running")
        else:
            self._ack(command_id, "rejected", "bad_type")
        self.write_status()

    # Server

    async def start(self) -> int:
        self._server = await asyncio.start_server(self._serve, "127.0.0.1", 0)
        self.write_status()
        if self.speed > 0:
            self._clock = asyncio.create_task(self._run_clock())
        port: int = self._server.sockets[0].getsockname()[1]
        return port

    async def stop(self) -> None:
        if self._clock:
            self._clock.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._clock
        if self._server:
            self._server.close()
            for writer in list(self._writers):
                writer.close()
            await self._server.wait_closed()

    async def _run_clock(self) -> None:
        loop = asyncio.get_running_loop()
        last, owed = loop.time(), 0.0
        while True:
            await asyncio.sleep(_TICK)
            now = loop.time()
            owed += (now - last) * self.speed
            last = now
            if self.title != MOCK_TITLE_PATH:
                owed = 0.0
                continue
            if not self.freeze:
                self.poll_command()
            self.advance(int(owed))
            owed -= int(owed)

    async def _send(self, writer: asyncio.StreamWriter, data: bytes) -> None:
        size = self.chunk_size or len(data) or 1
        for start in range(0, len(data), size):
            writer.write(data[start : start + size])
            await writer.drain()
            if self.chunk_size:
                await asyncio.sleep(0.001)

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._writers.add(writer)
        try:
            if self.refuse:
                return
            await self._send(writer, b"201- connected\r\n")
            while line := await reader.readline():
                if self.refuse:
                    return
                if self.hang:
                    continue
                command = line.decode("latin-1").strip()
                if command == "bye":
                    return
                await self._handle(command, reader, writer)
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            self._writers.discard(writer)
            writer.close()

    async def _handle(
        self, command: str, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        if match := re.fullmatch(r'getfile name="([^"]*)"', command):
            data = self.files.get(match[1].lower())
            if data is None:
                await self._send(writer, b"402- file not found\r\n")
            else:
                header = b"203- binary response follows\r\n" + struct.pack("<I", len(data))
                await self._send(writer, header + data)
        elif match := re.fullmatch(r'sendfile name="([^"]*)" length=0x([0-9a-f]{1,4})', command):
            await self._send(writer, b"204- send binary data\r\n")
            self.files[match[1].lower()] = await reader.readexactly(int(match[2], 16))
            await self._send(writer, b"200- OK\r\n")
        elif command == "xbeinfo running":
            await self._send(
                writer,
                b"202- multiline response follows\r\n"
                b"timestamp=0x00000000 checksum=0x00000000\r\n"
                + f'name="{self.title}"\r\n.\r\n'.encode("latin-1"),
            )
        elif command.startswith('magicboot title="'):
            self.launches += 1
            self.title = MOCK_TITLE_PATH
            self.freeze = False
            self.new_boot()
            await self._send(writer, b"200- OK\r\n")
        else:
            await self._send(writer, b"407- unknown command\r\n")
