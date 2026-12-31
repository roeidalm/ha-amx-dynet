"""Bounded, read-only recording of supported signal IDs without HA or hardware."""

import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

FILE = Path(__file__).resolve().parents[1] / "custom_components/amx_dynet/learning.py"
spec = importlib.util.spec_from_file_location("_amx_walk", FILE)
learning = importlib.util.module_from_spec(spec)
spec.loader.exec_module(learning)


class WalkTests(unittest.TestCase):
    def setUp(self):
        self.clock = self.enterContext(
            patch.object(learning, "monotonic", return_value=100.0)
        )
        self.walk = learning.Walk()

    def test_idle_start_stop_restart_clear(self):
        idle = {
            "active": False,
            "reason": "idle",
            "remaining": 0,
            "groups": [],
            "events": 0,
        }
        self.walk.record("channel 1 1", True)
        self.walk.stop()
        self.assertEqual(self.walk.snapshot(), idle)
        self.assertTrue(self.walk.start())
        self.walk.record("channel 1 2", False)
        self.clock.return_value += 15
        self.assertFalse(self.walk.start())
        self.assertEqual(self.walk.snapshot()["remaining"], 1185)
        self.walk.stop()
        self.walk.record("channel 1 3", True)
        self.assertEqual(
            self.walk.snapshot(),
            {
                "active": False,
                "reason": "stopped",
                "remaining": 0,
                "groups": [["channel 1 2"]],
                "events": 1,
            },
        )
        self.assertTrue(self.walk.start())
        self.assertEqual(self.walk.snapshot()["events"], 0)
        self.assertEqual(self.walk.snapshot()["groups"], [])
        self.walk.record("level 2 2", True)
        self.walk.clear()
        self.assertEqual(self.walk.snapshot(), idle)

    def test_bursts_preserve_first_seen_order_and_repeated_groups(self):
        self.walk.start()
        for _ in range(2):
            self.walk.record("light 1 8", False)
            self.clock.return_value += 1.29
            self.walk.record("preset 1 3", True)
            self.clock.return_value += 1.29
            self.walk.record("light 1 8", True)
            self.clock.return_value += 1.3
        self.walk.record("light 1 8", False)
        snapshot = self.walk.snapshot()
        self.assertEqual(snapshot["events"], 7)
        self.assertEqual(
            snapshot["groups"],
            [["light 1 8", "preset 1 3"], ["light 1 8", "preset 1 3"], ["light 1 8"]],
        )
        self.assertEqual(json.loads(json.dumps(snapshot)), snapshot)
        snapshot["groups"][0].clear()
        self.assertEqual(self.walk.snapshot()["groups"][0], ["light 1 8", "preset 1 3"])

    def test_expiry_without_traffic_and_at_deadline(self):
        self.walk.start()
        self.clock.return_value += 1199.75
        self.assertEqual(self.walk.snapshot()["remaining"], 1)
        self.clock.return_value += 0.25
        self.assertEqual(self.walk.snapshot()["reason"], "timeout")
        self.assertTrue(self.walk.start())
        self.walk.record("level 1 3", True)
        self.clock.return_value += 1200
        self.walk.record("level 1 4", True)
        self.walk.stop("disconnected")
        result = self.walk.snapshot()
        self.assertEqual(result["reason"], "timeout")
        self.assertEqual(result["remaining"], 0)
        self.assertEqual(result["groups"], [["level 1 3"]])
        self.assertFalse(result["active"])

    def test_interruption_keeps_results_without_resuming(self):
        for reason in ("disconnected", "changed"):
            with self.subTest(reason=reason):
                self.walk.start()
                self.walk.record("channel 1 3", False)
                self.walk.stop(reason)
                self.walk.stop()
                self.walk.record("channel 1 4", True)
                result = self.walk.snapshot()
                self.assertEqual(result["reason"], reason)
                self.assertEqual(result["groups"], [["channel 1 3"]])
                self.assertFalse(result["active"])

    def test_event_limit_counts_identical_feedback(self):
        self.walk.start()
        for _ in range(4096):
            self.walk.record("channel 1 1", False)
        self.walk.record("level 1 3", True)
        result = self.walk.snapshot()
        self.assertEqual(result["reason"], "full")
        self.assertEqual(result["events"], 4096)
        self.assertEqual(result["groups"], [["channel 1 1"]])
        self.assertFalse(result["active"])

    def test_group_limit_retains_the_last_complete_burst(self):
        self.walk.start()
        for _ in range(512):
            self.walk.record("channel 1 1", False)
            self.walk.record("level 1 3", True)
            self.clock.return_value += 1.5
        self.walk.record("channel 1 2", True)
        result = self.walk.snapshot()
        self.assertEqual(result["reason"], "full")
        self.assertEqual(result["events"], 1024)
        self.assertEqual(result["groups"], [["channel 1 1", "level 1 3"]] * 512)
        self.assertFalse(result["active"])
