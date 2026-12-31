"""Validate install layout and bundled language files without Home Assistant."""

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOMAIN = "amx_dynet"
COMPONENT = ROOT / "custom_components" / DOMAIN


def keys(tree):
    return {
        key: keys(value) if isinstance(value, dict) else None
        for key, value in tree.items()
    }


class PackageTests(unittest.TestCase):
    def test_package(self):
        self.assertEqual(
            [
                i.name
                for i in COMPONENT.parent.iterdir()
                if i.is_dir() and not i.name.startswith("_")
            ],
            [DOMAIN],
        )
        manifest = json.loads((COMPONENT / "manifest.json").read_text())
        hacs = json.loads((ROOT / "hacs.json").read_text())
        self.assertEqual(manifest["domain"], DOMAIN)
        self.assertEqual(hacs["name"], manifest["name"])
        self.assertTrue(manifest["config_flow"])
        self.assertRegex(manifest["version"], r"^\d+\.\d+\.\d+$")
        self.assertFalse(hacs.get("zip_release", False))
        for file in (
            "__init__.py",
            "config_flow.py",
            "brand/icon.png",
            "LICENSE",
            "NOTICE",
        ):
            self.assertTrue((COMPONENT / file).is_file(), file)

    def test_locales(self):
        reference = json.loads((COMPONENT / "strings.json").read_text())
        for locale in ("he", "en"):
            labels = json.loads((COMPONENT / f"translations/{locale}.json").read_text())
            self.assertEqual(keys(reference), keys(labels))
            if locale == "en":
                self.assertEqual(reference, labels)
