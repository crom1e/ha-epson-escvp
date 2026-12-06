"""Fixtures incl. a fake ESC/VP.net projector."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.epson_escvp.const import DOMAIN

pytest_plugins = "pytest_homeassistant_custom_component"

SLOTS = {1: (360, 564, 631, 531), 2: (137, 545, 666, 522), 3: (194, 545, 660, 522), 4: (348, 565, 630, 532)}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    return


@dataclass
class FakeProjector:
    port: int = 0
    power: str = "01"
    delay: float = 0.0
    password: str | None = None
    lens: list[int] = field(default_factory=lambda: [100, 100, 100, 100])
    log: list[str] = field(default_factory=list)
    supported: set[str] = field(default_factory=lambda: {"MUTE", "OVSCAN", "BRIGHT"})
    values: dict[str, str] = field(default_factory=lambda: {"MUTE": "OFF", "OVSCAN": "00", "BRIGHT": "128"})

    def handle(self, cmd: str) -> str:
        self.log.append(cmd)
        if cmd.endswith("?"):
            key = cmd[:-1]
            static = {
                "PWR": self.power,
                "LAMP": "1234",
                "SNO": "TESTSERIAL",
                "VER": "1.00\rVER=----\rVER=01.17.01.00",
                "SOURCE": "30",
                "SOURCELIST": "20 PC 30 HDMI1 53 LAN A0 HDMI2",
                "ASPECT": "00",
                "CMODE": "15",
                "ERR": "00",
                "ZOOM": str(self.lens[0]),
                "FOCUS": str(self.lens[1]),
                "LENS": str(self.lens[2]),
                "HLENS": str(self.lens[3]),
            }
            if key in static:
                if self.power != "01" and key not in ("PWR", "LAMP", "SNO", "VER"):
                    return "ERR\r:"
                return f"{key}={static[key]}\r:"
            if key in self.supported and self.power == "01":
                return f"{key}={self.values[key]}\r:"
            return "ERR\r:"
        name, _, arg = cmd.partition(" ")
        if name == "POPLP":
            slot = int(arg, 16)
            if slot not in SLOTS or self.power != "01":
                return "ERR\r:"
            return f"@DELAY{slot}"
        if name == "PWR":
            self.power = "01" if arg == "ON" else "00"
            return ":"
        if name in ("PUSHLP",):
            return ":"
        if name in self.supported:
            self.values[name] = arg
            return ":"
        if name == "ASPECT" and arg == "30":
            return "ERR\r:"
        return ":" if name in ("SOURCE", "ASPECT", "CMODE", "KEY", "ZOOM") else "ERR\r:"


async def _serve(fp: FakeProjector, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
    try:
        hs = await reader.readexactly(16)
        extra = await reader.readexactly(18) if hs[15] else b""
        if fp.password is not None:
            status = 0x20 if extra[2:].rstrip(b"\x00") == fp.password.encode() else 0x43
        else:
            status = 0x20
        writer.write(b"ESC/VP.net\x10\x03\x00\x00" + bytes([status]) + b"\x00")
        await writer.drain()
        if status != 0x20:
            return
        while True:
            line = await reader.readuntil(b"\r")
            reply = fp.handle(line[:-1].decode())
            if reply.startswith("@DELAY"):
                await asyncio.sleep(fp.delay)
                fp.lens = list(SLOTS[int(reply[6:])])
                reply = ":"
            writer.write(reply.encode())
            await writer.drain()
    except (asyncio.IncompleteReadError, ConnectionError):
        pass
    finally:
        writer.close()


@pytest.fixture
async def projector(socket_enabled) -> AsyncGenerator[FakeProjector]:
    fp = FakeProjector()
    server = await asyncio.start_server(lambda r, w: _serve(fp, r, w), "127.0.0.1", 0)
    fp.port = server.sockets[0].getsockname()[1]
    yield fp
    server.close()
    await server.wait_closed()


@pytest.fixture
def entry(projector: FakeProjector) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id="TESTSERIAL",
        title="Epson TESTSERIAL",
        data={"host": "127.0.0.1", "port": projector.port, "password": ""},
        options={"slot_1": "Scope", "slot_2": "Flat", "slot_3": "Wide", "tolerance": 5},
    )
