"""Inventory explicit panel events in one sanitized NetLinx source file.

This is a small line-oriented recognizer, not a compiler. It never opens
includes, executes directives, evaluates expressions or reads a controller.
See AMX NetLinx Language Reference Guide, Comments and Event Parameters.
"""

from io import StringIO
import re

from .const import AMX, normalize
from .pages import SENSITIVE
from .profile import MAX_BYTES, MAX_POINTS

_ID = r"[A-Za-z_][0-9A-Za-z_]{0,74}"
_DPS = r"[0-9]{5}\s*:\s*[0-9]{1,2}\s*:\s*0"
_NUMBER = r"(?:[0-9]{1,5}|\$[a-fA-F0-9]{1,4})"
_COMMENTS = re.compile(r"""//|\(\*|\*\)|['"]""")
_DECLARATION = re.compile(
    rf"((?:(?:CONSTANT|INTEGER|LONG|DEV)\s+){{0,2}})({_ID})\s*(.*)",
    re.I | re.ASCII,
)
_EVENT_START = re.compile(r"(BUTTON|LEVEL)_EVENT\b", re.I | re.ASCII)
_EVENT = re.compile(
    rf"(BUTTON|LEVEL)_EVENT\s*\[\s*({_DPS}|{_ID})\s*,\s*({_NUMBER}|{_ID})\s*\]"
    r"\s*(?:\{.*)?",
    re.I | re.ASCII,
)


def _lines(text):
    """Mask literals and nested (* ... *) comments before recognizing syntax."""
    depth = 0
    single = double = False
    for line in StringIO(text, newline=None):
        if len(line) > 65536:
            raise ValueError
        pieces = []
        start = 0
        for token in _COMMENTS.finditer(line):
            mark = token[0]
            if depth:
                if mark == "(*":
                    depth += 1
                elif mark == "*)":
                    depth -= 1
            elif single:
                if mark == "'":
                    single = False
            elif double:
                if mark == "'":
                    single = True
                elif mark == '"':
                    double = False
            else:
                pieces.append(line[start : token.start()])
                if mark == "//":
                    start = len(line)
                    break
                if mark == "(*":
                    depth = 1
                    pieces.append(" ")
                elif mark == "*)":
                    raise ValueError
                else:
                    single = mark == "'"
                    double = not single
                    pieces.append("?")
            start = token.end()
        if not (depth or single or double):
            pieces.append(line[start:])
        yield "".join(pieces).strip()
    if depth or single or double:
        raise ValueError


def _safe(symbol):
    # Include common camelCase identifiers such as nPassword in the check.
    words = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", symbol)
    return not (SENSITIVE.search(symbol) or SENSITIVE.search(words))


def _declare(symbols, section, line):
    match = _DECLARATION.fullmatch(line)
    if not match:
        return
    prefix, name, rhs = match.groups()
    key = name.upper()
    if key in symbols:
        symbols[key] = None
        return
    if len(symbols) >= 16384:
        raise ValueError
    symbols[key] = None
    if not _safe(name) or not rhs.startswith("="):
        return
    value = rhs[1:].strip().removesuffix(";").strip()
    types = prefix.upper().split()
    if section == "DEFINE_DEVICE":
        if types in ([], ["DEV"]) and re.fullmatch(_DPS, value):
            symbols[key] = value
    elif "DEV" not in types and re.fullmatch(_NUMBER, value):
        symbols[key] = value


def _events(text):
    symbols = {}
    events = []
    section = None
    conditional = braces = count = 0
    for line in _lines(text):
        if not line:
            continue
        word = line.split(maxsplit=1)[0].upper()
        if word.startswith("#"):
            if word in ("#IF_DEFINED", "#IF_NOT_DEFINED", "#IF"):
                conditional += 1
            elif word in ("#END_IF", "#ENDIF"):
                conditional -= 1
                if conditional < 0:
                    raise ValueError
            continue
        if conditional:
            continue
        inside = braces > 0
        braces += line.count("{") - line.count("}")
        if braces < 0:
            raise ValueError
        if inside:
            continue
        if word.startswith("DEFINE_"):
            section = word
        elif _EVENT_START.match(line):
            count += 1
            if count > 16384:
                raise ValueError
            if section in (None, "DEFINE_EVENT") and (match := _EVENT.fullmatch(line)):
                events.append(match.groups())
        elif section in ("DEFINE_CONSTANT", "DEFINE_DEVICE"):
            _declare(symbols, section, line)
    if braces or conditional:
        raise ValueError
    return symbols, events, count


def _resolve(symbols, event):
    event_type, device, code = event
    address = device if ":" in device else symbols.get(device.upper())
    literal = bool(re.fullmatch(_NUMBER, code))
    number = code if literal else symbols.get(code.upper())
    if not address or ":" not in address or not number or ":" in number:
        raise ValueError
    panel, port, _ = map(int, address.split(":"))
    if not 10000 <= panel <= 19999:
        raise ValueError
    number = int(number[1:], 16) if number.startswith("$") else int(number)
    button = event_type.upper() == "BUTTON"
    kind = "channel" if button else "level"
    key = normalize(f"{kind} {port} {number}", AMX)
    return (
        panel,
        key,
        {"type": "button" if button else "value", "name": key if literal else code},
    )


def panel_inventory(raw: bytes) -> tuple[dict[int, dict[str, dict]], int]:
    """Return candidates per panel and the count of discarded event headers."""
    try:
        if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_BYTES:
            raise ValueError
        text = raw.decode("utf-8-sig")
        if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", text):
            raise ValueError
        symbols, events, count = _events(text)
        panels = {}
        total = 0
        for event in events:
            try:
                panel, key, item = _resolve(symbols, event)
            except ValueError:
                continue
            points = panels.setdefault(panel, {})
            if key not in points:
                total += 1
                points[key] = item
                if len(points) > MAX_POINTS or total > 4096 or len(panels) > 128:
                    raise ValueError
            elif points[key] != item:
                points[key] = None
        result = {}
        for panel, points in panels.items():
            valid = {key: item for key, item in points.items() if item is not None}
            if valid:
                result[panel] = valid
                count -= len(valid)
        if not result:
            raise ValueError
        return result, count
    except ValueError:
        raise ValueError("invalid_inventory") from None
