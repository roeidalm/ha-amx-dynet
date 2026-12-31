"""Standalone, non-networked checks of the logical profile backup format."""

from copy import deepcopy
import importlib
import json
from pathlib import Path
import sys
from types import ModuleType
import unittest

ROOT = Path(__file__).resolve().parents[1]
package = ModuleType("_amx_backup_tests")
package.__path__ = [str(ROOT / "custom_components" / "amx_dynet")]
sys.modules[package.__name__] = package
backup = importlib.import_module(f"{package.__name__}.backup")
dump_backup = backup.dump_backup
parse_backup = backup.parse_backup

UID = "012345abcdef"


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.points = {
            "channel 1 61": {"type": "button", "name": "הדלקה", "room": "סלון"},
            "channel 1 62": {
                "type": "indicator",
                "name": "כיבוי",
                "proposal": {"type": "button"},
            },
            "channel 1 63": {"type": "indicator", "name": "מצב"},
            "level 1 2": {
                "name": "יעד",
                "type": "number",
                "min": 16,
                "max": 28,
                "room": "סלון",
            },
            "level 1 3": {"name": "חיישן", "type": "temp10"},
        }
        self.device = {
            "kind": "switch",
            "name": "תאורה",
            "room": "סלון",
            "links": {
                "on": "channel 1 61",
                "off": "channel 1 62",
                "state": "channel 1 63",
            },
            "enabled": True,
        }

    def document(self):
        return {
            "format": "amx_dynet",
            "version": 1,
            "mode": "amx",
            "points": deepcopy(self.points),
            "devices": {UID: {k: v for k, v in self.device.items() if k != "enabled"}},
        }

    def reject(self, document, mode="amx"):
        raw = document if isinstance(document, bytes) else json.dumps(document).encode()
        with self.assertRaisesRegex(ValueError, "^invalid_backup$"):
            parse_backup(raw, mode)

    def test_stable_utf8_and_read_only_round_trip(self):
        original = deepcopy((self.points, self.device))
        raw = dump_backup("amx", self.points, {UID: self.device})
        self.assertIn("סלון".encode(), raw)
        self.assertNotIn(b"enabled", raw)
        self.assertEqual(set(json.loads(raw)), set(self.document()))
        points, devices = parse_backup(raw, "amx")
        self.assertEqual(devices[UID], {**self.device, "enabled": False})
        self.assertEqual(points["channel 1 61"]["room"], "סלון")
        self.assertEqual(points["channel 1 61"]["type"], "indicator")
        self.assertEqual(points["channel 1 62"], self.points["channel 1 62"])
        self.assertEqual(points["level 1 3"], self.points["level 1 3"])
        self.assertEqual(
            points["level 1 2"],
            {
                "name": "יעד",
                "room": "סלון",
                "type": "value",
                "proposal": {"type": "number", "min": 16, "max": 28},
            },
        )
        self.assertEqual(
            dump_backup("amx", dict(reversed(points.items())), devices), raw
        )
        self.assertEqual((self.points, self.device), original)

    def test_restore_active_records_never_grants_access(self):
        points, devices = parse_backup(json.dumps(self.document()).encode(), "amx")
        self.assertEqual(points["channel 1 61"]["proposal"], {"type": "button"})
        self.assertEqual(points["level 1 2"]["type"], "value")
        self.assertFalse(devices[UID]["enabled"])

    def test_dynet_and_empty(self):
        self.assertEqual(parse_backup(dump_backup("amx", {}, {}), "amx"), ({}, {}))
        raw = dump_backup(
            "dynet",
            {
                "light 3 4": {"type": "dimmer", "name": "Lamp"},
                "preset 3 5": {"type": "button", "name": "Evening"},
            },
            {},
        )
        points, devices = parse_backup(raw, "dynet")
        self.assertEqual(devices, {})
        self.assertEqual(points["light 3 4"]["type"], "value")
        self.assertEqual(points["preset 3 5"]["type"], "counter")
        self.assertEqual(points["preset 3 5"]["proposal"], {"type": "button"})
        self.reject(raw, "amx")
        with self.assertRaises(ValueError):
            dump_backup("dynet", points, {UID: self.device})
        for mode in ("demo", "listen", "unknown"):
            self.reject(
                {**self.document(), "mode": mode, "points": {}, "devices": {}}, mode
            )

    def test_schema_and_no_connection_data(self):
        doc = self.document()
        for field in doc:
            self.reject({k: v for k, v in doc.items() if k != field})
        for value in (True, "1", 1.0, 2, None):
            self.reject({**doc, "version": value})
        for field in ("host", "ip", "panel", "username", "password", "value", "state"):
            self.reject({**doc, field: "X"})
            self.reject(
                {
                    **doc,
                    "points": {"level 1 1": {"name": "x", "type": "value", field: "X"}},
                    "devices": {},
                }
            )
            with self.assertRaises(ValueError):
                dump_backup(
                    "amx",
                    {"channel 1 1": {"name": "A", "type": "button", field: "X"}},
                    {},
                )
            with self.assertRaises(ValueError):
                dump_backup("amx", self.points, {UID: {**self.device, field: "X"}})

    def test_reject_duplicate_keys_and_malformed_json(self):
        valid = json.dumps(self.document()).encode()
        for raw in (
            b"",
            b"[]",
            b"\xff",
            b"[" * 4000 + b"]" * 4000,
            b" " * backup.MAX_BYTES + valid,
            valid + b"{}",
            valid.replace(b'"version": 1', b'"version": 1, "version": 1'),
            valid.replace(b'"min": 16', b'"min": 16, "m\\u0069n": 16'),
            valid.replace(b'"on":', b'"on": "channel 1 61", "on":'),
        ):
            self.reject(raw)

    def test_invalid_signals_roles_and_bounds(self):
        doc = {**self.document(), "devices": {}}
        for key in (
            "level 1 14",
            "channel 0 1",
            "light 1 1",
            "level 01 2",
            "LEVEL 1 2",
        ):
            self.reject({**doc, "points": {key: {"name": "A", "type": "value"}}})
        for item in (
            {"type": "button"},
            {"type": "number"},
            {"type": "value", "min": 1},
            {"type": "value", "proposal": {"type": "temp"}},
            {"type": "temp", "proposal": {"type": "dimmer"}},
            {"type": "dimmer", "proposal": {"type": "dimmer"}},
            {"type": "value", "proposal": {"type": "dimmer", "hidden": 1}},
            {"type": "value", "room": "A" * 51},
            {"type": "value", "name": ""},
            {"type": "value", "name": "A" * 76},
            {"type": "value", "name": "A\nB"},
            {"type": "value", "name": "Password"},
            {"type": "value", "name": "192.0.2.1"},
        ):
            self.reject({**doc, "points": {"level 1 2": {"name": "A", **item}}})
        for low, high in ((-1, 10), (10, 256), (10, 10), (True, 5), (1, 4.0), ("1", 4)):
            role = {"type": "number", "min": low, "max": high}
            for item in (role, {"type": "value", "proposal": role}):
                self.reject({**doc, "points": {"level 1 2": {"name": "A", **item}}})

    def test_devices_must_be_complete_linked_and_disabled(self):
        doc = self.document()
        device = doc["devices"][UID]
        links = device["links"]
        for uid in ("012345ABCDEF", "123", "123456789abc0", "abcdefgh1234"):
            self.reject({**doc, "devices": {uid: device}})
        for change in (
            {"enabled": True},
            {"enabled": False},
            {"kind": "unknown"},
            {"room": "A" * 51},
            {"links": {**links, "off": links["on"]}},
            {"links": {**links, "on": "channel 1 99"}},
            {"links": {**links, "on": "level 1 2"}},
            {"links": {**links, "extra": links["on"]}},
            {"links": {}},
        ):
            self.reject({**doc, "devices": {UID: {**device, **change}}})

    def test_limits(self):
        points = {
            f"channel 1 {i}": {"type": "indicator", "name": "A"} for i in range(1, 513)
        }
        points.update({k: v for k, v in self.points.items() if k.startswith("channel")})
        devices = {f"{n:012x}": self.device for n in range(128)}
        raw = dump_backup("amx", points, devices)
        self.assertEqual(tuple(map(len, parse_backup(raw, "amx"))), (512, 128))
        doc = json.loads(raw)
        self.reject(
            {**doc, "points": {**doc["points"], "channel 1 513": points["channel 1 1"]}}
        )
        self.reject(
            {**doc, "devices": {**doc["devices"], UID: doc["devices"]["000000000000"]}}
        )
