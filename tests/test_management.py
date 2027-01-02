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
backup = importlib.import_module(f"{pkg.__name__}.backup")


class DeviceTests(unittest.TestCase):
    def test_plans_never_authorize_their_signals(self):
        plans = {k: const.readonly(k, v) for k, v in demo.POINTS.items()}
        examples = {v["kind"]: v for v in demo.DEVICES.values()}
        examples.setdefault("light", {**examples["switch"], "kind": "light"})
        self.assertEqual(set(examples), set(dev.REQUIRED))
        for item in examples.values():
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
        bad("climate", heat=None)
        bad("climate", heating="channel 5 20")
        bad("climate", cool=None)
        bad("climate", off=None)
        bad("climate", heat="channel 5 1")
        bad("climate", target="level 1 2")
        bad("climate", current="level 1 3")
        bad("switch", hidden="channel 2 2")

    def test_light_needs_two_distinct_buttons(self):
        switch = next(d for d in demo.DEVICES.values() if d["kind"] == "switch")
        light = {**switch, "kind": "light"}
        links = {s: light["links"][s] for s in ("on", "off")}
        dev.validate_device({**light, "links": links}, demo.POINTS)
        for invalid in (
            {"on": links["on"]},
            {**links, "off": links["on"]},
            {**links, "off": light["links"]["state"]},
            {**links, "target": "level 1 3"},
        ):
            with self.assertRaises(ValueError):
                dev.validate_device({**light, "links": invalid}, demo.POINTS)

    def test_climate_temperature_and_heat_are_optional(self):
        ac = next(d for d in demo.DEVICES.values() if d["kind"] == "climate")
        for extra in ((), ("heat",), ("heat", "state"), ("current",), ("target",)):
            with self.subTest(extra=extra):
                links = {s: ac["links"][s] for s in ("cool", "off", *extra)}
                item = {**ac, "links": links}
                points = {k: demo.POINTS[k] for k in links.values()}
                dev.validate_device(item, points)
                self.assertTrue(dev.authorized(item, points))
                if "target" in links:
                    for limits in ((1, 1), (-1, 35), (0, 256), (15.5, 30), (False, 30)):
                        points[links["target"]] = {
                            "type": "number",
                            "min": limits[0],
                            "max": limits[1],
                        }
                        with self.assertRaises(ValueError):
                            dev.validate_device(item, points)
                        self.assertFalse(dev.authorized(item, points))

    def test_restore_old_switch_new_light_and_cool_only_without_enabling(self):
        profiles = {item["kind"]: item for item in demo.DEVICES.values()}
        ac = profiles["climate"]
        links = {s: ac["links"][s] for s in ("cool", "off")}
        devices = {
            "000000000001": profiles["switch"],
            "000000000002": {**profiles["fan"], "kind": "light"},
            "000000000003": {**ac, "links": links},
        }
        points = {
            key: demo.POINTS[key]
            for item in devices.values()
            for key in item["links"].values()
        }
        saved = backup.dump_backup("amx", points, devices)
        restored, drafts = backup.parse_backup(saved, "amx")
        for uid, item in devices.items():
            self.assertEqual(drafts[uid], {**item, "enabled": False})
            self.assertFalse(dev.authorized(drafts[uid], restored))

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
