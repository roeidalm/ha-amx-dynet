"""Offline page import with synthetic TPanel fields and no HA dependencies."""

import sys
import unittest
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "custom_components" / "amx_dynet")
)
from pages import parse_pages


def page(*buttons, title="Home"):
    return (
        '<?xml version="1.0"?><root><page type="page"><pageID>2</pageID>'
        f"<name>{title}</name>{''.join(buttons)}</page></root>"
    ).encode()


def key(number, name="Lamp", extra=""):
    return f'<button type="general"><na>{name}</na><ch>{number}</ch>{extra}</button>'


def archive(entries):
    data = BytesIO()
    with ZipFile(data, "w", compression=ZIP_DEFLATED) as bundle:
        for name, raw in entries:
            bundle.writestr(name, raw)
    return data.getvalue()


class TestPages(unittest.TestCase):
    def test_zip_pages_and_subpages(self):
        first = page(
            key(61, "תאורה", "<cp>3</cp><fb>momentary</fb><ad>81</ad>"),
            key(9, "", "<sr><te>Air &amp; fan</te></sr>"),
            title="סלון",
        )
        second = (
            b'<page type="subpage"><name>Upstairs</name>'
            b'<button type="bargraph"><lp>21</lp><lv>13</lv><na>Room</na>'
            b"<rl>0</rl><rh>255</rh></button></page>"
        )
        points, skipped = parse_pages(
            archive([("a/first.XML", first), ("b/second.xma", second)])
        )
        self.assertEqual(skipped, 0)
        self.assertEqual(
            points,
            {
                "channel 3 61": {"name": "סלון · תאורה", "type": "button"},
                "channel 1 9": {"name": "סלון · Air & fan", "type": "button"},
                "level 21 13": {"name": "Upstairs · Room", "type": "value"},
            },
        )

    def test_filter_unsupported_and_ambiguous(self):
        extra = [
            "<pf>Subpage</pf>",
            "<ep><command/></ep>",
            "<op>text</op>",
            "<hd>1</hd>",
            "<da>1</da>",
            "<pp>1</pp>",
            "<cp>0</cp>",
            "<cp>22</cp>",
            "<fb>always on</fb>",
            "<fb>inverted channel</fb>",
            "<cm>local action</cm>",
        ]
        blocked = [key(i, extra=tag) for i, tag in enumerate(extra, 1)]
        blocked += [
            key(3958),
            key(-1),
            key(0),
            key(20, "", "<sr><te>on</te></sr><sr><te>off</te></sr>"),
            '<button type="bargraph"><lv>14</lv><na>X</na></button>',
            '<button type="text input"><ch>32</ch><na>Type</na></button>',
            '<button type="general"><ad>33</ad><na>Address only</na></button>',
            key(40, "A"),
            key(40, "B"),
            key(40, "A"),
            key(42, "Password", "<sr><te>Enter</te></sr>"),
            key(43, "", "<sr><te>קוד אישי</te></sr>"),
            key(6),  # Earlier protected address cannot return via an alias.
            key(41, "x" * 80 + "A"),
            key(41, "x" * 80 + "B"),
        ]
        points, skipped = parse_pages(page(*blocked, key(3957), key(3957)))
        self.assertEqual(list(points), ["channel 1 3957"])
        self.assertEqual(skipped, len(blocked) + 1)

    def test_limits_and_bad_xml(self):
        good = page(key(1))
        cases = [
            b"",
            b"PK\x03\x04bad",
            b"<page>",
            b"<page/>",
            page(key(1), title="Credentials"),
            b'<page type="page" xmlns:test="urn:unsupported"></page>',
            b'<!DOCTYPE x [<!ENTITY name "lamp">]>'
            + page(key(1, "&name;")).split(b"?>")[1],
            b"<d>" * 33 + b"</d>" * 33,
            b"x" * (1024 * 1024 + 1),
            page(key(1, extra="<ch>2</ch>")),
            page(*(key(i) for i in range(1, 514))),
            archive([("valid.xml", good), ("../other.xma", good)]),
            archive([("first.xml", good), ("bad.xml", b"<")]),
            archive([("project.tp4", good)]),
            archive([("large.xml", good + b" " * 1048576)]),
            archive([(f"{i}.xml", good) for i in range(257)]),
            archive([(f"{i}.xml", good + b" " * 990000) for i in range(9)]),
        ]
        for i, data in enumerate(cases):
            with self.subTest(i=i), self.assertRaises(ValueError):
                parse_pages(data)
