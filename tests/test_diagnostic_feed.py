"""NI diagnostics polling, with no network or Home Assistant dependency."""

import importlib
from pathlib import Path
from ssl import SSLError
import sys
from types import ModuleType
import unittest
from unittest.mock import patch

pkg = ModuleType("_amx_diagnostics_tests")
pkg.__path__ = [
    str(Path(__file__).resolve().parents[1] / "custom_components" / "amx_dynet")
]
sys.modules[pkg.__name__] = pkg
feed = importlib.import_module(f"{pkg.__name__}.diagnostic_feed")
web = feed.webconsole
SETTINGS = {"host": "192.168.0.25", "https": False, "port": 80}
SCOPED = {**SETTINGS, "device": 11001, "system": 7}
KEY = "channel 2 61"
PUSH = ("", False, 11001, 7, KEY)
RELEASE = ("", True, 11001, 7, KEY)


def xml(*records):
    body = "".join(f"<d>{record}</d>" for record in records)
    return f"<system-diagnosticMessages>{body}</system-diagnosticMessages>".encode()


class DiagnosticFeedTests(unittest.TestCase):
    def setUp(self):
        self.http = self.enterContext(patch.object(web, "HTTPConnection"))
        self.https = self.enterContext(patch.object(web, "HTTPSConnection"))
        self.reply = (
            self.http.return_value.getresponse.return_value.__enter__.return_value
        )
        self.reply.status = 200

    def test_fixed_read_only_request_and_scoped_inputs(self):
        self.reply.read.return_value = xml(
            "09/13/2006  16:40:44.717\tpush[ 11001 : 02 : 07 , 061 ]",
            "RELEASE[11001:2:7,61]",
            "PUSH[19999:21:65535,3957]",
            "12:01:02 PUSH[11001:2:8,61]",
        )
        expected = [("09/13/2006 16:40:44.717", *PUSH[1:]), RELEASE]
        self.assertEqual(feed.fetch(SCOPED), expected)
        self.http.assert_called_once_with(SETTINGS["host"], 80, timeout=3)
        request = self.http.return_value.request
        request.assert_called_once()
        self.assertEqual(
            request.call_args.args,
            ("GET", "/web/devices/system-diagnosticMessages.xml"),
        )
        self.assertNotIn("Authorization", request.call_args.kwargs["headers"])
        self.reply.read.assert_called_once_with(web.MAX_REPLY + 1)
        self.http.return_value.close.assert_called_once()
        self.https.assert_not_called()
        self.assertEqual(
            feed.fetch(SETTINGS),
            expected
            + [
                ("", False, 19999, 65535, "channel 21 3957"),
                ("12:01:02", False, 11001, 8, KEY),
            ],
        )

    def test_ignore_noninputs_malformed_rows_and_unrelated_text(self):
        self.reply.read.return_value = xml(
            "PUSH[11001:2:7,61]",
            "COMMAND private PUSH[11001:2:7,61]",
            "CHON[11001:2:7,61]",
            "Level From [11001:2:7] - Level 1",
            "PUSH[11001:2:7,61] extra",
            "PUSH[11001:2:7,61]<inner/>",
            "<inner>PUSH[11001:2:7,61]</inner>",
            "PUSH[11001:2:7,61]\nRELEASE[11001:2:7,61]",
            "PUSH[5001:1:7,1]",
            "PUSH[11001:22:7,1]",
            "PUSH[11001:1:7,3958]",
            "PUSH[11001:1:0,1]",
            "PUSH[11001:1:65536,1]",
            " " * 512 + "PUSH[11001:2:7,61]",
        )
        self.assertEqual(feed.fetch(SETTINGS), [PUSH])
        self.reply.read.return_value = xml()
        self.assertEqual(feed.fetch(SETTINGS), [])

    def test_cdata_text_without_dtd_or_entity_declarations(self):
        self.reply.read.return_value = xml("<![CDATA[PUSH[11001:2:7,61]]]>")
        self.assertEqual(feed.fetch(SCOPED), [PUSH])
        self.reply.read.return_value = (
            b'<!DOCTYPE system-diagnosticMessages [<!ENTITY msg "PUSH[11001:2:7,61]">]>'
            + xml("&msg;")
        )
        with self.assertRaisesRegex(web.WebError, "invalid_response"):
            feed.fetch(SCOPED)

    def test_xml_encoding_and_root_are_restricted(self):
        self.reply.read.return_value = (
            b'<?xml version="1.0" encoding="ISO-8859-1"?>'
            + xml("private", "PUSH[11001:2:7,61]").replace(b"private", b"caf\xe9")
        )
        self.assertEqual(feed.fetch(SCOPED), [PUSH])
        with self.assertRaises(web.WebError):
            web.status(SCOPED, KEY)
        for payload in (
            b"<control/>",
            b"<html>private</html>",
            b"<private>",
            b"\xff",
            b"<!DOCTYPE system-diagnosticMessages>" + xml(),
            b'<?xml version="1.0" encoding="UTF-7"?>' + xml(),
            xml("<error>private</error>"),
            xml("private" * web.MAX_REPLY),
        ):
            self.reply.read.return_value = payload
            with self.assertRaisesRegex(web.WebError, "^invalid_response$") as caught:
                feed.fetch(SETTINGS)
            self.assertIsNone(caught.exception.__context__)

    def test_no_scope_broadening_auth_downgrade_or_redirect(self):
        for fields in (
            {"device": 11001},
            {"system": 7},
            {"system": True, "device": 11001},
            {"device": 5001, "system": 7},
            {"username": "fixture", "password": "test"},
        ):
            with self.assertRaises(web.WebError):
                feed.fetch({**SETTINGS, **fields})
        self.http.assert_not_called()
        self.https.return_value.request.side_effect = SSLError("fixture")
        with self.assertRaisesRegex(web.WebError, "^web_tls$"):
            feed.fetch({**SETTINGS, "https": True, "port": 443})
        self.http.assert_not_called()
        self.reply.status = 302
        with self.assertRaisesRegex(web.WebError, "^invalid_response$"):
            feed.fetch(SCOPED)
        self.http.return_value.request.assert_called_once()
        self.reply.read.assert_not_called()


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.capture = feed.Capture(11001, 7)

    def test_baseline_overlap_and_late_release(self):
        capture = self.capture
        first = ("12:00:00", *PUSH[1:])
        released = ("12:00:01", *RELEASE[1:])
        second = ("12:00:02", *PUSH[1:])
        self.assertEqual(capture.feed([first, released], baseline=True), [])
        self.assertEqual(capture.feed([first, released, second]), [KEY])
        self.assertEqual(capture.feed([released, ("12:00:03", *PUSH[1:])]), [])
        self.assertEqual(capture.skipped, 4)
        self.assertEqual(capture.feed([("12:00:04", *RELEASE[1:])]), [])
        self.assertEqual(capture.feed([("12:00:05", *PUSH[1:])]), [KEY])

    def test_consecutive_unstamped_snapshots_and_split_edges(self):
        capture = self.capture
        pair = [PUSH, RELEASE]
        self.assertEqual(capture.feed(pair, baseline=True), [])
        self.assertEqual(capture.feed(pair), [])
        self.assertEqual(capture.feed([]), [])
        self.assertEqual(capture.feed(pair), [KEY])
        self.assertEqual(capture.feed(pair), [])
        self.assertEqual(capture.feed([PUSH]), [KEY])
        self.assertEqual(capture.feed([PUSH]), [])
        self.assertEqual(capture.feed([RELEASE]), [])
        self.assertEqual(capture.feed([PUSH]), [KEY])
        self.assertEqual(capture.skipped, 5)

    def test_identity_includes_port_and_source(self):
        other = "channel 3 61"
        rows = [
            ("12:00:00", *PUSH[1:]),
            ("12:00:00", False, 11001, 7, other),
            ("12:00:01", True, 11002, 7, KEY),
            ("12:00:02", True, 11001, 8, KEY),
            ("12:00:03", *PUSH[1:]),
        ]
        self.assertEqual(self.capture.feed(rows), [KEY, other])
        self.assertEqual(self.capture.skipped, 3)

    def test_bound_history_without_replaying_old_presses(self):
        with patch.object(feed, "_MAX_EDGES", 2):
            pair = [("12:00:00", *PUSH[1:]), ("12:00:01", *RELEASE[1:])]
            self.assertEqual(self.capture.feed(pair), [KEY])
            self.assertEqual(self.capture.feed([("12:00:02", *PUSH[1:])]), [])
            self.assertEqual(self.capture.feed(pair), [])
            self.assertEqual(self.capture.skipped, 3)
