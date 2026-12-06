"""Minimal async ESC/VP.net client."""

from __future__ import annotations

import asyncio
import contextlib

from .const import COMMAND_TIMEOUT

HANDSHAKE = b"ESC/VP.net\x10\x03\x00\x00\x00\x00"
HANDSHAKE_PASSWORD_HEADER = b"ESC/VP.net\x10\x03\x00\x00\x00\x01"
HANDSHAKE_OK = 0x20
HANDSHAKE_AUTH = 0x43
ERR = "ERR"


class EpsonError(Exception):
    """Base error."""


class EpsonConnectionError(EpsonError):
    """Cannot connect / protocol failure."""


class EpsonAuthError(EpsonError):
    """Password required or wrong."""


class EpsonClient:
    """Short-lived-connection client; every operation is serialised by one lock."""

    def __init__(self, host: str, port: int, password: str | None = None) -> None:
        self.host = host
        self.port = port
        self.password = password or None
        self.lock = asyncio.Lock()

    async def _open(self, timeout: float) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        try:
            reader, writer = await asyncio.wait_for(asyncio.open_connection(self.host, self.port), timeout)
        except (OSError, TimeoutError) as err:
            raise EpsonConnectionError(str(err) or "connection failed") from err
        ok = False
        try:
            if self.password:
                # Best effort: password header (type 0x01, plain text, 16 bytes padded).
                pw = self.password.encode()[:16].ljust(16, b"\x00")
                writer.write(HANDSHAKE_PASSWORD_HEADER + b"\x01\x01" + pw)
            else:
                writer.write(HANDSHAKE)
            await writer.drain()
            reply = await asyncio.wait_for(reader.readexactly(16), timeout)
            if not reply.startswith(b"ESC/VP.net"):
                raise EpsonConnectionError("not an ESC/VP.net device")
            if reply[14] == HANDSHAKE_AUTH:
                raise EpsonAuthError("password required or wrong")
            if reply[14] != HANDSHAKE_OK:
                raise EpsonConnectionError(f"handshake refused (0x{reply[14]:02x})")
            ok = True
        except (OSError, TimeoutError, asyncio.IncompleteReadError) as err:
            raise EpsonConnectionError("handshake failed") from err
        finally:
            if not ok:  # also runs on cancellation
                await self._close(writer)
        return reader, writer

    @staticmethod
    async def _close(writer: asyncio.StreamWriter) -> None:
        writer.close()
        with contextlib.suppress(OSError, asyncio.CancelledError):
            await writer.wait_closed()

    @staticmethod
    async def _exchange(
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        command: str,
        timeout: float,
    ) -> str:
        try:
            writer.write(command.encode() + b"\r")
            await writer.drain()
            raw = await asyncio.wait_for(reader.readuntil(b":"), timeout)
        except (OSError, TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError) as err:
            raise EpsonConnectionError(f"command {command!r} failed") from err
        text = raw.decode(errors="replace").rstrip(":").replace("\r\n", "\n").replace("\r", "\n").strip()
        return text

    async def batch(self, commands: list[tuple[str, float]], *, connect_timeout: float = COMMAND_TIMEOUT) -> list[str]:
        """Run commands on one connection. Returns raw replies ('' for plain OK)."""
        async with self.lock:
            reader, writer = await self._open(connect_timeout)
            try:
                return [await self._exchange(reader, writer, c, t) for c, t in commands]
            finally:
                await self._close(writer)

    async def command(self, command: str, timeout: float = COMMAND_TIMEOUT) -> str:
        """Run a single command and return the raw reply."""
        return (await self.batch([(command, timeout)], connect_timeout=min(timeout, 10)))[0]

    async def query_many(self, keys: list[str], timeout: float = COMMAND_TIMEOUT) -> dict[str, str | None]:
        """Query several ``KEY?`` values; ERR/unsupported -> None."""
        replies = await self.batch([(f"{k}?", timeout) for k in keys])
        return {k: parse_value(k, r) for k, r in zip(keys, replies, strict=True)}


def parse_value(key: str, reply: str) -> str | None:
    """Extract VALUE from the first line of a ``KEY=VALUE`` reply."""
    first = reply.split("\n", 1)[0].strip()
    prefix = f"{key}="
    if first.startswith(prefix):
        return first[len(prefix) :]
    return None


def parse_sourcelist(value: str | None) -> dict[str, str]:
    """Parse ``20 PC 30 HDMI1`` into {code: name}."""
    if not value:
        return {}
    parts = value.split()
    return {parts[i]: parts[i + 1] for i in range(0, len(parts) - 1, 2)}
