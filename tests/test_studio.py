"""Offline NetLinx Studio and WebConsole examples."""

import importlib
from pathlib import Path
import sys
from types import ModuleType
import unittest

ROOT = Path(__file__).resolve().parents[1]
package = ModuleType("_amx_studio_tests")
package.__path__ = [str(ROOT / "custom_components" / "amx_dynet")]
sys.modules[package.__name__] = package
parse = importlib.import_module(f"{package.__name__}.studio").parse_notifications

PUSH = "Input Status:Pushed [11001:1:7] - Channel 61"
RELEASE = "Input Status:Released [11001:1:7] - Channel 61"
FIRST = (11001, 7, "channel 1 61")


class WebConsoleTests(unittest.TestCase):
    def test_published_example_and_overlapping_snapshots(self):
        text = (ROOT / "examples/webconsole-demo.txt").read_text()
        expected = [FIRST, (11001, 7, "channel 2 62"), FIRST]
        self.assertEqual(parse(text), (expected, 0))
        self.assertEqual(parse(text + "\n" + text), (expected, 6))

    def test_numeric_identity_and_stale_release(self):
        text = """9/3/2006 6:10:00.1 PUSH[11001:1:7,61]
9/3/2006 6:10:00.1 RELEASE[11001:1:7,61]
9/3/2006 6:10:00.1 push[ 11001 : 01 : 07 , 061 ]
6:10:00.123456 PUSH[11001:1:7,61]
9/3/2006 6:10:00.1 release[11001:1:7,61]
6:10:01 PUSH[11001:1:7,61]
"""
        self.assertEqual(parse(text), ([FIRST, FIRST], 3))

    def test_holds_and_sources_across_formats(self):
        stamp = "09/13/2006 16:40:44.717\t"
        text = "\r\n".join(
            [
                stamp + "PUSH[11001:1:7,61]",
                stamp + "PUSH[11001:1:8,61]",
                stamp + "PUSH[19999:21:65535,3957]",
                PUSH,
                "RELEASE[11001:1:7,61]",
                PUSH,
                RELEASE,
                "PUSH[11001:1:7,61]",
                "RELEASE[11001:1:7,61]",
                "PUSH[11001:1:7,61]",
            ]
        )
        self.assertEqual(
            parse("\ufeff" + text),
            (
                [
                    FIRST,
                    (11001, 8, "channel 1 61"),
                    (19999, 65535, "channel 21 3957"),
                    FIRST,
                    FIRST,
                    FIRST,
                ],
                1,
            ),
        )

    def test_only_explicit_panel_button_lines(self):
        ignored = [
            "09/13/2006 16:40:44.717 PUSH[0:1:2,255]",
            "PUSH[9999:1:7,61]",
            "PUSH[20000:1:7,61]",
            "PUSH[11001:22:7,61]",
            "PUSH[11001:1:0,61]",
            "PUSH[11001:1:65536,61]",
            "PUSH[11001:1:7,0]",
            "PUSH[11001:1:7,3958]",
            "PUSH[11001:1:7,６１]",
            "Channel Feedback PUSH[11001:1:7,61]",
            "16:40:44.717 CHON[11001:1:7,61]",
            "LEVEL[11001:1:7,1]",
            "PUSH[11001:1:7,61] extra",
            "PUSH[11001:1:7,61] RELEASE[11001:1:7,61]",
            "09/13/2006 PUSH[11001:1:7,61]",
            "16:40:44.1234567 PUSH[11001:1:7,61]",
            "Line 2 (16:40:44):: PUSH[11001:1:7,61]",
        ]
        self.assertEqual(parse("\n".join([*ignored, PUSH])), ([FIRST], len(ignored)))
        with self.assertRaisesRegex(ValueError, "^invalid_notifications$"):
            parse("\n".join([*ignored, "16:40:44 RELEASE[11001:1:7,61]"]))


class StudioTests(unittest.TestCase):
    def test_notifications_in_source_order(self):
        text = """Line     14 2024-06-01 (15:48:00):: Input Status:Pushed [11001:1:7] - Channel 61
Line     15 2024-06-01 (15:48:00):: Feedback:On [11001:1:7] - Channel 61
Line     16 2024-06-01 (15:48:00):: Output Channel:On - From [11001:1:7] - Channel 61
Line     17 2024-06-01 (15:48:00):: Input Status:Released [11001:1:7] - Channel 61
Line 18 (15:48:01.123):: Input Status:Pushed - From [10000:21:65535] - Channel 3957
Line 19 06/01/2024 (03:48:02 PM):: Input Status:Pushed [11001:1:7] - Channel 61
"""
        events, skipped = parse("\ufeff" + text.replace("\n", "\r\n"))
        self.assertEqual(events, [FIRST, (10000, 65535, "channel 21 3957"), FIRST])
        self.assertEqual(skipped, 2)

    def test_independent_holds_across_addresses_systems_and_devices(self):
        lines = [
            PUSH,
            "PUSH [11001:1:7] - Channel 061",
            "PUSH [11001:1:8] - Channel 61",
            "push [19999:1:7] - channel 61",
            "PUSH [11001:2:7] - Channel 61",
            "PUSH [11001:1:7] - Channel 62",
            "Release [11001:1:8] - Channel 61",
            PUSH,
            RELEASE,
            "push:\t[11001 : 1 : 7] - Channel 61",
            RELEASE,
        ]
        events, skipped = parse("\r".join(lines))
        self.assertEqual(
            events,
            [
                FIRST,
                (11001, 8, "channel 1 61"),
                (19999, 7, "channel 1 61"),
                (11001, 7, "channel 2 61"),
                (11001, 7, "channel 1 62"),
                FIRST,
            ],
        )
        self.assertEqual(skipped, 2)

    def test_push_only_log(self):
        distinct = [PUSH.replace("61", str(n)) for n in (1, 2, 3)]
        events, skipped = parse("\n".join(distinct * 3))
        self.assertEqual(events, [(11001, 7, f"channel 1 {n}") for n in (1, 2, 3)])
        self.assertEqual(skipped, 6)

    def test_directional_levels_retain_address_only(self):
        text = """Level From [11003:21:7] - Level 13 - Value -4.5
Input Status:Pushed [11001:1:7] - Channel 61
Level From: [11003:21:7] - Level 13 Value: 212
Level From [11003:1:7] - Level 1
"""
        target = (11003, 7, "level 21 13")
        events, skipped = parse(text)
        self.assertEqual(events, [target, FIRST, target, (11003, 7, "level 1 1")])
        self.assertEqual(skipped, 0)

    def test_skip_junk_outbound_feedback_strings_and_bad_dps(self):
        ignored = [
            "Notifications",
            f"String From [11001:1:7] - {PUSH}",
            f"Line 19 (15:48:02):: Command From [11001:1:7] - {PUSH}",
            f"diagnostic :: {PUSH}",
            f"'{PUSH}'",
            PUSH + " extra information",
            "Push [11001:1:7,61]",
            "Input Status:Held [11001:1:7] - Channel 61",
            "Output Channel:Off - From [11001:1:7] - Channel 61",
            "Feedback:Off [11001:1:7] - Channel 61",
            "Level To [11001:1:7] - Level 1 - Value 99",
            "Level [11001:1:7] - Level 1 - Value 99",
            "Level From [11001:1:7] - Level 14",
            "Level From [11001:1:7] - Level 0",
            "Level From [11001:1:7] - Level 1 - Value private",
            "PUSH [11001:1:7] - Channel 0",
            "PUSH [11001:1:7] - Channel 3958",
            "PUSH [11001:1:7] - Channel -1",
            "PUSH [11001:1:7] - Channel １",
            *[
                PUSH.replace("11001:1:7", dps)
                for dps in (
                    "5001:1:7",
                    "9999:1:7",
                    "20000:1:7",
                    "32002:1:7",
                    "11001:0:7",
                    "11001:22:7",
                    "11001:1:0",
                    "11001:1:65536",
                )
            ],
        ]
        self.assertEqual(
            parse("\n".join([*ignored, "", PUSH])), ([FIRST], len(ignored))
        )

    def test_limits_and_opaque_errors(self):
        pair = PUSH + "\n" + RELEASE + "\n"
        self.assertEqual(len(parse(pair * 4096)[0]), 4096)
        self.assertEqual(parse(PUSH.ljust(512 * 1024)), ([FIRST], 0))
        for text in (
            "",
            "private",
            RELEASE,
            pair * 4097,
            PUSH + "\0",
            PUSH + "\n" + "א" * (256 * 1024),
            PUSH + "\n\ud800",
            PUSH.ljust(512 * 1024 + 1),
        ):
            with self.assertRaisesRegex(ValueError, "^invalid_notifications$"):
                parse(text)

    def test_published_example(self):
        events, skipped = parse((ROOT / "examples/studio-demo.txt").read_text())
        self.assertEqual(skipped, 0)
        self.assertEqual(events, [FIRST, (11001, 7, "channel 1 62"), FIRST])
