"""Offline preparation, inventory and local imports for the HA options flow."""

from dataclasses import dataclass

from homeassistant.components.file_upload import process_uploaded_file

from .const import AMX, READ_AS, WRITES, readonly
from .netlinx import panel_inventory
from .pages import parse_pages
from .profile import MAX_BYTES, MAX_POINTS, parse_csv


@dataclass
class Source:
    panels: dict
    skipped: int


def load_file(hass, upload, mode):
    """Parse on the executor and dispose of the upload before presenting the review."""
    with process_uploaded_file(hass, upload) as path:
        with path.open("rb") as stream:
            data = stream.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ValueError
        ext = path.suffix.lower()
        if mode == AMX and ext in (".axs", ".axi"):
            return Source(*panel_inventory(data))
        if ext == ".csv":
            return parse_csv(data, mode)
        if mode == AMX and ext in (".xml", ".xma", ".zip"):
            return parse_pages(data)
        raise ValueError


def merge(points, incoming):
    """Never overwrite an existing name, action or range on import."""
    candidates = {
        key: readonly(key, v) for key, v in incoming.items() if key not in points
    }
    if len(points) + len(candidates) > MAX_POINTS:
        raise ValueError
    return candidates


def observations(seen, points):
    return {
        k: {"name": k, "type": READ_AS[k.split()[0]]} for k in seen if k not in points
    }


def label(key, item):
    role = item.get("proposal", item)
    limits = f" {role['min']}–{role['max']}" if role["type"] == "number" else ""
    return f"{item['name']} · {key} · {role['type']}{limits}"


def coverage(points, seen):
    return {
        "mapped": len(points),
        "unmapped": len(seen.keys() - points.keys()),
        "unseen": len(points.keys() - seen.keys()),
        "enabled": sum(v["type"] in WRITES for v in points.values()),
        "pending": sum("proposal" in v for v in points.values()),
    }
