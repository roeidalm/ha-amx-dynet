"""Offline tests for learning-session grouping and read-only mapping proposals."""

from copy import deepcopy
import importlib
from pathlib import Path
import sys
from types import ModuleType
import unittest

pkg = ModuleType("_amx_inventory")
pkg.__path__ = [
    str(Path(__file__).resolve().parents[1] / "custom_components" / "amx_dynet")
]
sys.modules[pkg.__name__] = pkg
inventory = importlib.import_module(f"{pkg.__name__}.inventory")

CHANNEL = "channel 1 61"
LEVEL = "level 1 2"
OTHER = "channel 2 1"


class InventoryTests(unittest.TestCase):
    def test_live_first_seen_order_hits_and_ambiguity(self):
        groups = [[LEVEL], [CHANNEL, LEVEL], [CHANNEL], [OTHER], [LEVEL]]
        result = inventory.from_feedback(groups)
        self.assertEqual(list(result), ["live"])
        live = result["live"]
        self.assertEqual(live.count, 5)
        self.assertEqual(list(live.rows), [LEVEL, CHANNEL, OTHER])
        self.assertEqual(
            list(live.rows.values()),
            [
                {"key": LEVEL, "first": 1, "hits": 3, "mixed": True},
                {"key": CHANNEL, "first": 2, "hits": 2, "mixed": True},
                {"key": OTHER, "first": 4, "hits": 1, "mixed": False},
            ],
        )

    def test_empty_live_sessions_do_not_share_data(self):
        first = inventory.from_feedback([])["live"]
        second = inventory.from_feedback([])["live"]
        first.add([CHANNEL])
        self.assertEqual(second.rows, {})
        self.assertEqual(second.count, 0)
        with self.assertRaises(ValueError):
            inventory.mappings(second, {CHANNEL: "Lamp"}, "live", "amx", {})

    def test_studio_counts_and_sources_are_independent(self):
        events = [
            (11001, 7, CHANNEL),
            (11001, 8, LEVEL),
            (11002, 7, CHANNEL),
            (11001, 7, LEVEL),
            (11001, 7, CHANNEL),
        ]
        sources = inventory.from_studio(events)
        self.assertEqual(list(sources), ["11001:7", "11001:8", "11002:7"])
        self.assertEqual([s.count for s in sources.values()], [3, 1, 1])
        rows = sources["11001:7"].rows
        self.assertEqual(
            rows[CHANNEL], {"key": CHANNEL, "first": 1, "hits": 2, "mixed": False}
        )
        self.assertEqual(rows[LEVEL]["first"], 2)
        self.assertEqual(sources["11001:8"].rows[LEVEL]["first"], 1)
        self.assertEqual(sources["11002:7"].rows[CHANNEL]["hits"], 1)
        with self.assertRaises(ValueError):
            inventory.mappings(
                sources["11001:8"], {CHANNEL: "Lamp"}, "studio", "amx", {}
            )

    def test_studio_requires_one_to_128_distinct_origins(self):
        with self.assertRaises(ValueError):
            inventory.from_studio([])
        events = [(11001, system, CHANNEL) for system in range(1, 129)]
        self.assertEqual(len(inventory.from_studio(events + events)), 128)
        with self.assertRaises(ValueError):
            inventory.from_studio([*events, (11002, 1, LEVEL)])

    def test_live_amx_records_feedback_only_for_selected_rows(self):
        live = inventory.from_feedback([[CHANNEL, LEVEL], [OTHER]])["live"]
        names = {CHANNEL: "  תאורה  ", LEVEL: "Temperature"}
        self.assertEqual(
            inventory.mappings(live, names, "live", "amx", {}),
            {
                CHANNEL: {"type": "indicator", "name": "תאורה"},
                LEVEL: {"type": "value", "name": "Temperature"},
            },
        )
        self.assertEqual(names[CHANNEL], "  תאורה  ")
        self.assertNotIn("name", live.rows[CHANNEL])

    def test_live_dynet_never_creates_dimmers_or_scene_buttons(self):
        names = {"light 3 4": "Lamp", "preset 3 5": "Evening"}
        live = inventory.from_feedback([list(names)])["live"]
        self.assertEqual(
            inventory.mappings(live, names, "live", "dynet", {}),
            {
                "light 3 4": {"type": "value", "name": "Lamp"},
                "preset 3 5": {"type": "counter", "name": "Evening"},
            },
        )
        with self.assertRaises(ValueError):
            inventory.mappings(live, names, "studio", "dynet", {})

    def test_studio_push_only_proposes_control_and_keeps_existing_points(self):
        inv = inventory.from_studio([(11001, 7, CHANNEL), (11001, 7, LEVEL)])["11001:7"]
        existing = {OTHER: {"name": "Known", "type": "button", "room": "Office"}}
        before = deepcopy(existing)
        result = inventory.mappings(
            inv, {CHANNEL: "Press", LEVEL: "Slider"}, "studio", "amx", existing
        )
        self.assertEqual(existing, before)
        self.assertEqual(
            result,
            {
                **before,
                CHANNEL: {
                    "type": "indicator",
                    "name": "Press",
                    "proposal": {"type": "button"},
                },
                LEVEL: {"type": "value", "name": "Slider"},
            },
        )

    def test_offer_requires_studio_channel_and_plain_indicator(self):
        indicator = {"type": "indicator", "name": "Light"}
        self.assertTrue(inventory.offer_button("studio", CHANNEL, indicator))
        for source, key, item in (
            ("live", CHANNEL, indicator),
            ("studio", LEVEL, indicator),
            ("studio", "channel 1 0", indicator),
            ("studio", "channel 01 1", indicator),
            ("studio", None, indicator),
            ("studio", CHANNEL, None),
            ("studio", CHANNEL, {"type": "button"}),
            ("studio", CHANNEL, {**indicator, "proposal": {"type": "button"}}),
        ):
            with self.subTest(source=source, key=key, item=item):
                self.assertFalse(inventory.offer_button(source, key, item))

    def test_studio_explicit_offer_preserves_existing_indicator_metadata(self):
        inv = inventory.from_studio([(11001, 7, CHANNEL), (11001, 7, OTHER)])["11001:7"]
        points = {CHANNEL: {"name": "תאורה", "room": "סלון", "type": "indicator"}}
        before = deepcopy(points)
        names = {OTHER: "Other"}
        plain = inventory.mappings(inv, names, "studio", "amx", points)
        self.assertEqual(plain[CHANNEL], before[CHANNEL])
        offered = inventory.mappings(
            inv, names, "studio", "amx", points, offers=[CHANNEL]
        )
        self.assertEqual(points, before)
        self.assertEqual(offered[OTHER], plain[OTHER])
        self.assertEqual(
            offered[CHANNEL], {**before[CHANNEL], "proposal": {"type": "button"}}
        )
        with self.assertRaises(ValueError):
            inventory.mappings(inv, {}, "studio", "amx", offered, offers=[CHANNEL])

    def test_invalid_offers_reject_entire_selection(self):
        inv = inventory.from_studio([(11001, 7, CHANNEL), (11001, 7, LEVEL)])["11001:7"]
        points = {
            CHANNEL: {"type": "indicator", "name": "Lamp"},
            OTHER: {"type": "indicator", "name": "Not in this source"},
        }
        before = deepcopy(points)
        for offers in (
            None,
            CHANNEL,
            {CHANNEL: True},
            [[]],
            [LEVEL],
            [OTHER],
            [CHANNEL, OTHER],
            [CHANNEL, CHANNEL],
        ):
            with self.subTest(offers=offers), self.assertRaises(ValueError):
                inventory.mappings(
                    inv, {LEVEL: "Value"}, "studio", "amx", points, offers=offers
                )
        for source, mode in (("live", "amx"), ("studio", "dynet"), ("live", "dynet")):
            with self.subTest(source=source, mode=mode), self.assertRaises(ValueError):
                inventory.mappings(inv, {}, source, mode, points, offers=[CHANNEL])
        with self.assertRaises(ValueError):
            inventory.mappings(
                inv, {CHANNEL: "Rename"}, "studio", "amx", points, offers=[CHANNEL]
            )
        self.assertEqual(points, before)

    def test_offer_only_at_full_capacity(self):
        inv = inventory.from_studio([(11001, 7, CHANNEL), (11001, 7, LEVEL)])["11001:7"]
        points = {
            f"channel 1 {n}": {"name": f"Point {n}", "type": "indicator"}
            for n in range(1, 513)
        }
        result = inventory.mappings(inv, {}, "studio", "amx", points, offers=[CHANNEL])
        self.assertEqual(len(result), 512)
        self.assertEqual(result[CHANNEL]["proposal"], {"type": "button"})
        with self.assertRaises(ValueError):
            inventory.mappings(
                inv, {LEVEL: "New"}, "studio", "amx", points, offers=[CHANNEL]
            )
        self.assertNotIn("proposal", points[CHANNEL])

    def test_invalid_selection_never_partially_writes(self):
        live = inventory.from_feedback([[CHANNEL], [LEVEL], [OTHER]])["live"]
        points = {OTHER: {"type": "button", "name": "Protected existing control"}}
        original = deepcopy((points, live))
        for names in (
            None,
            [],
            {},
            {CHANNEL: "Valid", OTHER: "Attempted overwrite"},
            {CHANNEL: "Valid", "channel 2 2": "Not observed"},
            {CHANNEL: "Valid", LEVEL: {"name": "Lamp", "type": "dimmer"}},
        ):
            with self.subTest(names=names), self.assertRaises(ValueError):
                inventory.mappings(live, names, "live", "amx", points)
        self.assertEqual((points, live), original)

    def test_reject_foreign_noncanonical_and_out_of_range_addresses(self):
        for key in (
            "level 1 14",
            "channel 1 0",
            "channel 22 1",
            "channel 01 61",
            "CHANNEL 1 61",
            "channel  1 61",
            "light 1 1",
            "preset 1 2",
        ):
            live = inventory.from_feedback([[key]])["live"]
            with self.subTest(key=key), self.assertRaises(ValueError):
                inventory.mappings(live, {key: "Name"}, "live", "amx", {})
        live = inventory.from_feedback([[CHANNEL]])["live"]
        for source, mode in (
            ("live", "dynet"),
            ("live", "demo"),
            ("live", "listen"),
            ("other", "amx"),
            ("studio", "unknown"),
        ):
            with self.subTest(source=source, mode=mode), self.assertRaises(ValueError):
                inventory.mappings(live, {CHANNEL: "Name"}, source, mode, {})

    def test_label_safeguards(self):
        live = inventory.from_feedback([[CHANNEL]])["live"]
        name = "א" * 75
        self.assertEqual(
            inventory.mappings(live, {CHANNEL: name}, "live", "amx", {})[CHANNEL][
                "name"
            ],
            name,
        )
        for invalid in (
            "",
            "  ",
            "A\rB",
            "A\nB",
            "A\x00",
            "סיסמה",
            "PIN",
            "A" * 76,
            None,
            1,
        ):
            with self.subTest(label=invalid), self.assertRaises(ValueError):
                inventory.mappings(live, {CHANNEL: invalid}, "live", "amx", {})

    def test_capacity_counts_existing_points_plus_selected_only(self):
        points = {
            f"channel 3 {n}": {"name": f"Point {n}", "type": "indicator"}
            for n in range(1, 512)
        }
        live = inventory.from_feedback([[CHANNEL], [LEVEL]])["live"]
        result = inventory.mappings(live, {CHANNEL: "Lamp"}, "live", "amx", points)
        self.assertEqual(len(result), 512)
        with self.assertRaises(ValueError):
            inventory.mappings(
                live, {CHANNEL: "Lamp", LEVEL: "Sensor"}, "live", "amx", points
            )
        self.assertEqual(len(points), 511)
