"""Small DyNet 1 logical subset. Addresses here are one-based."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Point:
    kind: str
    area: int
    number: int

    def __post_init__(self):
        if self.kind not in ("light", "preset") or not (
            1 <= self.area <= 254 and 1 <= self.number <= 254
        ):
            raise ValueError("Unsupported point")

    @property
    def key(self):
        return f"{self.kind} {self.area} {self.number}"


@dataclass(frozen=True)
class Observation:
    point: Point
    level: int | None = None
    report: bool = False


def decode(frame: bytes) -> Observation | None:
    if len(frame) != 8 or sum(frame) % 256 or frame[0] != 28 or frame[6] != 255:
        return None
    _, area, a, op, b, c, _, _ = frame
    if area in (0, 255):
        return None
    if op == 96:
        number, raw = a + 1, c
    elif 128 <= op <= 131:
        number, raw = 4 * ((b + 1) % 256) + op - 127, a
    else:
        if op in (98, 101):
            number = a + 1
        elif op <= 3 or 10 <= op <= 13:
            number = 8 * c + (op if op <= 3 else op - 6) + 1
        else:
            return None
        if number <= 254:
            return Observation(Point("preset", area, number), report=op == 98)
        return None
    if number > 254 or raw == 0:
        return None
    return Observation(
        Point("light", area, number), round((255 - raw) * 255 / 254), op == 96
    )


class Stream:
    """Reassemble fragmented messages and resynchronize after bad checksums."""

    def __init__(self):
        self.buf = bytearray()

    def feed(self, data):
        self.buf.extend(data)
        while len(self.buf) >= 8:
            if self.buf[0] != 28 or sum(self.buf[:8]) % 256:
                del self.buf[0]
                continue
            result = decode(self.buf[:8])
            del self.buf[:8]
            if result:
                yield result


def _packet(area, a, op, b, c):
    head = bytes((28, area, a, op, b, c, 255))
    return head + bytes((-sum(head) % 256,))


def command(point: Point, brightness: int | None = None) -> bytes:
    index = point.number - 1
    if point.kind == "preset":
        if brightness is not None:
            raise ValueError("Presets have no brightness")
        bank, slot = divmod(index, 8)
        return _packet(point.area, 25, slot if slot < 4 else slot + 6, 0, bank)
    if type(brightness) is not int or not 0 <= brightness <= 255:
        raise ValueError("Invalid brightness")
    bank, slot = divmod(index, 4)
    return _packet(
        point.area,
        int(255 - 254 * (brightness / 255)),
        128 + slot,
        (bank - 1) % 256,
        25,
    )


def query(point: Point) -> bytes:
    if point.kind != "light":
        raise ValueError("Only mapped channel levels can be queried")
    return _packet(point.area, point.number - 1, 97, 0, 0)
