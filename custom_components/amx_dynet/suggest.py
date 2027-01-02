"""Suggest disabled AMX device profiles from unambiguous, named point groups."""

import re

from .const import AMX, normalize
from .devices import FEEDBACK, validate_device

_SUFFIXES = {
    "on": ("on", "power on", "הדלקה", "הפעלה"),
    "off": ("off", "power off", "כיבוי"),
    "state": ("state", "status", "feedback", "חיווי", "מצב"),
    "open": ("open", "פתיחה"),
    "close": ("close", "סגירה"),
    "stop": ("stop", "עצירה"),
    "closed": ("closed", "closed feedback", "סגור", "חיווי סגור"),
    "cool": ("cool", "קירור"),
    "heat": ("heat", "חימום"),
    "heating": ("heating", "heating feedback", "חיווי חימום"),
    "current": (
        "temp",
        "temperature",
        "current temp",
        "current temperature",
        "טמפרטורה",
        "טמפרטורה נוכחית",
        "טמפרטורת חדר",
    ),
    "target": (
        "target",
        "setpoint",
        "target temp",
        "target temperature",
        "יעד",
        "טמפרטורת יעד",
    ),
    "play": ("play", "ניגון", "נגינה"),
    "pause": ("pause", "השהיה"),
    "volume_up": ("volume up", "הגברת עוצמה", "הגברה"),
    "volume_down": ("volume down", "הנמכת עוצמה", "הנמכה"),
}
_SLOTS = {suffix: slot for slot, names in _SUFFIXES.items() for suffix in names}
_KINDS = {
    "light": {
        "light",
        "lights",
        "lighting",
        "lamp",
        "lamps",
        "תאורה",
        "תאורת",
        "אור",
        "מנורה",
        "מנורות",
    },
    "fan": {"fan", "מאוורר"},
    "climate": {"ac", "hvac", "מזגן", "מיזוג"},
    "cover": {"blind", "blinds", "shade", "shutter", "cover", "תריס", "וילון"},
    "media_player": {
        "tv",
        "television",
        "media",
        "player",
        "טלוויזיה",
        "טלויזיה",
        "מדיה",
    },
}


def _parts(point):
    """Prefer the longest exact suffix, so 'target temperature' is one field."""
    name = " ".join(point["name"].split())
    room = point.get("room", "").strip()
    if " · " in name:
        prefix, name = name.split(" · ", 1)
        room = room or prefix
    words = name.split()
    for length in (2, 1):
        slot = _SLOTS.get(" ".join(words[-length:]).casefold())
        if slot and len(words) > length:
            return room, " ".join(words[:-length]), slot
    return None


def _kind(name, links):
    words = set(re.findall(r"\w+", name.casefold()))
    hints = {kind for kind, markers in _KINDS.items() if words & markers}
    if links.keys() & {"open", "close", "closed"}:
        hints.add("cover")
    if links.keys() & {"cool", "current", "target", "heat"}:
        hints.add("climate")
    if links.keys() & {"play", "pause", "volume_up", "volume_down"}:
        hints.add("media_player")
    if not hints or (hints == {"climate"} and links.keys() <= {"on", "off", "state"}):
        # A power-only AC pair cannot establish which HVAC mode it selects.
        return "switch"
    return next(iter(hints)) if len(hints) == 1 else None


def suggest_devices(points: dict, devices: dict) -> list[dict]:
    """Group exact room/name matches without promoting any point to a write."""
    used = {
        signal
        for device in devices.values()
        for slot, signal in device["links"].items()
        if slot not in FEEDBACK
    }
    blocked = {
        (device["room"].casefold(), device["name"].casefold())
        for device in devices.values()
    }
    groups = {}
    for key, point in points.items():
        parts = _parts(point)
        if not parts:
            continue
        room, name, slot = parts
        identity = (room.casefold(), name.casefold())
        group = groups.setdefault(identity, {"name": name, "room": room, "links": {}})
        try:
            canonical = normalize(key, AMX)
        except ValueError:
            canonical = None
        if canonical != key or key in used or slot in group["links"]:
            blocked.add(identity)
        group["links"][slot] = key

    results = []
    for identity in sorted(groups.keys() - blocked):
        group = groups[identity]
        kind = _kind(group["name"], group["links"])
        profile = {**group, "kind": kind, "enabled": False}
        try:
            # Validates every required slot, optional pair and command role,
            # including any read-only proposal awaiting the user's approval.
            validate_device(profile, points)
        except ValueError:
            continue
        results.append(profile)
    return results
