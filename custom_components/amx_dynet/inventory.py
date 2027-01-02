"""Reduce authorized observations to proposals without granting control."""

from collections.abc import Mapping
from dataclasses import dataclass, field

from .const import AMX, DYNET, READ_AS, normalize, readonly
from .profile import MAX_POINTS
from .review import validate_label


@dataclass
class Inventory:
    """Rows retain first-seen order and identify ambiguous feedback bursts."""

    rows: dict = field(default_factory=dict)
    count: int = 0

    def add(self, keys):
        self.count += 1
        for key in keys:
            row = self.rows.setdefault(
                key, {"key": key, "first": self.count, "hits": 0, "mixed": False}
            )
            row["hits"] += 1
            row["mixed"] |= len(keys) > 1


def from_feedback(groups):
    result = Inventory()
    for keys in groups:
        result.add(keys)
    return {"live": result}


def from_studio(events):
    """Never coalesce different panels or different NetLinx systems."""
    result = {}
    for device, system, key in events:
        origin = f"{device}:{system}"
        if origin not in result:
            if len(result) >= 128:
                raise ValueError
            result[origin] = Inventory()
        result[origin].add([key])
    if not result:
        raise ValueError
    return result


def role(source, key):
    if source == "studio" and key.startswith("channel "):
        return "button"
    return READ_AS[key.split()[0]]


def offer_button(source, key, item):
    """Only an explicit input push can add a locked proposal to an existing indicator."""
    if (
        source != "studio"
        or not isinstance(key, str)
        or not key.startswith("channel ")
        or not isinstance(item, Mapping)
        or item.get("type") != "indicator"
        or "proposal" in item
    ):
        return False
    try:
        return normalize(key, AMX) == key
    except ValueError:
        return False


def mappings(inventory, names, source, mode, points, *, offers=()):
    """Stage new points and explicitly selected proposals without mutating input."""
    if (
        mode not in (AMX, DYNET)
        or source not in ("live", "studio")
        or (source == "studio" and mode != AMX)
        or not isinstance(names, dict)
        or not isinstance(offers, (list, tuple))
        or not (names or offers)
        or len(offers) > len(points)
        or len(points) + len(names) > MAX_POINTS
    ):
        raise ValueError
    result = dict(points)
    for key in offers:
        # A second reference to the same key already has a proposal and fails.
        if (
            not isinstance(key, str)
            or key not in inventory.rows
            or not offer_button(source, key, result.get(key))
        ):
            raise ValueError
        result[key] = {**result[key], "proposal": {"type": "button"}}
    for key, value in names.items():
        if key not in inventory.rows or key in points or normalize(key, mode) != key:
            raise ValueError
        name = validate_label(value)
        if len(name) > 75:
            raise ValueError
        result[key] = readonly(key, {"type": role(source, key), "name": name})
    return result
