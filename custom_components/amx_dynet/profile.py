"""Read offline mapping candidates. Parsing does not authorize writes.

The native format is a strict UTF-8 CSV. TPDesign's Programmer's Report
contains multiple tables and its column layout varies. Only explicitly
labelled port/code pairs are recognized, never addresses, strings or macros.
The optional report reader is provisional pending a real project export.
"""

import csv
from io import StringIO
from itertools import chain
import re

from .const import AMX, DYNET, TYPES, normalize
from .pages import SENSITIVE

MAX_BYTES = 4 * 1024 * 1024
MAX_POINTS = 512
_REQUIRED = {"signal", "name", "type"}
_LABELS = ("button name", "button text", "label", "name")


def _point(signal, name, role, mode, low="", high=""):
    """Validate a single candidate using the same ranges as the manual form."""
    if not re.fullmatch(r"[a-z]+ +[0-9]{1,5} +[0-9]{1,5}", signal):
        raise ValueError
    key = normalize(signal, mode)
    if role not in TYPES[key.split()[0]]:
        raise ValueError
    if not 1 <= len(name) <= 75 or not name.isprintable() or SENSITIVE.search(name):
        raise ValueError
    point = {"name": name, "type": role}
    if role == "number":
        if not all(re.fullmatch(r"[0-9]{1,3}", x) for x in (low, high)):
            raise ValueError
        if not 0 <= int(low) < int(high) <= 255:
            raise ValueError
        point.update(min=int(low), max=int(high))
    elif low or high:
        raise ValueError
    return key, point


def _native(header, rows, mode):
    fields = set(header)
    if (
        len(fields) != len(header)
        or not _REQUIRED <= fields
        or fields - _REQUIRED - {"min", "max"}
    ):
        raise ValueError
    for row in rows:
        if not row:
            continue
        data = dict(zip(header, row, strict=True))
        yield _point(
            data["signal"].lower(),
            data["name"],
            data["type"].lower(),
            mode,
            data.get("min", ""),
            data.get("max", ""),
        )


def _report(rows):
    """Read explicit TPDesign-style tables. Unrecognized rows confer no access."""
    header = None
    for row in rows:
        fields = [cell.lower() for cell in row]
        label = next((key for key in _LABELS if key in fields), None)
        if any(key.endswith((" port", " code")) for key in fields):
            header = None
            if (
                not label
                or len(set(fields)) != len(fields)
                or any(SENSITIVE.search(key) for key in fields)
            ):
                continue
            pairs = [
                (kind, role)
                for kind, role in (("channel", "button"), ("level", "value"))
                if f"{kind} port" in fields and f"{kind} code" in fields
            ]
            if pairs:
                header = fields
                name_field = label
            continue
        # A new report table may have exactly as many fields as the old one.
        if (
            not header
            or len(row) != len(header)
            or not any(cell.isdecimal() for cell in fields)
        ):
            header = None
            continue
        data = dict(zip(header, row, strict=True))
        if any(
            SENSITIVE.search(value)
            or (value and ("command" in key or "string output" in key))
            for key, value in data.items()
        ):
            yield None
            continue
        found = False
        for kind, role in pairs:
            port, code = data[f"{kind} port"], data[f"{kind} code"]
            if code.lower() in ("", "none", "0"):
                continue
            found = True
            if not port.isdecimal() or not code.isdecimal():
                yield None
                continue
            try:
                yield _point(f"{kind} {port} {code}", data[name_field], role, AMX)
            except ValueError:
                yield None
        if not found:
            yield None


def _rows(raw):
    reader = csv.reader(StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    for row in reader:
        if len(row) > 256:
            raise ValueError
        yield [cell.strip(" ") for cell in row]


def parse_csv(raw: bytes, mode: str) -> tuple[dict[str, dict], int]:
    """Return preview candidates and the number of discarded candidate records.

    Exact duplicates count once. Conflicting definitions suppress the entire
    signal, including later repeats. Malformed native files fail as a whole.
    """
    if mode not in (AMX, DYNET) or not 0 < len(raw) <= MAX_BYTES or b"\0" in raw:
        raise ValueError("invalid_profile")
    try:
        rows = _rows(raw)
        first = next(row for row in rows if any(row))
        header = [cell.lower() for cell in first]
        if "signal" in header:
            candidates = _native(header, rows, mode)
        elif mode == AMX:
            candidates = _report(chain([first], rows))
        else:
            raise ValueError
        seen: dict[str, dict | None] = {}
        total = 0
        for candidate in candidates:
            total += 1
            if candidate is None:
                continue
            key, point = candidate
            if key not in seen:
                seen[key] = point
                if len(seen) > MAX_POINTS:
                    raise ValueError
            elif seen[key] != point:
                seen[key] = None
        points = {key: point for key, point in seen.items() if point is not None}
        if not points:
            raise ValueError
        return points, total - len(points)
    except (ValueError, csv.Error, StopIteration):
        # Never surface a name, an unknown column or a raw row in flow errors.
        raise ValueError("invalid_profile") from None
