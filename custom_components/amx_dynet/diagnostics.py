"""Allowlisted diagnostics. No addresses, project text, IDs or frame bodies."""


async def async_get_config_entry_diagnostics(hass, entry):
    hub = entry.runtime_data
    return {
        "mode": hub.mode,
        "status": hub.status,
        "panel_configured": bool(hub.panel_id),
        "mapped": len(hub.points),
        "received_message_counts": dict(hub.received),
        "observed": dict(hub.seen),
        "last": hub.last,
        "capabilities_sent": hub.capabilities_sent,
    }
