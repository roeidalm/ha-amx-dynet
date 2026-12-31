"""Offline checks of review suggestions, edits and stale-result invalidation."""

from copy import deepcopy
import importlib
from pathlib import Path
import sys
from types import ModuleType
import unittest

pkg = ModuleType("_amx_review")
pkg.__path__ = [
    str(Path(__file__).resolve().parents[1] / "custom_components" / "amx_dynet")
]
sys.modules[pkg.__name__] = pkg
review = importlib.import_module(f"{pkg.__name__}.review")

ON = "channel 1 1"
OFF = "channel 1 2"
OTHER = "channel 2 1"
UID = "012345abcdef"
DEVICE = "@" + UID


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.points = {
            ON: {"type": "button", "name": "Lamp On", "room": "Living"},
            OFF: {"type": "button", "name": "Lamp Off", "room": "Living"},
            OTHER: {"type": "indicator", "name": "Lamp On", "room": "Kitchen"},
        }
        self.devices = {
            UID: {
                "kind": "switch",
                "name": "תאורה",
                "room": "סלון",
                "links": {"on": ON, "off": OFF},
                "enabled": False,
            }
        }
        self.items = review.targets(self.points, self.devices)
        self.notes = {
            "labels": ["Lamp On", "תאורה", "Lamp Off"],
            "links": {"Lamp On": ON, "תאורה": DEVICE, "Lamp Off": ""},
            "marks": {ON: "ok", DEVICE: "issue", OTHER: "ok"},
        }
        self.previous = {
            "points": self.points,
            "devices": self.devices,
            "review": self.notes,
        }

    def edit(self, action, *, notes=None, verifiable=(), **values):
        return review.changed(
            self.notes if notes is None else notes,
            {"action": action, **values},
            self.items,
            verifiable,
        )

    def test_targets_and_modes(self):
        self.assertEqual(set(self.items), {ON, OFF, OTHER, DEVICE})
        self.assertEqual(review.mode_for(self.items[OTHER]), "feedback")
        self.assertEqual(review.mode_for(self.items[DEVICE]), "planned")
        self.assertEqual(
            review.mode_for({**self.items[DEVICE], "enabled": True}), "control"
        )
        plan = {**self.items[OTHER], "proposal": {"type": "button"}}
        self.assertEqual(review.mode_for(plan), "planned")
        for role in ("button", "number", "dimmer"):
            self.assertEqual(review.mode_for({"type": role}), "control")

    def test_suggest_only_unique_names_or_signals(self):
        labels = ["Lamp On", " LIVING  ·  lamp on ", "סלון · תאורה", OFF, "missing"]
        matches = review.matching(labels, self.items, {})
        self.assertEqual([m["name"] for m in matches], labels)
        self.assertEqual([m["key"] for m in matches], ["", ON, DEVICE, OFF, ""])
        self.assertEqual(
            [m["suggested"] for m in matches], [False, True, True, True, False]
        )

    def test_explicit_link_unlink_or_stale_link_override_matching(self):
        linked = self.edit("link", name="Lamp On", key=OTHER)
        matches = review.matching(linked["labels"], self.items, linked["links"])
        self.assertEqual([m["key"] for m in matches], [OTHER, DEVICE, ""])
        self.assertFalse(any(m["suggested"] for m in matches))
        for key in ("", "channel 9 9"):
            result = review.matching(["Lamp Off"], self.items, {"Lamp Off": key})
            self.assertEqual(
                result, [{"key": "", "name": "Lamp Off", "suggested": False}]
            )
        unlinked = self.edit("link", name="תאורה", key="")
        self.assertEqual(unlinked["links"]["תאורה"], "")

    def test_label_edits_deduplicate_and_do_not_delete_mapping_results(self):
        original = deepcopy(self.previous)
        added = self.edit("add", labels=[" lamp  ON ", " תאורה ", "New", "new"])
        self.assertEqual(added["labels"], self.notes["labels"] + ["New"])
        removed = self.edit("remove", name="תאורה")
        self.assertNotIn("תאורה", removed["labels"])
        self.assertNotIn("תאורה", removed["links"])
        self.assertEqual(removed["marks"], self.notes["marks"])
        self.assertEqual(self.previous, original)

    def test_only_verified_keys_can_be_marked_ok(self):
        with self.assertRaises(ValueError):
            self.edit("mark", key=OFF, mark="ok", verifiable={ON})
        issue = self.edit("mark", key=OFF, mark="issue")
        self.assertEqual(issue["marks"][OFF], "issue")
        passed = self.edit("mark", key=OFF, mark="ok", notes=issue, verifiable={OFF})
        self.assertEqual(passed["marks"][OFF], "ok")
        pending = self.edit("mark", key=OFF, mark="pending", notes=passed)
        self.assertEqual(pending, self.notes)

    def test_invalid_edits_are_atomic(self):
        original = deepcopy(self.notes)
        for change in (
            {"action": "enable", "key": DEVICE},
            {"action": "mark", "key": "missing", "mark": "issue"},
            {"action": "mark", "key": ON, "mark": "enabled"},
            {"action": "link", "name": "missing", "key": ON},
            {"action": "link", "name": "Lamp On", "key": "unknown"},
            {"action": "remove", "name": "missing"},
            {"action": "add", "labels": []},
            {"action": "add", "labels": "single string"},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.edit(**change)
        for label in ("", " ", "A\nB", "א" * 121, "Password", "סיסמה", None, 1):
            with self.subTest(label=label), self.assertRaises(ValueError):
                self.edit("add", labels=["Valid", label])
        self.assertEqual(self.notes, original)

    def test_count_and_length_limits(self):
        labels = ["א" * 120] + [f"Point {i}" for i in range(511)]
        full = self.edit("add", labels=labels, notes={})
        self.assertEqual(full["labels"], labels)
        self.assertEqual(self.edit("add", labels=["point 0"], notes=full), full)
        with self.assertRaises(ValueError):
            self.edit("add", labels=["extra"], notes=full)
        with self.assertRaises(ValueError):
            self.edit("add", labels=["repeated"] * 513, notes={})

    def test_changes_to_linked_points_invalidate_device_as_well(self):
        self.assertEqual(
            review.revised(self.previous, self.points, self.devices), self.notes
        )
        for updated in (
            {**self.points, ON: {**self.points[ON], "name": "Changed"}},
            {k: v for k, v in self.points.items() if k != ON},
        ):
            notes = review.revised(self.previous, updated, self.devices)
            self.assertEqual(notes["labels"], self.notes["labels"])
            self.assertEqual(notes["marks"], {OTHER: "ok"})
            self.assertEqual(notes["links"], {"Lamp Off": ""})

    def test_device_changes_do_not_invalidate_unchanged_points(self):
        updated = {UID: {**self.devices[UID], "enabled": True}}
        notes = review.revised(self.previous, self.points, updated)
        self.assertEqual(notes["marks"], {ON: "ok", OTHER: "ok"})
        self.assertEqual(notes["links"], {"Lamp On": ON, "Lamp Off": ""})

    def test_reset_keeps_expectations_but_not_previous_successes(self):
        notes = review.revised(self.previous, self.points, self.devices, reset=True)
        self.assertEqual(
            notes,
            {"labels": self.notes["labels"], "marks": {}, "links": {"Lamp Off": ""}},
        )

    def test_confirm_visible_suggestions_only(self):
        notes = {
            "labels": ["Lamp On", "Lamp Off", "תאורה", ON, OTHER],
            "links": {ON: ""},
        }
        linked = self.edit("match", notes=notes, labels=["Lamp Off", "תאורה"])
        self.assertEqual(linked["links"], {ON: "", "Lamp Off": OFF, "תאורה": DEVICE})
        self.assertEqual(linked["marks"], {})
        for bad in (
            ["Lamp On"],
            ["Lamp Off"],
            [ON],
            ["else"],
            [],
            [{}],
            ["else", OTHER],
        ):
            with self.assertRaises(ValueError):
                self.edit("match", notes=linked, labels=bad)
        self.assertNotIn(OTHER, linked["links"])
