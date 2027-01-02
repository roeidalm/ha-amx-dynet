"""Timed automatic naming uses server time and never advances on a packet."""

import importlib
import json
from pathlib import Path
import sys
from types import ModuleType
import unittest
from unittest.mock import patch

pkg = ModuleType("_amx_guided")
pkg.__path__ = [
    str(Path(__file__).resolve().parents[1] / "custom_components/amx_dynet")
]
sys.modules[pkg.__name__] = pkg
learning = importlib.import_module(f"{pkg.__name__}.learning")

A = "channel 1 61"
B = "level 1 2"
C = "channel 1 62"


class GuidedTests(unittest.TestCase):
    def setUp(self):
        self.clock = self.enterContext(patch.object(learning, "monotonic"))
        self.at(0)
        self.walk = learning.Walk()

    def at(self, seconds):
        self.clock.return_value = 12500.125 + seconds

    def event(self, seconds, key, changed=True):
        self.at(seconds)
        self.walk.record(key, changed)

    def check_slots(self, *expected):
        slots = self.walk.guide()["slots"]
        self.assertEqual([(row["status"], row["key"]) for row in slots], list(expected))

    def test_exact_phases_and_quiet_completion(self):
        self.assertIsNone(self.walk.guide())
        self.assertTrue(self.walk.start(["one", "two"]))
        self.assertEqual(self.walk.snapshot()["remaining"], 15)
        for t, index, phase, remaining in [
            (0, 0, "intro", 3000),
            (2.5, 0, "intro", 500),
            (3, 0, "press", 4000),
            (6.75, 0, "press", 250),
            (7, 0, "rest", 2000),
            (9, 1, "press", 4000),
            (13, 1, "rest", 2000),
            (15, 1, "done", 0),
            (1200, 1, "done", 0),
        ]:
            with self.subTest(time=t):
                self.at(t)
                snapshot = self.walk.guide()
                self.assertEqual(snapshot["index"], index)
                self.assertEqual(snapshot["phase"], phase)
                self.assertEqual(snapshot["remaining_ms"], remaining)
        self.check_slots(("missing", ""), ("missing", ""))
        self.assertEqual(self.walk.snapshot()["reason"], "completed")
        self.walk.stop("disconnected")
        self.assertEqual(self.walk.snapshot()["reason"], "completed")

    def test_missed_and_multiple_responses_do_not_shift_following_labels(self):
        self.walk.start(["No reply", "Two replies", "One reply"])
        self.event(9, B)
        self.event(11, A)
        self.event(11.5, B)
        self.event(15, C)
        self.event(18.75, C, False)
        self.event(21, B)  # At the deadline, outside the walk.
        self.check_slots(("missing", ""), ("multiple", ""), ("unique", C))
        rows = self.walk.guide()["slots"]
        self.assertEqual(rows[1]["keys"], [B, A])
        self.assertEqual(rows[2]["keys"], [C])
        self.assertEqual(self.walk.snapshot()["events"], 5)

    def test_repeated_key_any_change_and_unchanged_only(self):
        self.walk.start(["lamp", "thermostat"])
        self.check_slots(("waiting", ""), ("waiting", ""))
        self.event(3, A, False)
        self.event(3.75, A)
        self.event(4.5, A, False)
        self.check_slots(("pending", ""), ("waiting", ""))
        self.at(7.25)
        self.check_slots(("pending", ""), ("waiting", ""))
        self.event(9, B, False)
        self.event(10, B, False)
        self.at(15)
        self.check_slots(("unique", A), ("uncertain", ""))

    def test_shared_keys_and_background_invalidate_suggestions(self):
        self.walk.start(["lamp", "shade", "temperature", "scene"])
        self.event(1.5, B)
        self.event(3, A)
        self.event(9, B)
        self.check_slots(
            ("unique", A), ("pending", ""), ("waiting", ""), ("waiting", "")
        )
        self.event(15, C)
        self.event(19, C, False)  # Beginning of rest.
        self.event(19.5, C)
        self.event(21, A)
        self.at(27)
        self.check_slots(*[("shared", "")] * 4)
        self.assertEqual(self.walk.guide()["ignored"], 3)
        self.assertEqual(self.walk.snapshot()["events"], 7)

    def test_interruption_in_rest_never_completes_partial_slot(self):
        for reason in ["disconnected", "changed", "stopped"]:
            with self.subTest(reason=reason):
                self.at(0)
                self.walk.start(["light", "temperature", "third"])
                self.event(3, A)
                self.event(9, B)
                self.at(13.125)
                self.walk.stop(reason)
                frozen = self.walk.guide()
                self.event(21, C)
                self.at(2000)
                self.assertEqual(self.walk.guide(), frozen)
                self.assertEqual(frozen["phase"], "done")
                self.assertEqual(frozen["remaining_ms"], 0)
                self.assertEqual(self.walk.snapshot()["reason"], reason)
                self.check_slots(("unique", A), ("incomplete", ""), ("incomplete", ""))

    def test_limits_and_reset(self):
        self.walk.start([f"slot {i}" for i in range(120)])
        self.assertEqual(self.walk.snapshot()["remaining"], 723)
        self.walk.MAX_EVENTS = 2
        self.event(3, A)
        self.event(9, B)
        self.at(999)
        self.assertEqual(self.walk.snapshot()["reason"], "full")
        self.check_slots(("unique", A), *[("incomplete", "")] * 119)
        self.assertTrue(self.walk.start())
        self.assertIsNone(self.walk.guide())
        self.assertEqual(self.walk.snapshot()["remaining"], 1200)
        self.walk.stop()
        self.walk.start(["next"])
        self.walk.clear()
        self.assertIsNone(self.walk.guide())

    def test_invalid_labels_preserve_previous_result(self):
        self.walk.start(["one"])
        self.event(3, A)
        self.at(9)
        before = self.walk.guide()
        for bad in (
            [],
            "Lamp",
            {"name": "Lamp"},
            [None],
            ["  "],
            ["A" * 76],
            ["Kitchen Light", "  kitchen    light  "],
            ["token"],
            ["סיסמה"],
            ["two\nlines"],
            [str(i) for i in range(121)],
        ):
            with self.assertRaises(ValueError):
                self.walk.start(bad)
            self.assertEqual(self.walk.guide(), before)

    def test_snapshot_isolated_and_serializable(self):
        labels = ["  תאורת סלון  ", "מזגן"]
        self.walk.start(labels)
        labels[0] = "mutated input"
        self.event(3, A)
        self.assertFalse(self.walk.start(["different"]))
        guide = self.walk.guide()
        self.assertEqual(json.loads(json.dumps(guide)), guide)
        guide["labels"].clear()
        guide["slots"][0]["keys"].clear()
        guide["slots"][0]["name"] = "mutated"
        fresh = self.walk.guide()
        self.assertEqual(fresh["labels"], ["תאורת סלון", "מזגן"])
        self.assertEqual(fresh["slots"][0]["name"], "תאורת סלון")
        self.assertEqual(fresh["slots"][0]["keys"], [A])
        self.assertEqual(
            set(self.walk.snapshot()),
            {"active", "reason", "remaining", "groups", "events"},
        )
