"""Offline recognition of NetLinx WebConsole and Studio panel inputs.

A record identifies the source panel and signal. Control on a different
panel needs separate verification. Only addresses leave this parser.
"""

from io import StringIO
import re

from .const import AMX, normalize

MAX_BYTES = 512 * 1024
MAX_EVENTS = 4096

# Match the entire notification, never an input-looking phrase in a command,
# diagnostic message, output channel, or feedback record.
_PREFIX = (
    r"(?:Line +[0-9]{1,10} +"
    r"(?:[0-9]{1,4}[-/.][0-9]{1,2}[-/.][0-9]{1,4} +)?"
    r"\([0-9]{1,2}:[0-9]{2}:[0-9]{2}(?:[.,][0-9]{1,6})?(?: [AP]M)?\) *:: *)?"
)
_DPS = (
    r"\[ *(?P<device>1[0-9]{4}) *: *(?P<port>[0-9]{1,5}) *: *"
    r"(?P<system>[0-9]{1,5}) *"
)
_ADDRESS = _DPS + r"\] *- *"
# NI WebConsole, Incoming Messages (firmware v3 fig. 42 / v4 fig. 54).
_WEBCONSOLE = re.compile(
    r"(?:(?P<stamp>(?:[0-9]{1,2}/[0-9]{1,2}/[0-9]{4} +)?"
    r"[0-9]{1,2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?) +)?"
    r"(?P<action>PUSH|RELEASE)" + _DPS + r", *(?P<number>[0-9]{1,5}) *\]",
    re.IGNORECASE | re.ASCII,
)
_BUTTON = re.compile(
    _PREFIX
    + r"(?:Input +Status *: *)?(?P<action>Push(?:ed)?|Released?)"
    + r"(?: *:)?(?: +(?:- *)?From)? *"
    + _ADDRESS
    + r"Channel +(?P<number>[0-9]{1,5})",
    re.IGNORECASE | re.ASCII,
)
# Direction must be explicit. An unqualified level could be master feedback.
_LEVEL = re.compile(
    _PREFIX
    + r"Level +From *:? *"
    + _ADDRESS
    + r"Level +(?P<number>[0-9]{1,5})"
    + r"(?: +(?:- +)?Value(?: *[:=] *| +)[+-]?[0-9]{1,10}(?:\.[0-9]{1,10})?)?",
    re.IGNORECASE | re.ASCII,
)


def parse_notifications(text: str) -> tuple[list[tuple[int, int, str]], int]:
    """Return ordered panel inputs and the count of ignored nonblank records.

    A release only rearms the matching button. Repeated pushes without an
    intervening release are ambiguous and count as skipped records.
    """
    if not isinstance(text, str) or len(text) > MAX_BYTES:
        raise ValueError("invalid_notifications")
    try:
        if len(text.encode("utf-8")) > MAX_BYTES or "\0" in text:
            raise ValueError
    except ValueError:
        raise ValueError("invalid_notifications") from None

    held = set()
    seen = set()
    events = []
    skipped = 0
    for raw in StringIO(text.removeprefix("\ufeff"), newline=None):
        line = raw.strip(" \t\n").replace("\t", " ")
        if not line:
            continue
        if len(line) > 512 or not (
            match := _WEBCONSOLE.fullmatch(line)
            or _BUTTON.fullmatch(line)
            or _LEVEL.fullmatch(line)
        ):
            skipped += 1
            continue
        kind = "level" if match.re is _LEVEL else "channel"
        system = int(match["system"])
        try:
            if not 1 <= system <= 65535:
                raise ValueError
            key = normalize(f"{kind} {match['port']} {match['number']}", AMX)
        except ValueError:
            skipped += 1
            continue
        event = (int(match["device"]), system, key)
        if kind == "channel":
            release = match["action"].lower().startswith("release")
            if match.re is _WEBCONSOLE and match["stamp"]:
                # Overlapping console snapshots can repeat a whole push/release
                # pair. A stale release must never rearm a newer held button.
                identity = (match["stamp"], release, event)
                if identity in seen:
                    skipped += 1
                    continue
                seen.add(identity)
            if release:
                held.discard(event)
                continue
            if event in held:
                skipped += 1
                continue
            held.add(event)
        if len(events) >= MAX_EVENTS:
            raise ValueError("invalid_notifications")
        events.append(event)
    if not events:
        raise ValueError("invalid_notifications")
    return events, skipped
