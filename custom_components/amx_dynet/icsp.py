"""Bounded plain ICSP panel subset, based on TPanel (see NOTICE).
SPDX-License-Identifier: GPL-3.0-or-later
No authentication, files, management or executable panel commands.
"""

from dataclasses import dataclass
from ipaddress import IPv4Address
from struct import Struct, pack, unpack_from

HANDLED = {
    2,
    6,
    7,
    10,
    0x10,
    0x11,
    0x12,
    0x13,
    0x14,
    0x15,
    0x17,
    0x18,
    0x19,
    0x86,
    0x87,
    0x88,
    0x89,
    0x8A,
    0x97,
    0x501,
}
HEADER = Struct(">BHBB6HBHH")
PORTS, CHANNELS, LEVELS = 21, 3957, 13
TYPES = {0x10: "B", 0x11: "b", 0x20: "H", 0x21: "h", 0x40: "I", 0x41: "i"}


class Unsupported(ValueError):
    """A rejected or unsupported session must be closed, never downgraded."""


@dataclass(frozen=True)
class Frame:
    target: int
    system: int
    opcode: int
    data: bytes


def decode(raw: bytes) -> Frame:
    if not 23 <= len(raw) <= 4118 or sum(raw[:-1]) % 256 != raw[-1]:
        raise Unsupported("invalid_frame")
    start, length, sep, kind, _, target, _, system, _, _, marker, _, opcode = (
        HEADER.unpack_from(raw)
    )
    if (
        start != 2
        or length + 4 != len(raw)
        or sep not in (2, 18)
        or kind != 0
        or marker != 15
    ):
        raise Unsupported("unsupported")
    return Frame(target, system, opcode, raw[22:-1])


async def receive(reader) -> Frame:
    prefix = await reader.readexactly(3)
    length = int.from_bytes(prefix[1:], "big")
    if prefix[0] != 2 or not 19 <= length <= 4114:
        raise Unsupported("unsupported")
    return decode(prefix + await reader.readexactly(length + 1))


def greeting(frame):
    """Only a recognizable master device announcement or device-info request."""
    if frame.opcode == 0x97 and len(frame.data) >= 30:
        return
    if frame.opcode == 0x17 and len(frame.data) == 4:
        return
    raise Unsupported("unsupported")


class Panel:
    def __init__(self, panel: int, local_ip: str):
        if not 10000 <= panel <= 19999:
            raise ValueError("Invalid AMX device number")
        self.device = panel
        self.addr = b"\x02\x04" + IPv4Address(local_ip).packed
        self.system = None
        self.sequence = 0
        self.advertised = False
        self.ready = False

    def _out(self, op, port, payload, sep=2):
        self.sequence = (self.sequence + 1) & 65535
        raw = (
            HEADER.pack(
                2,
                len(payload) + 19,
                sep,
                0,
                1,
                0,
                1,
                self.system,
                self.device,
                port,
                15,
                self.sequence,
                op,
            )
            + payload
        )
        return raw + bytes([sum(raw) % 256])

    def _info(self):
        # TPanel's default compatibility profile. Use our own product labels.
        result = []
        for index, name in [(0, b"HA Local Panel"), (2, b"Python")]:
            prefix = pack(
                ">HHHBBHH16sH",
                self.device,
                self.system,
                0,
                index,
                0,
                1,
                0x163,
                f"HA-{self.device}".encode(),
                0x290 + bool(index),
            )
            payload = prefix + b"v0.7.0\0" + name + b"\0Home Assistant\0" + self.addr
            result.append(self._out(0x97, 0, payload, 2 if index else 18))
        return result

    def _capability(self, op, port=0):
        if op == 0x90:
            data = pack(">HHH", self.device, self.system, PORTS)
        else:
            data = pack(">HHH", self.device, port, self.system)
            if op in (0x91, 0x92):
                data += pack(">H", CHANNELS if op == 0x91 else LEVELS)
            else:
                data += pack(">BH", 1, 199)
        return self._out(op, port, data)

    def handle(self, frame):
        """Return (protocol replies, optional observed point). Never send presses here."""
        code, data = frame.opcode, frame.data
        if code == 2:
            raise Unsupported("rejected")
        if self.system is None:
            greeting(frame)
            system = frame.system or unpack_from(">H", data, 2)[0]
            if not system or frame.target not in (0, self.device, 65535):
                raise Unsupported("wrong_panel")
            self.system = system
            return self._info(), None
        if frame.target not in (0, self.device, 65535) or frame.system not in (
            0,
            self.system,
        ):
            return [], None
        if code == 0x17 and len(data) == 4:
            return self._info(), None
        if code == 0x97 and len(data) >= 30 and not self.advertised:
            self.advertised = True
            replies = [self._capability(n) for n in range(0x90, 0x95)]
            replies.append(self._out(0x98, 0, pack(">HH", self.device, self.system)))
            return replies, None
        if code == 0x501 and len(data) == 4:
            if self.advertised and frame.target == self.device:
                self.ready = True
            return [
                self._out(
                    0x581,
                    0,
                    pack(">4H", self.device, self.system, 1, 0x163) + self.addr,
                )
            ], None
        if code == 0x10 and len(data) == 4:
            return [self._capability(0x90)], None
        if code in (0x11, 0x12, 0x13, 0x14, 0x15) and len(data) == (
            8 if code == 0x15 else 6
        ):
            device, port, system = unpack_from(">3H", data)
            if device != self.device or port > PORTS or system not in (0, self.system):
                return [], None
            if code == 0x15:
                return [self._out(0x95, port, data + bytes([len(TYPES), *TYPES]))], None
            return [self._capability(code + 0x80, port)], None
        if (
            code in (6, 7, 0x18, 0x19, 0x86, 0x87, 0x88, 0x89, 10, 0x8A)
            and len(data) >= 8
        ):
            device, port, system, number = unpack_from(">4H", data)
            if (
                device != self.device
                or system not in (0, self.system)
                or not 1 <= port <= PORTS
            ):
                return [], None
            if code in (10, 0x8A):
                if not 1 <= number <= LEVELS or len(data) < 10 or data[8] not in TYPES:
                    return [], None
                fmt = Struct(">" + TYPES[data[8]])
                if len(data) != 9 + fmt.size:
                    return [], None
                value = fmt.unpack_from(data, 9)[0]
                key = f"level {port} {number}"
            else:
                if len(data) != 8 or not 1 <= number <= CHANNELS:
                    return [], None
                value = code in (6, 0x18, 0x86, 0x88)
                key = f"channel {port} {number}"
            self.ready = True
            return [], (key, value)
        # Ignore unsupported commands including strings and file transfers.
        return [], None

    def action(self, key, value=None):
        """Build an atomic press/release pair or an explicitly mapped dimmer value."""
        if not self.ready:
            raise Unsupported("waiting")
        kind, p, n = key.split()
        port, number = int(p), int(n)
        if not 1 <= port <= PORTS:
            raise ValueError("port")
        address = pack(">4H", self.device, port, self.system, number)
        if kind == "channel" and 1 <= number <= CHANNELS and value is None:
            return self._out(0x84, port, address) + self._out(0x85, port, address)
        if (
            kind == "level"
            and 1 <= number <= LEVELS
            and type(value) is int
            and 0 <= value <= 255
        ):
            return self._out(0x8A, port, address + pack(">BH", 0x20, value))
        raise ValueError("Unsupported control")
