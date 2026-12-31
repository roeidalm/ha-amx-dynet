"""Standalone tests of the read-only, single-file inventory recognizer."""

import importlib
from pathlib import Path
import sys
from types import ModuleType
import unittest

ROOT = Path(__file__).resolve().parents[1]
package = ModuleType("_amx_netlinx_tests")
package.__path__ = [str(ROOT / "custom_components" / "amx_dynet")]
sys.modules[package.__name__] = package
inventory = importlib.import_module(f"{package.__name__}.netlinx").panel_inventory


class InventoryTests(unittest.TestCase):
    def test_symbols_and_multiple_panels(self):
        source = """PROGRAM_NAME='Test'
DEFINE_DEVICE
dvTP = 11001 : 1 : 0     // סלון
dvWall = 19999:21:0;
DEFINE_CONSTANT
INTEGER LIGHT_ON = 61
VOLUME = $0d;
DEFINE_EVENT
BUTTON_EVENT[dvtp,LIGHT_ON]
{ PUSH: { } }
level_event[11001:1:0,4]
{ }
LEVEL_EVENT [dvWall, VOLUME] {}
BUTTON_EVENT[dvTP,0]
{ }
"""
        panels, skipped = inventory(source.replace("\n", "\r\n").encode("utf-8-sig"))
        self.assertEqual(skipped, 1)
        self.assertEqual(
            panels,
            {
                11001: {
                    "channel 1 61": {"type": "button", "name": "LIGHT_ON"},
                    "level 1 4": {"type": "value", "name": "level 1 4"},
                },
                19999: {"level 21 13": {"type": "value", "name": "VOLUME"}},
            },
        )

    def test_ignore_strings_includes_comments_and_disabled_code(self):
        text = b"""#INCLUDE 'other'
DEFINE_EVENT
// BUTTON_EVENT[10001:1:0,2]
(* Nested (* BUTTON_EVENT[10001:1:0,3] *)
BUTTON_EVENT[10001:1:0,4] // *)
'BUTTON_EVENT[10001:1:0,5]'
" 'buttons // (*', 13,
BUTTON_EVENT[10001:1:0,6]
"
#IF_DEFINED OPTIONAL
BUTTON_EVENT[10001:1:0,7]
#ELSE
BUTTON_EVENT[10001:1:0,8]
#END_IF
BUTTON_EVENT[(* panel *)10001:1:0,9] {
    PUSH: { SEND_STRING 0, "'//', '(*', '*)', 13" }
}
BUTTON_EVENT[unknown,1]
"""
        result, skipped = inventory(text)
        self.assertEqual(skipped, 1)
        self.assertEqual(list(result[10001]), ["channel 1 9"])

    def test_ignore_dynamic_and_non_panel_targets(self):
        rejected = [
            "BUTTON_EVENT[5001:1:0,2]",
            "BUTTON_EVENT[20000:1:0,2]",
            "BUTTON_EVENT[10000:0:0,1]",
            "BUTTON_EVENT[10000:22:0,1]",
            "BUTTON_EVENT[10000:1:1,2]",
            "BUTTON_EVENT[10000:1:0,0]",
            "BUTTON_EVENT[10000:1:0,3958]",
            "LEVEL_EVENT[10000:1:0,14]",
            "BUTTON_EVENT[10000:1:0,1+2]",
            "BUTTON_EVENT[10000:1:0,buttons[1]]",
            "BUTTON_EVENT[panels[n],2]",
            "BUTTON_EVENT[panels]",
            "BUTTON_EVENT[10000:1:0,'5']",
        ]
        result, skipped = inventory(
            ("\n".join(rejected) + "\nBUTTON_EVENT[10000:1:0,3957]").encode()
        )
        self.assertEqual(skipped, len(rejected))
        self.assertEqual(list(result[10000]), ["channel 1 3957"])

    def test_duplicate_aliases_sensitive_names_and_expressions(self):
        source = b"""DEFINE_DEVICE
dvTp = 10001:2:0
DVTP = 10002:2:0
dvUser = 10004:2:0
DEFINE_CONSTANT
INTEGER BTN = 5
integer btn = 6
INTEGER ARRAY[] = {1,2}
PIN_ENTRY = 7
nPassword = 8
COMMAND = 3 + 2
DEFINE_EVENT
BUTTON_EVENT[dvTp,1]
BUTTON_EVENT[dvUser,BTN]
BUTTON_EVENT[dvUser,ARRAY]
BUTTON_EVENT[dvUser,PIN_ENTRY]
BUTTON_EVENT[dvUser,nPassword]
BUTTON_EVENT[dvUser,COMMAND]
BUTTON_EVENT[dvUser,4]
"""
        result, skipped = inventory(source)
        self.assertEqual(skipped, 6)
        self.assertEqual(
            result, {10004: {"channel 2 4": {"name": "channel 2 4", "type": "button"}}}
        )

    def test_conflicting_labels_removed_and_repeats_deduplicated(self):
        result, skipped = inventory(b"""DEFINE_CONSTANT
ONE=1
ALSO_ONE=1
DEFINE_EVENT
BUTTON_EVENT[10000:1:0,ONE]
BUTTON_EVENT[10000:1:0,ALSO_ONE]
BUTTON_EVENT[10000:1:0,ONE]
BUTTON_EVENT[10000:1:0,2]
BUTTON_EVENT[10000:1:0,2]
""")
        self.assertEqual(skipped, 4)
        self.assertEqual(list(result[10000]), ["channel 1 2"])

    def test_invalid_or_unbounded_files(self):
        valid = b"BUTTON_EVENT[11000:1:0,1]\n"
        for raw in (
            b"",
            b"DEFINE_EVENT\nBUTTON_EVENT[unknown,1]",
            valid + b"\0",
            valid + b"\xff",
            valid + b"\x01",
            valid + b"(* unfinished",
            valid + b"'unfinished",
            valid + b"#IF_DEFINED OPTION",
            valid + b"/" * 65537,
            valid + b" " * (4 * 1024 * 1024),
            b"".join(f"BUTTON_EVENT[11000:1:0,{n}]\n".encode() for n in range(1, 514)),
            b"".join(
                f"BUTTON_EVENT[{n}:1:0,1]\n".encode() for n in range(10000, 10129)
            ),
        ):
            with self.assertRaisesRegex(ValueError, "^invalid_inventory$"):
                inventory(raw)
