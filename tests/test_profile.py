"""Offline profile tests without loading Home Assistant's package initializer."""

import importlib
from pathlib import Path
import sys
from types import ModuleType
import unittest

ROOT = Path(__file__).resolve().parents[1]
package = ModuleType("_amx_csv_tests")
package.__path__ = [str(ROOT / "custom_components" / "amx_dynet")]
sys.modules[package.__name__] = package
profile = importlib.import_module(f"{package.__name__}.profile")
parse_csv = profile.parse_csv


class ProfileTests(unittest.TestCase):
    def reject(self, raw, mode="amx"):
        with self.assertRaisesRegex(ValueError, "^invalid_profile$"):
            parse_csv(raw, mode)

    def test_example(self):
        points, skipped = parse_csv((ROOT / "examples/panel.csv").read_bytes(), "amx")
        self.assertEqual((len(points), skipped), (5, 0))
        self.assertEqual(
            points["level 1 3"],
            {"type": "number", "name": "טמפרטורת יעד", "min": 18, "max": 28},
        )

    def test_utf8_bom_and_quoting(self):
        raw = 'Name,Type,Signal\r\n"תאורה, סלון",Button,Channel 01 0061\r\n'
        self.assertEqual(
            parse_csv(raw.encode("utf-8-sig"), "amx"),
            ({"channel 1 61": {"name": "תאורה, סלון", "type": "button"}}, 0),
        )

    def test_dynet(self):
        raw = (
            b"signal,name,type\nlight 3 4,Lamp,dimmer\npreset 3 5,Dusk,button\n"
            b"light 5 1,Kitchen,value\npreset 2 5,Hall,counter"
        )
        points, skipped = parse_csv(raw, "dynet")
        self.assertEqual((len(points), skipped), (4, 0))
        self.assertEqual(points["light 3 4"], {"name": "Lamp", "type": "dimmer"})
        self.assertEqual(points["preset 3 5"]["type"], "button")
        for mode in ("amx", "demo", "listen", "unknown"):
            self.reject(raw, mode)
        for signal in ("light 0 1", "preset 255 1", "preset 1 255", "channel 1 2"):
            self.reject(f"signal,name,type\n{signal},A,button".encode(), "dynet")

    def test_numeric_ranges(self):
        header = b"signal,name,type,min,max\nlevel 1 2,Slider,number,"
        self.assertEqual(parse_csv(header + b"0,255", "amx")[0]["level 1 2"]["min"], 0)
        for bounds in (b",", b"1,", b"-1,0", b"0,256", b"0.1,1", b"2,2", b"2,1"):
            self.reject(header + bounds)
        self.reject(b"signal,name,type\nlevel 1 2,Slider,number")
        self.reject(b"signal,name,type,min,max\nlevel 1 2,Slider,value,0,200")

    def test_suppresses_conflicts_and_repeats(self):
        rows = (
            b"signal,name,type\nchannel 1 2,A,button\nchannel 01 2,B,button\n"
            b"channel 1 2,A,button\nlevel 1 3,C,temp\nlevel 1 3,C,temp"
        )
        self.assertEqual(
            parse_csv(rows, "amx"), ({"level 1 3": {"name": "C", "type": "temp"}}, 4)
        )
        self.reject(rows + b"\nlevel 1 3,C,value")

    def test_malformed_profiles_fail_as_a_whole(self):
        valid = b"signal,name,type\nchannel 1 1,Good,button\n"
        for row in (
            b"address 1 5,Hall,button",
            b"channel 0 2,Hall,button",
            b"channel 1 1_2,Hall,button",
            b"channel 1 2,Hall,dimmer",
            b"level 1 14,Hall,value",
            b"level 1 2,Hall,unsupported",
            b"channel 1 2,Hall",
            b'channel 1 2,"Hall,button',
            b"channel 1 2,Hall,button,extra",
            b"channel 1 2,\xff,button",
        ):
            self.reject(valid + row)
        for row in (
            b"",
            b"\n",
            b"signal,name,type",
            b"\0",
            b"a" * (profile.MAX_BYTES + 1),
        ):
            self.reject(row)
        self.reject(b"signal,name,type,name\nchannel 1 1,Lamp,button,A")
        self.reject(b"signal,name,type,Password\nchannel 1 1,Lamp,button,X")

    def test_names(self):
        for name in (
            "",
            "  ",
            "A" * 76,
            "A\nB",
            "A\t",
            "\u202eA",
            "PIN",
            "סיסמה",
            "API Key",
        ):
            self.reject(f'signal,name,type\nlevel 1 1,"{name}",value'.encode())
        name = "א" * 75
        self.assertEqual(
            parse_csv(f"signal,name,type\nlevel 1 1,{name},value".encode(), "amx")[1], 0
        )

    def test_capacity(self):
        raw = b"signal,name,type\n" + b"".join(
            f"channel 1 {n},Test,indicator\n".encode() for n in range(1, 513)
        )
        self.assertEqual(len(parse_csv(raw, "amx")[0]), 512)
        self.reject(raw + b"channel 1 513,Test,indicator")

    def test_synthetic_report(self):
        raw = (
            b"Project title\nFont ID,Font Name\n1,Arial\n\nFunction Codes\n"
            b"Button Name,Channel Port,Channel Code,Level Port,Level Code,Address Code\n"
            b"Mute All,1,4,1,none,85\nVolume,1,none,2,6,85\n"
            b"Setup,0,1,,,2\nNo control,,,,,7\n"
            b"Name,Address Port,Address Code\nFeedback,1,88\n"
        )
        self.assertEqual(
            parse_csv(raw, "amx"),
            (
                {
                    "channel 1 4": {"name": "Mute All", "type": "button"},
                    "level 2 6": {"name": "Volume", "type": "value"},
                },
                2,
            ),
        )
        self.reject(raw, "dynet")

    def test_never_guess_report_fields(self):
        for raw in (
            b"Button Name,Address Port,Address Code\nLamp,1,2",
            b"Button Name,Port,Code\nLamp,1,2",
            b"Button Name,Level Port,Channel Code\nLamp,1,2",
            b"Button Name,Channel Port,Channel Code,Protected\nLamp,1,2,yes",
            b"Button Name,Channel Port,Channel Code\nPasscode,1,2",
            b"Channel Port,Channel Code\n1,2",
            b"Button Name,Channel Port,Channel Code\nLamp,1,2\nFan,1,2",
            b"Name,Channel Port,Channel Code,Address Code\nLamp,,1 2,3",
            b"Name,Channel Port,Channel Code,Page Name\nLamp,1,2,Password",
            b"Name,Channel Port,Channel Code,Command String\nLamp,1,2,macro",
            b"Name,Channel Port,Channel Code\nFont,Size,Count\nArial,1,2",
            b"Name,Channel Port,Channel Code\nID,Address Port,Address Code\nA,1,2",
        ):
            self.reject(raw)
