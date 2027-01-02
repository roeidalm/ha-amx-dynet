"""Approved AMX mappings composed into Home Assistant controls."""

REQUIRED = {
    "switch": ("on", "off"),
    "light": ("on", "off"),
    "fan": ("on", "off"),
    "cover": ("open", "close", "stop"),
    "climate": ("cool", "off"),
    "media_player": ("on", "off"),
}
OPTIONAL = {
    "switch": ("state",),
    "light": ("state",),
    "fan": ("state",),
    "cover": ("closed",),
    "climate": ("state", "current", "target", "heat", "heating"),
    "media_player": ("state",),
}
PAIRS = {
    "media_player": (("play", "pause"), ("volume_up", "volume_down")),
}
INDICATORS = {"state", "closed", "heating"}
FEEDBACK = INDICATORS | {"current"}


def compatible(slot, key, point, *, active=False):
    role = point["type"]
    if slot in INDICATORS:
        return key.startswith("channel ") and role in ("indicator", "button")
    if slot == "current":
        return key.startswith("level ") and role in ("temp", "temp10")
    if not active:
        point = point.get("proposal", point)
        role = point["type"]
    if slot == "target":
        low, high = point.get("min"), point.get("max")
        return (
            role == "number"
            and key.startswith("level ")
            and type(low) is int
            and type(high) is int
            and 0 <= low < high <= 255
        )
    return role == "button" and key.startswith("channel ")


def validate_device(device, points):
    """Validate the entire mapping, including planned controls and optional pairs."""
    if not isinstance(device, dict) or set(device) != {
        "kind",
        "name",
        "room",
        "enabled",
        "links",
    }:
        raise ValueError
    kind, links = device["kind"], device["links"]
    for field, size in (("name", 75), ("room", 50)):
        value = device[field]
        if (
            not isinstance(value, str)
            or value.strip() != value
            or not value.isprintable()
            or len(value) > size
        ):
            raise ValueError
    if not device["name"] or type(device["enabled"]) is not bool:
        raise ValueError
    if not isinstance(kind, str) or kind not in REQUIRED or not isinstance(links, dict):
        raise ValueError
    expected = set(REQUIRED[kind]) | (links.keys() & OPTIONAL[kind])
    for pair in PAIRS.get(kind, ()):
        if set(pair) & links.keys():
            expected.update(pair)
    if set(links) != expected:
        raise ValueError
    commands = set()
    for slot, key in links.items():
        if (
            not isinstance(key, str)
            or key not in points
            or not compatible(slot, key, points[key])
        ):
            raise ValueError
        if slot not in FEEDBACK:
            if key in commands:
                raise ValueError
            commands.add(key)
    if "heating" in links and (
        "heat" not in links
        or "state" not in links
        or links["state"] == links["heating"]
    ):
        raise ValueError
    if "target" in links and links.get("current") == links["target"]:
        raise ValueError


def authorized(device, points):
    """A device cannot grant new rights to any of its component signals."""
    return all(
        key in points and compatible(slot, key, points[key], active=True)
        for slot, key in device["links"].items()
    )
