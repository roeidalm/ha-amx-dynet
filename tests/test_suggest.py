"""Offline tests for profile suggestions from explicit AMX mapping names."""

from copy import deepcopy
import importlib
from pathlib import Path
import sys
from types import ModuleType
import unittest

ROOT = Path(__file__).resolve().parents[1]
package = ModuleType("_amx_suggest_tests")
package.__path__ = [str(ROOT / "custom_components" / "amx_dynet")]
sys.modules[package.__name__] = package
suggest_devices = importlib.import_module(f"{package.__name__}.suggest").suggest_devices
parse_csv = importlib.import_module(f"{package.__name__}.profile").parse_csv
readonly = importlib.import_module(f"{package.__name__}.const").readonly


def buttons(*names):
    return {
        f"channel 1 {n}": {"name": name, "type": "button"}
        for n, name in enumerate(names, 1)
    }


class SuggestTests(unittest.TestCase):
    def test_hebrew_import_five_disabled_devices(self):
        raw = (ROOT / "examples/rooms.csv").read_bytes()
        data, skipped = parse_csv(raw, "amx")
        self.assertEqual((len(data), skipped), (20, 0))
        points = {key: readonly(key, item) for key, item in data.items()}
        original = deepcopy(points)
        candidates = suggest_devices(points, {})
        self.assertEqual(points, original)
        self.assertEqual(len(candidates), 5)
        self.assertTrue(
            all(not d["enabled"] and d["room"] == "סלון" for d in candidates)
        )
        by_kind = {d["kind"]: d for d in candidates}
        self.assertEqual(
            set(by_kind), {"fan", "light", "cover", "media_player", "climate"}
        )
        self.assertEqual(
            by_kind["light"]["links"],
            {"on": "channel 1 1", "off": "channel 1 2", "state": "channel 1 3"},
        )
        self.assertEqual(by_kind["climate"]["links"]["target"], "level 1 2")
        self.assertEqual(by_kind["media_player"]["links"]["pause"], "channel 1 18")
        self.assertEqual(by_kind["fan"]["links"]["state"], "channel 1 6")
        self.assertEqual(suggest_devices(points, by_kind), [])

    def test_room_prefix_and_optional_state(self):
        points = buttons(
            "Living · Lamp On",
            "Living · Lamp OFF",
            "Kitchen · Lamp On",
            "Kitchen · Lamp Off",
            "Blind Open",
            "Blind Close",
            "Blind Stop",
        )
        for i in (3, 4):
            points[f"channel 1 {i}"]["room"] = "Bedroom"
        items = suggest_devices(points, {})
        self.assertEqual(
            [(i["kind"], i["room"]) for i in items],
            [("cover", ""), ("light", "Bedroom"), ("light", "Living")],
        )
        self.assertEqual(
            items[-1]["links"], {"on": "channel 1 1", "off": "channel 1 2"}
        )

    def test_reject_ambiguous_incomplete_and_used_groups(self):
        for names in (
            ("Fan On", "Fan off", "Fan power on"),
            ("Room · Lamp On", "Other · Lamp Off"),
            ("Fan TV On", "Fan TV Off"),
            ("AC On", "AC Off", "AC Cool"),
            ("AC On", "AC Off", "AC Heat"),
            ("Fan Light On", "Fan Light Off"),
            ("Shutter Open", "Shutter Close"),
            ("TV On", "TV Off", "TV Play"),
            ("Lamp On", "Lamp Off", "Lamp Cool"),
            ("AC Light On", "AC Light Off"),
        ):
            self.assertEqual(suggest_devices(buttons(*names), {}), [])
        points = buttons("Fan On", "Fan Off")
        existing = suggest_devices(points, {})[0]
        self.assertEqual(
            suggest_devices(points, {"a": {**existing, "name": "Other"}}), []
        )
        points["channel 1 1"]["type"] = "indicator"
        self.assertEqual(suggest_devices(points, {}), [])
        self.assertEqual(
            suggest_devices(
                {
                    "preset 1 1": {"type": "button", "name": "Fan On"},
                    "preset 1 2": points["channel 1 2"],
                },
                {},
            ),
            [],
        )

    def test_lights_and_existing_switches(self):
        for name in ("אור סלון", "תאורת חצר", "מנורה", "Lamp", "Hall Light"):
            with self.subTest(name=name):
                points = buttons(f"{name} הדלקה", f"{name} כיבוי")
                (item,) = suggest_devices(points, {})
                self.assertEqual(item["kind"], "light")
                self.assertFalse(item["enabled"])
                old = {**item, "kind": "switch", "enabled": True}
                self.assertEqual(suggest_devices(points, {"uid": old}), [])
                self.assertEqual(old["kind"], "switch")
        (plain,) = suggest_devices(buttons("Lightbox On", "Lightbox Off"), {})
        self.assertEqual(plain["kind"], "switch")

    def test_power_only_air_conditioner_is_a_switch(self):
        for name in ("AC", "Bedroom HVAC", "מזגן", "מיזוג סלון"):
            with self.subTest(name=name):
                points = buttons(f"{name} On", f"{name} Off", f"{name} State")
                (item,) = suggest_devices(points, {})
                self.assertEqual(item["kind"], "switch")
                self.assertEqual(set(item["links"]), {"on", "off", "state"})
                self.assertFalse(item["enabled"])

    def test_air_conditioner_needs_only_explicit_cooling_and_off(self):
        for names in (("AC Cool", "AC Off"), ("מזגן קירור", "מזגן כיבוי")):
            with self.subTest(names=names):
                (item,) = suggest_devices(buttons(*names), {})
                self.assertEqual(item["kind"], "climate")
                self.assertFalse(item["enabled"])
                self.assertEqual(
                    item["links"], {"cool": "channel 1 1", "off": "channel 1 2"}
                )
        (item,) = suggest_devices(buttons("AC Heat", "AC Cool", "AC Off"), {})
        self.assertEqual(set(item["links"]), {"cool", "heat", "off"})
        self.assertEqual(suggest_devices(buttons("AC Heat", "AC Off"), {}), [])

    def test_climate_requires_explicit_compatible_roles(self):
        points = buttons(
            "AC Cool", "AC Off", "AC Heat", "AC Heating Feedback", "AC State"
        )
        points["level 1 1"] = {"type": "temp", "name": "AC Current Temperature"}
        points["level 1 2"] = {
            "type": "number",
            "min": 15,
            "max": 30,
            "name": "AC Target Temperature",
        }
        (profile,) = suggest_devices(points, {})
        self.assertEqual(profile["kind"], "climate")
        self.assertEqual(profile["links"]["heating"], "channel 1 4")
        points["level 1 2"]["type"] = "value"
        self.assertEqual(suggest_devices(points, {}), [])
