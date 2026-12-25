"""Minimal XBDM client: two status reads, one command write, title query and relaunch.

Deliberately no generic command, memory or file access in the public surface.
"""

import socket
import struct
import threading
import time
from collections.abc import Callable
from typing import TypeVar

from .config import valid_console_path

MAX_FILE = 16 * 1024
_MAX_LINE = 4096
_MAX_LINES = 64

T = TypeVar("T")


class XbdmError(Exception):
    """The console could not be reached or spoke something unexpected."""


class XbdmClient:
    """Blocking and thread-safe. One connection, reopened after any failure."""

    def __init__(
        self,
        host: str,
        port: int,
        mod_path: str,
        title_path: str | None = None,
        timeout: float = 5.0,
    ) -> None:
        for path in (mod_path, title_path):
            if path is not None and not valid_console_path(path):
                raise ValueError("unsafe console path")
        self._address = (host, port)
        self._io = mod_path.rstrip("\\") + "\\io\\"
        self._title_path = title_path
        self._timeout = timeout
        self._sock: socket.socket | None = None
        self._buffer = bytearray()
        self._deadline = 0.0
        self._lock = threading.Lock()

    def read_status(self, slot: int) -> bytes | None:
        """Return the file content, or None if it is missing or locked."""
        if slot not in (0, 1):
            raise ValueError("slot must be 0 or 1")

        def operation() -> bytes | None:
            code, _ = self._command(f'getfile name="{self._io}status{slot}.txt"')
            if code >= 400:
                return None
            if code != 203:
                raise XbdmError("unexpected reply to getfile")
            (length,) = struct.unpack("<I", self._read_exact(4))
            if length > MAX_FILE:
                raise XbdmError("status file too large")
            return self._read_exact(length)

        return self._run(operation)

    def write_command(self, data: bytes) -> None:
        if len(data) > MAX_FILE:
            raise ValueError("command file too large")

        def operation() -> None:
            code, _ = self._command(f'sendfile name="{self._io}cmd.txt" length=0x{len(data):x}')
            if code != 204:
                raise XbdmError("console refused the command file")
            self._send(data)
            if self._reply()[0] != 200:
                raise XbdmError("command file was not stored")

        self._run(operation)

    def running_title(self) -> str:
        def operation() -> str:
            code, _ = self._command("xbeinfo running")
            if code != 202:
                raise XbdmError("unexpected reply to xbeinfo")
            name = ""
            for _count in range(_MAX_LINES):
                line = self._read_line()
                if line == ".":
                    return name
                if line.startswith('name="'):
                    name = line[6:].split('"', 1)[0]
            raise XbdmError("endless multiline reply")

        return self._run(operation)

    def launch_title(self) -> None:
        """Start the configured title. There is no way to pass another path."""
        path = self._title_path
        if path is None:
            raise XbdmError("no title path configured")
        directory = path.rsplit("\\", 1)[0]

        def operation() -> None:
            code, _ = self._command(f'magicboot title="{path}" directory="{directory}"')
            if code != 200:
                raise XbdmError("console refused to launch the title")

        try:
            self._run(operation)
        finally:
            self.close()  # the console drops debug connections when a title starts

    def close(self) -> None:
        with self._lock:
            self._drop()

    def _run(self, operation: Callable[[], T]) -> T:
        with self._lock:
            self._deadline = time.monotonic() + self._timeout
            try:
                if self._sock is None:
                    self._connect()
                return operation()
            except OSError as error:
                self._drop()
                raise XbdmError(f"connection failed: {type(error).__name__}") from error
            except XbdmError:
                self._drop()
                raise

    def _connect(self) -> None:
        self._sock = socket.create_connection(self._address, timeout=self._timeout)
        if self._reply()[0] != 201:
            raise XbdmError("no XBDM greeting")

    def _drop(self) -> None:
        if self._sock is not None:
            self._sock.close()
            self._sock = None
        self._buffer.clear()

    def _socket(self) -> socket.socket:
        if self._sock is None:
            raise XbdmError("not connected")
        remaining = self._deadline - time.monotonic()
        if remaining <= 0:
            raise XbdmError("timed out")
        self._sock.settimeout(remaining)
        return self._sock

    def _send(self, data: bytes) -> None:
        self._socket().sendall(data)

    def _fill(self) -> None:
        chunk = self._socket().recv(4096)
        if not chunk:
            raise XbdmError("connection closed")
        self._buffer += chunk

    def _read_line(self) -> str:
        while (end := self._buffer.find(b"\r\n")) < 0:
            if len(self._buffer) > _MAX_LINE:
                raise XbdmError("line too long")
            self._fill()
        line = bytes(self._buffer[:end]).decode("latin-1")
        del self._buffer[: end + 2]
        return line

    def _read_exact(self, length: int) -> bytes:
        while len(self._buffer) < length:
            self._fill()
        data = bytes(self._buffer[:length])
        del self._buffer[:length]
        return data

    def _reply(self) -> tuple[int, str]:
        line = self._read_line()
        if len(line) < 4 or not (line[:3].isascii() and line[:3].isdigit()) or line[3] != "-":
            raise XbdmError("malformed reply")
        return int(line[:3]), line[4:].strip()

    def _command(self, text: str) -> tuple[int, str]:
        self._send(text.encode("ascii") + b"\r\n")
        return self._reply()
