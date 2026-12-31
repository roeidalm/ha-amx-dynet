"""Standalone tests for both transports."""

import hashlib
import sys
import unittest
from pathlib import Path
from struct import pack

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "custom_components" / "amx_dynet")
)
import dynet
import icsp


def hello():
    return icsp.Frame(0, 7, 0x97, pack(">HH", 0, 7) + bytes(26))


class TestICSP(unittest.TestCase):
    def setUp(self):
        self.p = icsp.Panel(11007, "192.168.1.7")

    def test_control_matches_tpanel(self):
        # SHA256 of 768 independent newline-separated hex vectors generated with
        # TPanel C++ makeBuffer(), see README. The commands use fixed counters.
        self.p.system = 7
        self.p.ready = True
        chunks = []
        for i in range(256):
            key = f"channel {i % 21 + 1} {i + 100}"
            self.p.sequence = i
            chunks.append(self.p.action(key)[:31])
            self.p.sequence = (i - 1) & 65535
            chunks.append(self.p.action(key)[31:])
            self.p.sequence = i
            chunks.append(self.p.action(f"level {i % 21 + 1} {i % 13 + 1}", i))
        data = "".join(c.hex() + "\n" for c in chunks).encode()
        self.assertEqual(
            hashlib.sha256(data).hexdigest(),
            "24e9cdd585ef51452fde1c3d4df5142f9ee7b14fe1b9f8a973613aed1940fc76",
        )

    def test_no_write_before_ready(self):
        with self.assertRaises(icsp.Unsupported):
            self.p.action("channel 1 1")
        for frame in (hello(), hello()):
            self.p.handle(frame)
            with self.assertRaises(icsp.Unsupported):
                self.p.action("channel 1 1")
        self.assertTrue(self.p.advertised)
        body = pack(">4H", 11007, 2, 7, 3)
        self.assertEqual(
            self.p.handle(icsp.Frame(11007, 7, 6, body))[1], ("channel 2 3", True)
        )
        self.assertTrue(self.p.ready)
        for k in ["level 0 1", "level 1 14", "level 22 1", "channel 1 4000"]:
            with self.assertRaises(ValueError):
                self.p.action(k, 5)
        with self.assertRaises(ValueError):
            self.p.action("level 1 1", 256)

    def test_ignore_other_addresses_and_strings(self):
        self.p.handle(hello())
        for target, dev, system, op in [
            (11008, 11007, 7, 6),
            (11007, 11006, 7, 6),
            (11007, 11007, 9, 7),
            (0, 11007, 7, 12),
            (0, 11007, 7, 0x204),
        ]:
            data = pack(">4H", dev, 1, system, 1)
            self.assertEqual(self.p.handle(icsp.Frame(target, 7, op, data)), ([], None))
        self.assertFalse(self.p.ready)

    def test_bad_greetings(self):
        for code in [2, 0x204, 10, 0x10, 0x97, 0x7777]:
            with self.assertRaises(icsp.Unsupported):
                self.p.handle(icsp.Frame(0, 1, code, b""))
        with self.assertRaises(ValueError):
            icsp.Panel(1, "127.0.0.1")

    def test_corruption(self):
        raw = self.p.handle(hello())[0][0]
        self.assertEqual(icsp.decode(raw).opcode, 0x97)
        for index in range(len(raw)):
            corrupt = bytearray(raw)
            corrupt[index] ^= 2
            with self.assertRaises(icsp.Unsupported):
                icsp.decode(corrupt)
        for size in range(len(raw)):
            with self.assertRaises(icsp.Unsupported):
                icsp.decode(raw[:size])

    def test_signed_level_feedback(self):
        self.p.handle(hello())
        data = pack(">4HBh", 11007, 1, 7, 3, 0x21, -42)
        self.assertEqual(
            self.p.handle(icsp.Frame(11007, 7, 10, data))[1], ("level 1 3", -42)
        )

    def test_port_capabilities(self):
        self.p.handle(hello())
        for code in range(0x11, 0x16):
            payload = pack(">3H", 11007, 1, 7) + (b"\x00\x01" if code == 0x15 else b"")
            reply = self.p.handle(icsp.Frame(11007, 7, code, payload))[0]
            self.assertEqual(icsp.decode(reply[0]).opcode, code + 0x80)


class TestDyNet(unittest.TestCase):
    def test_split_garbage(self):
        light = dynet.command(dynet.Point("light", 1, 5), 40)
        preset = dynet.command(dynet.Point("preset", 1, 4))
        stream = dynet.Stream()
        self.assertEqual(list(stream.feed(b"garbage" + light[:4])), [])
        self.assertEqual(
            list(stream.feed(light[4:] + preset)),
            [dynet.decode(light), dynet.decode(preset)],
        )

    def test_reject_broadcast(self):
        for area in (0, 255):
            with self.assertRaises(ValueError):
                dynet.Point("light", area, 1)
        data = bytes([28, 0, 0, 0, 0, 0, 255])
        self.assertIsNone(dynet.decode(data + bytes([-sum(data) % 256])))
