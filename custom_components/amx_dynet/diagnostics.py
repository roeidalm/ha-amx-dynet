"""Allowlisted diagnostics. No addresses, project text, IDs or frame bodies."""

from .batch import coverage


async def async_get_config_entry_diagnostics(hass, entry):
    hub = entry.runtime_data
    return {
        "mode": hub.mode,
        "status": hub.status,
        "webconsole": hub.webconsole,
        "panel_configured": bool(hub.panel_id),
        "mapped": len(hub.points),
        "coverage": coverage(hub.points, hub.seen),
        "outside_recent_window": sorted(hub.points.keys() - hub.seen.keys()),
        "pending_review": sorted(k for k, v in hub.points.items() if "proposal" in v),
        "unmapped_signals": sorted(hub.seen.keys() - hub.points.keys()),
        "received_message_counts": dict(hub.received),
        "observed": dict(hub.seen),
        "unhandled_icsp_counts": dict(hub.unsupported),
        "device_count": len(hub.devices),
        "planned_devices": sum(not d["enabled"] for d in hub.devices.values()),
        "last": hub.last,
        "capabilities_sent": hub.capabilities_sent,
    }
