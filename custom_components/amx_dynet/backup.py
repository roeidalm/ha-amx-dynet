"""Versioned, transport-specific logical mappings without connection settings.

The file carries proposals, not authorization. Both export and restore reduce
writable points to proposals and validate device links with control disabled.
"""

from collections.abc import Mapping
import json
import re

from .const import AMX, DOMAIN, DYNET, READ_AS, TYPES, WRITES, normalize, readonly
from .devices import validate_device
from .pages import SENSITIVE
from .profile import MAX_BYTES, MAX_POINTS

MAX_DEVICES = 128
VERSION = 1
_FIELDS = {"format", "version", "mode", "points", "devices"}
_DEVICE_FIELDS = {"kind", "name", "room", "links"}
_ADDRESS = re.compile(r"://|(?:[0-9]{1,3}\.){3}[0-9]{1,3}|(?:[0-9a-fA-F]{0,4}:){2,}")


def _object(pairs):
    """Reject duplicate names at every depth, including escaped JSON keys."""
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def _label(value, *, room=False):
    if (
        not isinstance(value, str)
        or len(value) > (50 if room else 75)
        or not (room or value.strip())
        or not value.isprintable()
        or SENSITIVE.search(value)
        or _ADDRESS.search(value)
    ):
        raise ValueError


def _role(kind, fields):
    if not isinstance(fields, Mapping) or fields.get("type") not in TYPES[kind]:
        raise ValueError
    if fields["type"] == "number":
        low, high = fields.get("min"), fields.get("max")
        if (
            set(fields) != {"type", "min", "max"}
            or type(low) is not int
            or type(high) is not int
            or not 0 <= low < high <= 255
        ):
            raise ValueError
    elif set(fields) != {"type"}:
        raise ValueError


def _point(key, item, mode):
    if (
        not isinstance(key, str)
        or len(key) > 32
        or normalize(key, mode) != key
        or not isinstance(item, Mapping)
    ):
        raise ValueError
    _label(item.get("name"))
    _label(item.get("room", ""), room=True)
    kind = key.split()[0]
    metadata = {"name", "room", "proposal"}
    _role(kind, {k: v for k, v in item.items() if k not in metadata})
    point = readonly(key, dict(item))
    if "proposal" in item:
        proposal = item["proposal"]
        _role(kind, proposal)
        if item["type"] != READ_AS[kind] or proposal["type"] not in WRITES:
            raise ValueError
        point["proposal"] = dict(proposal)
    if "room" in item:
        point["room"] = item["room"]
    return point


def _mappings(mode, points, devices, *, exporting):
    if (
        mode not in (AMX, DYNET)
        or not isinstance(points, Mapping)
        or len(points) > MAX_POINTS
        or not isinstance(devices, Mapping)
        or len(devices) > MAX_DEVICES
        or (mode != AMX and devices)
    ):
        raise ValueError
    restored = {key: _point(key, item, mode) for key, item in points.items()}
    profiles = {}
    fields = _DEVICE_FIELDS | {"enabled"} if exporting else _DEVICE_FIELDS
    for uid, item in devices.items():
        if (
            not isinstance(uid, str)
            or not re.fullmatch(r"[a-f0-9]{12}", uid)
            or not isinstance(item, Mapping)
            or set(item) != fields
            or (exporting and type(item["enabled"]) is not bool)
            or not isinstance(item["kind"], str)
            or not isinstance(item["links"], Mapping)
            or any(
                not isinstance(slot, str)
                or not isinstance(signal, str)
                or signal not in restored
                for slot, signal in item["links"].items()
            )
        ):
            raise ValueError
        _label(item["name"])
        _label(item["room"], room=True)
        device = {**item, "links": dict(item["links"]), "enabled": False}
        validate_device(device, restored)
        if exporting:
            del device["enabled"]
        profiles[uid] = device
    return restored, profiles


def dump_backup(mode: str, points: dict, devices: dict) -> bytes:
    """Serialize only validated logical records, with stable ordering."""
    try:
        points, devices = _mappings(mode, points, devices, exporting=True)
        data = {
            "format": DOMAIN,
            "version": VERSION,
            "mode": mode,
            "points": points,
            "devices": devices,
        }
        raw = (
            json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
        ).encode()
        if len(raw) > MAX_BYTES:
            raise ValueError
        return raw
    except ValueError:
        raise ValueError("invalid_backup") from None


def parse_backup(raw: bytes, mode: str) -> tuple[dict, dict]:
    """Validate a complete backup for the chosen transport before returning it."""
    try:
        if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_BYTES:
            raise ValueError
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_object)
        if (
            not isinstance(data, dict)
            or set(data) != _FIELDS
            or data["format"] != DOMAIN
            or type(data["version"]) is not int
            or data["version"] != VERSION
            or data["mode"] != mode
        ):
            raise ValueError
        return _mappings(mode, data["points"], data["devices"], exporting=False)
    except (ValueError, RecursionError):
        raise ValueError("invalid_backup") from None
