"""An admin-only comparison panel. This API never sends a controller command."""

import asyncio
from pathlib import Path

from homeassistant.components import websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
import voluptuous as vol

from . import review
from .learn_api import learn
from .const import AMX, DEMO, DOMAIN, DYNET, PLATFORMS, READ_AS, normalize

PATH = "amx-dynet"
PANEL = "amx-dynet-review"
MODULE = "/amx_dynet_panel/overview.js"
KEY = f"{DOMAIN}_panel"


def _snapshot(hass, entry):
    hub = entry.runtime_data
    notes = entry.options.get("review", {})
    items = review.targets(hub.points, hub.devices)
    registry = er.async_get(hass)
    lines = []
    for key, item in items.items():
        scope = review.mode_for(item)
        if key.startswith("@"):
            domain = item["kind"]
            unique = f"{entry.entry_id}_device_{key[1:]}"
            signals = list(item["links"].values())
        else:
            domain = PLATFORMS[item["type"]]
            unique = f"{entry.entry_id}_{key}_{item['type']}"
            signals = [key]
        entity = registry.async_get_entity_id(domain, DOMAIN, unique)
        state = hass.states.get(entity) if entity else None
        can_verify = bool(
            state
            and state.state != "unavailable"
            and hub.status == "ready"
            and (scope == "control" or (scope == "feedback" and key in hub.confirmed))
        )
        lines.append(
            {
                "key": key,
                "kind": item.get("kind") or item.get("proposal", item)["type"],
                "name": item["name"],
                "room": item.get("room", ""),
                "scope": scope,
                "signals": signals,
                "entity": entity,
                "can_verify": can_verify,
                "seen": sum(hub.seen.get(k, 0) for k in signals),
                "mark": notes.get("marks", {}).get(key, "pending"),
            }
        )
    for signal in reversed(hub.seen):
        if signal not in hub.points:
            lines.append(
                {
                    "key": signal,
                    "kind": signal.split()[0],
                    "name": signal,
                    "room": "",
                    "scope": "observed",
                    "seen": hub.seen[signal],
                    "signals": [signal],
                    "mark": "pending",
                    "can_verify": False,
                    "entity": None,
                }
            )
    return {
        "entry_id": entry.entry_id,
        "revision": entry.modified_at.isoformat(),
        "mode": hub.mode,
        "webconsole": hub.webconsole,
        "origin": f"{entry.data['device']}:{entry.data['system']}"
        if hub.webconsole
        else None,
        "status": hub.status,
        "rows": lines,
        "expected": review.matching(
            notes.get("labels", []), items, notes.get("links", {})
        ),
        "unhandled": sum(hub.unsupported.values()),
    }


def _edit(hass, entry, change, snap):
    hub = entry.runtime_data
    slots = review.targets(hub.points, hub.devices)
    if change.get("action") == "adopt":
        key = change.get("key")
        if (
            hub.mode not in (AMX, DYNET)
            or not isinstance(key, str)
            or key not in hub.seen
            or key in slots
            or len(hub.points) >= 512
            or normalize(key, hub.mode) != key
        ):
            raise ValueError
        title = review.validate_label(change.get("name"))
        if len(title) > 75:
            raise ValueError
        data = {
            "points": {
                **hub.points,
                key: {"type": READ_AS[key.split()[0]], "name": title},
            }
        }
    else:
        approved = {row["key"] for row in snap["rows"] if row["can_verify"]}
        data = {
            "review": review.changed(
                entry.options.get("review", {}), change, slots, approved
            )
        }
    hass.config_entries.async_update_entry(entry, options={**entry.options, **data})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/review",
        vol.Optional("entry_id"): str,
        vol.Optional("revision"): str,
        vol.Optional("edit"): dict,
    }
)
@websocket_api.require_admin
@callback
def overview(hass, connection, msg):
    entries = [
        e
        for e in hass.config_entries.async_entries(DOMAIN)
        if e.state.name == "LOADED" and getattr(e, "runtime_data", None)
    ]
    entry = next((e for e in entries if e.entry_id == msg.get("entry_id")), None)
    if "edit" in msg:
        if (
            not entry
            or msg.get("revision") != entry.modified_at.isoformat()
            or (
                entry.runtime_data.mode != DEMO
                and (
                    entry.runtime_data.points != entry.options.get("points", {})
                    or entry.runtime_data.devices != entry.options.get("devices", {})
                )
            )
        ):
            connection.send_error(
                msg["id"], "stale", "Refresh the selected connection."
            )
            return
        try:
            _edit(hass, entry, msg["edit"], _snapshot(hass, entry))
        except (ValueError, TypeError):
            connection.send_error(msg["id"], "invalid", "Check the requested change.")
            return
        connection.send_result(msg["id"], {"saved": True})
        return
    if entry is None and entries:
        entry = entries[0]
    choices = [{"id": e.entry_id, "title": e.title} for e in entries]
    connection.send_result(
        msg["id"],
        {"entries": choices, "current": _snapshot(hass, entry) if entry else None},
    )


async def async_attach(hass, entry):
    if not hass.http or "frontend" not in hass.config.components:
        return
    from homeassistant.components import frontend, panel_custom

    shared = hass.data.setdefault(KEY, {"lock": asyncio.Lock(), "entries": set()})
    async with shared["lock"]:
        if not shared.get("registered"):
            await hass.http.async_register_static_paths(
                [
                    StaticPathConfig(
                        MODULE, str(Path(__file__).with_name("panel.js")), False
                    ),
                    StaticPathConfig(
                        "/amx_dynet_panel/walk.js",
                        str(Path(__file__).with_name("walk.js")),
                        False,
                    ),
                ]
            )
            websocket_api.async_register_command(hass, overview)
            websocket_api.async_register_command(hass, learn)
            shared["registered"] = True
        if not shared["entries"]:
            if frontend.async_panel_exists(hass, PATH):
                return
            await panel_custom.async_register_panel(
                hass,
                PATH,
                PANEL,
                sidebar_title="AMX & DyNet",
                sidebar_icon="mdi:home-switch",
                module_url=MODULE + "?v=0.9.0",
                require_admin=True,
            )
        shared["entries"].add(entry.entry_id)


def detach(hass, entry):
    shared = hass.data.get(KEY)
    if not shared or entry.entry_id not in shared["entries"]:
        return
    shared["entries"].remove(entry.entry_id)
    if not shared["entries"]:
        from homeassistant.components import frontend

        frontend.async_remove_panel(hass, PATH)
