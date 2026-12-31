"""Local AMX and DyNet."""

from homeassistant.const import Platform
from homeassistant.helpers import entity_registry as er

from .const import AMX, DOMAIN, DYNET, PLATFORMS
from .hub import Hub

PLATFORM_NAMES = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.LIGHT,
]


def _clean(hass, entry, hub):
    registry = er.async_get(hass)
    keep = {f"{entry.entry_id}_{key}_{v['type']}" for key, v in hub.points.items()} | {
        f"{entry.entry_id}_status",
        f"{entry.entry_id}_last",
    }
    for row in er.async_entries_for_config_entry(registry, entry.entry_id):
        if row.platform == DOMAIN and row.unique_id not in keep:
            registry.async_remove(row.entity_id)


async def _updated(hass, entry):
    hub = entry.runtime_data
    if hub.panel_id != entry.options.get("panel", 0):
        await hass.config_entries.async_reload(entry.entry_id)
        return
    before = hub.points
    hub.points = dict(entry.options.get("points", {}))
    hub.generation += 1
    for task in list(hub.readbacks.values()):
        task.cancel()
    _clean(hass, entry, hub)
    for key, item in hub.points.items():
        role = item["type"]
        if before.get(key, {}).get("type") != role:
            factory, add = hub.builders[PLATFORMS[role]]
            add([factory(hub, key, role, item["name"])])
    hub.notify()


async def async_setup_entry(hass, entry):
    hub = entry.runtime_data = Hub(hass, entry)
    _clean(hass, entry, hub)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORM_NAMES)
    if hub.mode in (AMX, DYNET):
        entry.async_on_unload(entry.add_update_listener(_updated))
    hub.start()
    return True


async def async_unload_entry(hass, entry):
    if await hass.config_entries.async_unload_platforms(entry, PLATFORM_NAMES):
        await entry.runtime_data.stop()
        return True
    return False


async def async_remove_entry(hass, entry):
    hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
