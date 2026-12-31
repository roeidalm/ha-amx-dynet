"""Offline recognition of a narrow subset of NetLinx Studio Notifications.

A record identifies the source panel and signal, not a verified command for
a different panel. Keep neither timestamps, levels nor the original text.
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
_ADDRESS = (
    r"\[ *(?P<device>1[0-9]{4}) *: *(?P<port>[0-9]{1,5}) *: *"
    r"(?P<system>[0-9]{1,5}) *\] *- *"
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
    events = []
    skipped = 0
    for raw in StringIO(text.removeprefix("\ufeff"), newline=None):
        line = raw.strip(" \t\n").replace("\t", " ")
        if not line:
            continue
        if len(line) > 512 or not (
            match := _BUTTON.fullmatch(line) or _LEVEL.fullmatch(line)
        ):
            skipped += 1
            continue
        kind = "channel" if match.re is _BUTTON else "level"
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
            if match["action"].lower().startswith("release"):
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
