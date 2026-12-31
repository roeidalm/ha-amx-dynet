"""Controller-free invariants for linking, authorization and feedback sampling."""

import importlib
from pathlib import Path
import sys
from types import ModuleType
import unittest
from unittest.mock import patch

pkg = ModuleType("_amx_mgmt")
pkg.__path__ = [
    str(Path(__file__).resolve().parents[1] / "custom_components" / "amx_dynet")
]
sys.modules[pkg.__name__] = pkg
dev = importlib.import_module(f"{pkg.__name__}.devices")
demo = importlib.import_module(f"{pkg.__name__}.demo")
learn = importlib.import_module(f"{pkg.__name__}.learning")
const = importlib.import_module(f"{pkg.__name__}.const")


class DeviceTests(unittest.TestCase):
    def test_plans_never_authorize_their_signals(self):
        plans = {k: const.readonly(k, v) for k, v in demo.POINTS.items()}
        self.assertEqual({v["kind"] for v in demo.DEVICES.values()}, set(dev.REQUIRED))
        for item in demo.DEVICES.values():
            dev.validate_device(item, demo.POINTS)
            dev.validate_device(item, plans)
            self.assertTrue(dev.authorized(item, demo.POINTS))
            self.assertFalse(dev.authorized(item, plans))

    def test_ambiguous_or_partial_actions(self):
        def bad(kind, **changes):
            source = next(v for v in demo.DEVICES.values() if v["kind"] == kind)
            links = {k: v for k, v in {**source["links"], **changes}.items() if v}
            with self.assertRaises(ValueError):
                dev.validate_device({**source, "links": links}, demo.POINTS)

        bad("cover", stop=None)
        bad("switch", on="channel 2 2")
        bad("fan", on="channel 1 5")
        bad("media_player", volume_up=None)
        bad("media_player", play=None)
        bad("climate", state=None)
        bad("climate", heating=None)
        bad("climate", target="level 1 2")
        bad("switch", hidden="channel 2 2")

    def test_missing_indicators_allowed(self):
        for item in demo.DEVICES.values():
            links = {
                k: v
                for k, v in item["links"].items()
                if k not in (*dev.INDICATORS, "heat")
            }
            dev.validate_device({**item, "links": links}, demo.POINTS)


class LearningTests(unittest.TestCase):
    def test_changed_before_repeated_and_no_old_signals(self):
        learner = learn.Learner()
        w = object()
        learner.record("old", True)
        mark = learner.mark(w)
        learner.record("a", True)
        learner.record("a", False)
        learner.record("b", False)
        observations = learner.candidates(mark, w)
        self.assertEqual(list(observations), ["a", "b"])
        self.assertEqual(observations, {"a": (2, True), "b": (1, False)})

    def test_expiry_session_and_capacity(self):
        learner = learn.Learner()
        w = object()
        mark = learner.mark(w)
        with self.assertRaises(ValueError):
            learner.candidates(mark, object())
        with patch.object(learn, "monotonic", return_value=mark[1] + 91):
            with self.assertRaises(ValueError):
                learner.candidates(mark, w)
        for _ in range(1025):
            learner.record("heartbeat", False)
        with self.assertRaises(ValueError):
            learner.candidates(mark, w)
        self.assertEqual(learner.candidates(learner.mark(w), w), {})
