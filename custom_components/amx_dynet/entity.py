"""Shared HA entities and stable mapping IDs."""

from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import DeviceInfo, Entity

from .const import DEMO, DOMAIN, PLATFORMS, roles


def mapped(hub, platform, cls, add):
    hub.builders[platform] = (cls, add)
    return [
        cls(hub, key, role, info["name"])
        for key, info in hub.points.items()
        for role in roles(key, info)
        if PLATFORMS[role] == platform
    ]


class Local(Entity):
    _attr_should_poll = False

    def __init__(self, hub, key, role, name):
        self.hub = hub
        self._attr_extra_state_attributes = {}
        if hub.mode == DEMO:
            self._attr_extra_state_attributes = {"mode": DEMO}
        self.key = key
        self.role = role
        platform = PLATFORMS.get(role, "sensor")
        self._attr_unique_id = f"{hub.entry.entry_id}_{key}" + (
            f"_{role}" if role in PLATFORMS else ""
        )
        self.entity_id = f"{platform}.amx_dynet_{hub.mode}_{key.replace(' ', '_')}"
        if role in PLATFORMS:
            self._attr_name = name
        else:
            self._attr_has_entity_name = True
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, hub.entry.entry_id)}, name=hub.entry.title
        )

    @property
    def extra_state_attributes(self):
        if self.role not in PLATFORMS:
            return self._attr_extra_state_attributes
        point = self.hub.points.get(self.key, {})
        return {
            **(self._attr_extra_state_attributes or {}),
            "amx_room": point.get("room", ""),
            "amx_linked": self.key in self.hub.linked,
        }

    @property
    def name(self):
        if self.role in PLATFORMS:
            return self.hub.points.get(self.key, {}).get("name", self._attr_name)
        return super().name

    async def async_added_to_hass(self):
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, self.hub.signal, self.async_write_ha_state
            )
        )

        key = self.key if self.role in PLATFORMS else "monitor"
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, f"{self.hub.signal}_{key}", self.async_write_ha_state
            )
        )

    @property
    def available(self):
        return self.hub.status == "ready"
