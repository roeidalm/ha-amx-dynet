"""Offline NI WebConsole contract tests. Both HTTP transports are mocks."""

import importlib
from pathlib import Path
from ssl import SSLError
import sys
from types import ModuleType
import unittest
from unittest.mock import patch

pkg = ModuleType("_amx_web_tests")
pkg.__path__ = [
    str(Path(__file__).resolve().parents[1] / "custom_components" / "amx_dynet")
]
sys.modules[pkg.__name__] = pkg
web = importlib.import_module(f"{pkg.__name__}.webconsole")

SETTINGS = {
    "host": "192.168.0.15",
    "https": False,
    "port": 80,
    "system": 7,
    "device": 11001,
}
CHANNEL = "channel 2 61"
LEVEL = "level 2 4"
PREFIX = (
    "/web/devices/control.xml?systemNumber=7&deviceNumber=11001&portNumber=2"
    "&method=emulate"
)
SUFFIX = "&command=&string=&from=system-controlEmulate&action="
PUSH = PREFIX + "&channel=61&level=&levelValue=" + SUFFIX + "channelPush"
RELEASE = PREFIX + "&channel=61&level=&levelValue=" + SUFFIX + "channelRelease"
BASE = (
    b"<control><system><number>7</number></system>"
    b"<device><number>11001</number></device><port><number>2</number></port>"
)
ON = (
    BASE + b"<channels><channel><number>61</number>"
    b"<feedbackChannelStatus>1</feedbackChannelStatus></channel></channels></control>"
)
VALUE = (
    BASE + b"<levels><level><number>4</number>"
    b"<currentValue>225</currentValue></level></levels></control>"
)


class WebConsoleTests(unittest.TestCase):
    def setUp(self):
        for name in ("HTTPConnection", "HTTPSConnection"):
            transport = patch.object(web, name)
            factory = transport.start()
            self.addCleanup(transport.stop)
            response = (
                factory.return_value.getresponse.return_value.__enter__.return_value
            )
            response.status = 200
            response.read.return_value = ON
            response.getheader.return_value = ""
            if name == "HTTPConnection":
                self.http, self.reply = factory, response
            else:
                self.https, self.secure_reply = factory, response

    def test_exact_query_and_zero_level_kept(self):
        self.assertEqual(
            web.query(SETTINGS, CHANNEL),
            PREFIX + "&channel=61&level=&levelValue=" + SUFFIX + "status",
        )
        self.assertEqual(web.query(SETTINGS, CHANNEL, "channelPush"), PUSH)
        self.assertEqual(web.query(SETTINGS, CHANNEL, "channelRelease"), RELEASE)
        self.assertEqual(
            web.query(SETTINGS, LEVEL),
            PREFIX + "&channel=&level=4&levelValue=" + SUFFIX + "status",
        )
        self.secure_reply.read.return_value = VALUE
        for value in (0, 22, 255):
            expected = (
                PREFIX + f"&channel=&level=4&levelValue={value}" + SUFFIX + "setLevel"
            )
            self.assertEqual(web.query(SETTINGS, LEVEL, "setLevel", value), expected)
            self.https.reset_mock()
            web.operate({**SETTINGS, "https": True, "port": 443}, LEVEL, value)
            self.https.assert_called_once_with(SETTINGS["host"], 443, timeout=3)
            request = self.https.return_value.request
            request.assert_called_once()
            self.assertEqual(request.call_args.args, ("GET", expected))
            self.assertNotIn("Authorization", request.call_args.kwargs["headers"])
            self.https.return_value.close.assert_called_once()
        self.http.assert_not_called()

    def test_validate_destination_and_method_before_sending(self):
        for key in (
            None,
            "",
            "channel 1",
            "level 01 1",
            "level 1 +2",
            "channel 1 ١",
            "channel 1 invalid",
            "channel 0 1",
            "level 22 1",
            "channel 1 0",
            "channel 1 3958",
            "level 1 14",
            "light 1 1",
        ):
            with self.subTest(key=key), self.assertRaises(web.WebError):
                web.status(SETTINGS, key)
        for field, invalid in {
            "device": [9999, 20000, "11001"],
            "system": [0, 65536, True, 1.0],
            "port": [0, 65536, False],
        }.items():
            for value in invalid:
                with (
                    self.subTest(field=field, value=value),
                    self.assertRaises(web.WebError),
                ):
                    web.status({**SETTINGS, field: value}, CHANNEL)
        for args in (
            (CHANNEL, "setLevel", 1),
            (LEVEL, "channelRelease"),
            (LEVEL, "setLevel"),
            (CHANNEL, "status", 2),
            (CHANNEL, "channelPush", 0),
            (CHANNEL, "unsupported"),
        ):
            with self.subTest(args=args), self.assertRaises(web.WebError):
                web.query(SETTINGS, *args)
        for value in (-1, 256, 22.5, "22", True, None):
            with self.subTest(value=value), self.assertRaises(web.WebError):
                web.operate(SETTINGS, LEVEL, value)
        self.http.assert_not_called()
        self.https.assert_not_called()

    def test_read_status_preserves_boolean_and_numeric_types(self):
        self.assertIs(web.status(SETTINGS, CHANNEL), True)
        self.reply.read.assert_called_once_with(web.MAX_REPLY + 1)
        self.reply.read.return_value = ON.replace(
            b"<feedbackChannelStatus>1",
            b"<inputChannelStatus>1</inputChannelStatus>"
            b"<outputChannelStatus>1</outputChannelStatus>"
            b"<feedbackChannelStatus>0",
        )
        self.assertIs(web.status(SETTINGS, CHANNEL), False)
        self.reply.read.return_value = VALUE
        self.assertEqual(web.status(SETTINGS, LEVEL), 225)
        self.assertEqual(self.http.return_value.close.call_count, 3)

    def test_invalid_xml_and_wrong_address_are_never_feedback(self):
        for payload in (
            b"",
            b"<html>login</html>",
            b"<control>",
            b"\xff" + ON,
            b"\0" + ON,
            b"<!DOCTYPE control>" + ON,
            b" " * web.MAX_REPLY + ON,
            ON.replace(b"</control>", b"<error/></control>"),
            ON.replace(b">7<", b">8<"),
            ON.replace(b">11001<", b">11002<"),
            ON.replace(b">2<", b">1<"),
            ON.replace(b">61<", b">62<"),
            ON.replace(b">1<", b">2<"),
            ON.replace(b">1<", b">1.0<"),
            ON.replace(b">61<", b">61</number><number>61<"),
            ON.replace(b">61<", b">61<extra/><"),
            ON.replace(
                b"<feedbackChannelStatus>",
                b"</channel><channel><feedbackChannelStatus>",
            ),
            VALUE,
        ):
            self.reply.read.return_value = payload
            with (
                self.subTest(payload=payload[:90]),
                self.assertRaisesRegex(web.WebError, "^invalid_response$"),
            ):
                web.status(SETTINGS, CHANNEL)

    def test_refuse_nonprivate_hosts_and_plain_http_login(self):
        for host in (
            "127.0.0.1",
            "169.254.4.5",
            "0.0.0.0",
            "192.0.2.1",
            "172.32.0.1",
            "ni.local",
            "http://192.168.0.15",
            "192.168.0.15:80",
            "::1",
            167772161,
        ):
            with (
                self.subTest(host=host),
                self.assertRaisesRegex(web.WebError, "^invalid_host$"),
            ):
                web.status({**SETTINGS, "host": host}, CHANNEL)
        for options in (
            {"username": "example", "password": "fixture"},
            {"password": "fixture"},
            {"https": True, "username": "example"},
            {"https": True, "password": "fixture"},
            {"https": True, "username": "not:a:user", "password": "fixture"},
            {"https": True, "username": "example", "password": ""},
        ):
            with self.assertRaisesRegex(web.WebError, "^web_auth$"):
                web.status({**SETTINGS, **options}, CHANNEL)
        self.http.assert_not_called()
        self.https.assert_not_called()

    def test_no_redirects_credentials_or_tls_fallback(self):
        secure = {**SETTINGS, "https": True, "port": 443}
        login = {**secure, "username": "example", "password": "fixture"}
        self.reply.status = 401
        self.reply.getheader.return_value = 'Basic realm="Example"'
        with self.assertRaisesRegex(web.WebError, "^web_auth$"):
            web.status(SETTINGS, CHANNEL)
        self.http.assert_called_once()
        self.http.reset_mock()
        for status in (301, 302, 303, 307, 308, 401, 403, 500):
            self.https.reset_mock()
            self.secure_reply.status = status
            self.secure_reply.getheader.return_value = "https://example.invalid/"
            with self.subTest(status=status), self.assertRaises(web.WebError) as caught:
                web.status(login, CHANNEL)
            self.assertNotIn("fixture", str(caught.exception))
            self.https.assert_called_once_with(SETTINGS["host"], 443, timeout=3)
            request = self.https.return_value.request
            request.assert_called_once()
            self.assertNotIn("fixture", request.call_args.args[1])
            self.assertTrue(
                request.call_args.kwargs["headers"]["Authorization"].startswith(
                    "Basic "
                )
            )
            self.secure_reply.read.assert_not_called()
            self.https.return_value.close.assert_called_once()
        self.secure_reply.status = 401
        self.secure_reply.getheader.return_value = 'Basic realm="Example"'
        with self.assertRaisesRegex(web.WebError, "^web_basic$"):
            web.status(secure, CHANNEL)
        self.https.return_value.request.side_effect = SSLError("certificate rejected")
        with self.assertRaisesRegex(web.WebError, "^web_tls$"):
            web.status(login, CHANNEL)
        self.http.assert_not_called()

    def test_missing_feedback_and_wrong_write_address(self):
        self.reply.read.return_value = ON.replace(b">1</feedback", b"></feedback")
        with self.assertRaises(web.NoFeedback):
            web.status(SETTINGS, CHANNEL)
        self.http.reset_mock()
        self.reply.read.side_effect = [ON, ON.replace(b">61<", b">62<")]
        with self.assertRaisesRegex(web.WebError, "^release_unconfirmed$"):
            web.operate(SETTINGS, CHANNEL)
        self.assertEqual(
            [c.args for c in self.http.return_value.request.call_args_list],
            [("GET", PUSH), ("GET", RELEASE)],
        )
        self.http.reset_mock()
        with self.assertRaisesRegex(web.WebError, "^web_auth$"):
            web.operate(
                {**SETTINGS, "username": "example", "password": "fixture"}, CHANNEL
            )
        self.http.assert_not_called()

    def test_lost_push_still_releases_once_and_never_retries(self):
        for errors, expected in (
            ([TimeoutError(), ON], "cannot_connect"),
            ([ON, TimeoutError()], "release_unconfirmed"),
            ([TimeoutError(), TimeoutError()], "release_unconfirmed"),
        ):
            self.http.reset_mock()
            connection = self.http.return_value
            self.reply.read.side_effect = errors
            with (
                self.subTest(errors=errors),
                self.assertRaisesRegex(web.WebError, f"^{expected}$"),
            ):
                web.operate(SETTINGS, CHANNEL)
            self.assertEqual(
                [c.args for c in connection.request.call_args_list],
                [("GET", PUSH), ("GET", RELEASE)],
            )
            self.assertEqual(connection.close.call_count, 2)
        self.https.assert_not_called()

    def test_lost_level_response_does_not_repeat_or_release(self):
        self.reply.read.side_effect = TimeoutError()
        with self.assertRaisesRegex(web.WebError, "^cannot_connect$"):
            web.operate(SETTINGS, LEVEL, 23)
        self.http.return_value.request.assert_called_once()
        self.http.return_value.close.assert_called_once()
        self.https.assert_not_called()
