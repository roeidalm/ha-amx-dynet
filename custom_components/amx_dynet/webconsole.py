"""NI-X100 WebConsole Emulate. Short presses and bounded level controls only.

Derived from the WebConsole interface in 3.60.453. Never follow redirects,
use a proxy, execute response content, or retry a write. Called off the HA loop.
"""

from base64 import b64encode
from http.client import HTTPConnection, HTTPSConnection, HTTPException
from ipaddress import IPv4Address, IPv4Network
import re
from ssl import SSLError
from urllib.parse import urlencode
from xml.etree import ElementTree as ET

NETWORKS = tuple(
    IPv4Network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
)
PATH = "/web/devices/control.xml"
MAX_REPLY = 32768


class WebError(Exception):
    """Only an allowlisted error code reaches HA."""


class NoFeedback(WebError):
    """The correct address exists but the response has no feedback value."""


def _number(value, high, low=1):
    if type(value) is not int or not low <= value <= high:
        raise WebError("invalid_response")
    return value


def query(settings, key, action="status", value=None):
    """Build the same fixed numeric request as the NI Emulate controls."""
    if not isinstance(key, str) or not re.fullmatch(
        r"(channel|level) [1-9][0-9]? [1-9][0-9]{0,3}", key
    ):
        raise WebError("invalid_response")
    kind, port, number = key.split()
    channel = kind == "channel"
    if kind not in ("channel", "level") or action not in (
        ("status", "channelPush", "channelRelease")
        if channel
        else ("status", "setLevel")
    ):
        raise WebError("invalid_response")
    if action == "setLevel":
        _number(value, 255, 0)
    elif value is not None:
        raise WebError("invalid_response")
    code = _number(int(number), 3957 if channel else 13)
    return (
        PATH
        + "?"
        + urlencode(
            {
                "systemNumber": _number(settings["system"], 65535),
                "deviceNumber": _number(settings["device"], 19999, 10000),
                "portNumber": _number(int(port), 21),
                "method": "emulate",
                "channel": code if channel else "",
                "level": "" if channel else code,
                "levelValue": value if value is not None else "",
                "command": "",
                "string": "",
                "from": "system-controlEmulate",
                "action": action,
            }
        )
    )


def _xml(payload, *, expected_root="control"):
    # Only the expected legacy XML response. Do not load stylesheets or DTDs.
    if (
        len(payload) > MAX_REPLY
        or b"\0" in payload
        or re.search(rb"<!(?!\[CDATA\[)", payload)
    ):
        raise WebError("invalid_response")
    # Some NI web resources declare Latin-1. Never use an arbitrary codec
    # selected by a response or let an encoding change hide XML markup.
    declaration = re.match(
        rb"""<\?xml\s+[^?]*?\bencoding\s*=\s*["']([^"']+)["']""",
        payload.removeprefix(b"\xef\xbb\xbf"),
    )
    encoding = declaration[1].lower() if declaration else b"utf-8"
    if encoding not in (b"utf-8", b"utf8", b"iso-8859-1"):
        raise WebError("invalid_response")
    try:
        root = ET.fromstring(
            payload.decode("latin-1" if encoding == b"iso-8859-1" else "utf-8-sig")
        )
    except (ET.ParseError, UnicodeError, ValueError):
        root = None
    if (
        root is None
        or root.tag != expected_root
        or any(
            str(node.tag).lower() in {"error", "fault", "exception"}
            for node in root.iter()
        )
    ):
        raise WebError("invalid_response")
    return root


def _read_int(root, field):
    for name in field.split("/")[:-1]:
        parent = root.findall(name)
        if len(parent) != 1:
            raise WebError("invalid_response")
        root = parent[0]
    elements = root.findall(field.split("/")[-1])
    if (
        len(elements) == 1
        and not len(elements[0])
        and (text := (elements[0].text or "").strip())
    ):
        if (
            len(text) <= 11
            and text.removeprefix("-").isascii()
            and text.removeprefix("-").isdecimal()
        ):
            return int(text)
    raise WebError("invalid_response")


def _address(root, settings, key, *, write=False):
    """A write can have an empty control document. Check every echoed address."""
    if write and not any(
        root.find(name) is not None
        for name in ("system", "device", "port", "channels", "levels")
    ):
        return
    kind, port, number = key.split()
    for field, expected in (
        ("system", settings["system"]),
        ("device", settings["device"]),
        ("port", int(port)),
    ):
        if _read_int(root, field + "/number") != expected:
            raise WebError("invalid_response")
    path = f"{kind}s/{kind}/"
    if write and root.find("channels") is None and root.find("levels") is None:
        return
    if _read_int(root, path + "number") != int(number):
        raise WebError("invalid_response")


def report(root, settings, key):
    """Accept feedback only for the requested device, logical port and system."""
    _address(root, settings, key)
    kind = key.split()[0]
    path = f"{kind}s/{kind}/"
    value = root.find(
        path + ("feedbackChannelStatus" if kind == "channel" else "currentValue")
    )
    if value is None or (not len(value) and not (value.text or "").strip()):
        raise NoFeedback("invalid_response")
    if kind == "channel":
        return bool(_number(_read_int(root, path + "feedbackChannelStatus"), 1, 0))
    return _read_int(root, path + "currentValue")


def _destination(settings):
    host, port = settings["host"], _number(settings["port"], 65535)
    try:
        if type(host) is not str or not any(
            IPv4Address(host) in net for net in NETWORKS
        ):
            raise ValueError
    except ValueError:
        raise WebError("invalid_host")
    secure = settings["https"]
    headers = {
        "Connection": "close",
        "Cache-Control": "no-cache, no-store",
        "Accept": "application/xml, text/xml",
    }
    if "username" in settings or "password" in settings:
        if (
            secure is not True
            or not all(
                isinstance(settings.get(k), str) and settings[k]
                for k in ("username", "password")
            )
            or ":" in settings["username"]
        ):
            raise WebError("web_auth")
        raw = (settings["username"] + ":" + settings["password"]).encode("utf-8")
        headers["Authorization"] = "Basic " + b64encode(raw).decode("ascii")
    return host, port, secure, headers


def _request(settings, path, *, expected_root="control"):
    host, port, secure, headers = _destination(settings)
    connection = (HTTPSConnection if secure else HTTPConnection)(host, port, timeout=3)
    try:
        connection.request("GET", path, headers=headers)
        with connection.getresponse() as response:
            if (
                response.status == 401
                and secure
                and "username" not in settings
                and response.getheader("WWW-Authenticate", "")
                .lower()
                .startswith("basic ")
            ):
                raise WebError("web_basic")
            if response.status in (401, 403):
                raise WebError("web_auth")
            if response.status != 200:
                raise WebError("invalid_response")
            return _xml(response.read(MAX_REPLY + 1), expected_root=expected_root)
    except SSLError:
        raise WebError("web_tls") from None
    except (OSError, HTTPException):
        raise WebError("cannot_connect") from None
    finally:
        connection.close()


def status(settings, key):
    return report(_request(settings, query(settings, key)), settings, key)


def operate(settings, key, value=None):
    """One executor job ensures a release is attempted even if the push reply fails."""
    _destination(settings)
    if value is not None:
        _address(
            _request(settings, query(settings, key, "setLevel", value)),
            settings,
            key,
            write=True,
        )
        return
    push = query(settings, key, "channelPush")
    release = query(settings, key, "channelRelease")
    try:
        _address(_request(settings, push), settings, key, write=True)
    finally:
        try:
            _address(_request(settings, release), settings, key, write=True)
        except WebError:
            raise WebError("release_unconfirmed") from None
