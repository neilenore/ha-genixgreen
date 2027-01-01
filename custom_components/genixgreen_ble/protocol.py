"""GenixGreen status protocol.

Derived from the GenixGreen and CBT Power VB modules of aiobmsble,
Copyright (c) 2024-present Patrick Loschmidt, Apache-2.0,
https://github.com/patman15/aiobmsble. Changed: rewritten as plain functions, read-only.
"""

from __future__ import annotations

from dataclasses import dataclass

_HEX = frozenset(b"0123456789ABCDEFabcdef")


class ProtocolError(Exception):
    """The battery sent something that is not a valid reply."""


@dataclass(frozen=True, slots=True)
class BatteryData:
    """One reading of one battery."""

    voltage: float
    current: float
    power: float
    soc: int
    soh: int
    remaining_ah: float
    full_ah: float
    pack: int
    status_code: str
    charged_kwh: float | None
    discharged_kwh: float | None
    cycles: int
    cells: tuple[float, ...]
    temperatures: tuple[int | None, ...]

    @property
    def runtime(self) -> float | None:
        """Hours until empty at the present current. None while charging or idle."""
        return round(self.remaining_ah / -self.current, 2) if self.current < 0 else None

    @property
    def stored_kwh(self) -> float:
        """Energy left, at the nominal 3.2 V per cell."""
        return round(self.remaining_ah * 3.2 * len(self.cells) / 1000, 2)

    @property
    def lowest_cell(self) -> int | None:
        """Number of the cell with the lowest voltage, the first one if several share it."""
        return None if (low := self.cell_min) is None else self.cells.index(low) + 1

    @property
    def highest_cell(self) -> int | None:
        """Number of the cell with the highest voltage, the first one if several share it."""
        return None if (high := self.cell_max) is None else self.cells.index(high) + 1

    @property
    def cell_min(self) -> float | None:
        """Lowest cell voltage."""
        return min((c for c in self.cells if c), default=None)

    @property
    def cell_max(self) -> float | None:
        """Highest cell voltage."""
        return max((c for c in self.cells if c), default=None)

    @property
    def cell_difference(self) -> int | None:
        """Gap between the highest and lowest cell in mV."""
        low, high = self.cell_min, self.cell_max
        return None if low is None or high is None else round((high - low) * 1000)


def _checksum(data: bytes) -> int:
    return ((sum(data) ^ 0xFFFF) + 1) & 0xFFFF


def _build(cmd: int) -> bytes:
    text = bytes([0xE1, 0x00, 0x46, cmd, 0x00, 0x00]).hex().upper().encode()
    return b"~" + text + b"%04X" % _checksum(text) + b"\r"


# The only command this integration ever sends: "report your status".
STATUS_REQUEST = _build(0x42)


def extract_frame(buffer: bytes) -> bytes | None:
    """Return the first complete frame in the buffer, if there is one."""
    start = buffer.find(b"~")
    if start < 0:
        return None
    end = buffer.find(b"\r", start)
    return None if end < 0 else buffer[start : end + 1]


def _u16(data: bytes, pos: int, signed: bool = False) -> int:
    return int.from_bytes(data[pos : pos + 2], "big", signed=signed)


def parse_status(frame: bytes) -> BatteryData:
    """Check and decode a status reply."""
    text = frame[1:-1]
    if frame[:1] != b"~" or frame[-1:] != b"\r" or len(text) < 24:
        raise ProtocolError("incomplete reply")
    if len(text) % 2 or not set(text) <= _HEX:
        raise ProtocolError("unexpected reply format")
    if _checksum(text[:-4]) != int(text[-4:], 16):
        raise ProtocolError("wrong checksum")
    msg = bytes.fromhex(text[:-4].decode())
    if msg[0] != 0xE1:
        raise ProtocolError(f"unknown protocol version 0x{msg[0]:02X}")

    count = msg[7]
    temp_pos = 8 + 2 * count
    if temp_pos >= len(msg):
        raise ProtocolError("reply too short")
    temp_count = msg[temp_pos]
    base = temp_pos + 1 + 2 * temp_count
    if base + 13 > len(msg):
        raise ProtocolError("reply too short")

    temps = (_u16(msg, temp_pos + 1 + 2 * i) for i in range(temp_count))
    voltage = _u16(msg, base + 2) / 100
    # Lifetime totals, at the end: charged Ah, charged Wh, discharged Ah, discharged Wh.
    totals = msg[base + 19 : base + 35]
    complete = len(totals) == 16
    current = _u16(msg, base, signed=True) / 100
    return BatteryData(
        voltage=voltage,
        current=current,
        power=round(voltage * current, 1),
        remaining_ah=_u16(msg, base + 4) / 100,
        full_ah=_u16(msg, base + 7) / 100,
        pack=msg[1],
        # Not decoded yet. All zero in normal use, so a change is worth a look.
        status_code=msg[base + 13 : base + 19].hex().upper(),
        charged_kwh=int.from_bytes(totals[4:8], "big") / 1000 if complete else None,
        discharged_kwh=int.from_bytes(totals[12:16], "big") / 1000 if complete else None,
        cycles=_u16(msg, base + 9),
        soc=msg[base + 11],
        soh=msg[base + 12],
        cells=tuple(_u16(msg, 8 + 2 * i) / 1000 for i in range(count)),
        temperatures=tuple(raw - 40 if raw else None for raw in temps),
    )
