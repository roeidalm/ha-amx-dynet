"""Shared identity, observations and action routing for composed entities."""

from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import DeviceInfo, Entity

from .const import DEMO, DOMAIN


def setup_devices(hub, kind, cls, add):
    """Register a factory for later edits as well as the initial entries."""
    hub.device_builders[kind] = (cls, add)
    add([cls(hub, uid) for uid, item in hub.devices.items() if item["kind"] == kind])


class Appliance(Entity):
    """A group of controller signals with one stable HA identity."""

    _attr_should_poll = False

    def __init__(self, hub, uid):
        self.hub = hub
        self.uid = uid
        device = hub.devices[uid]
        self._attr_name = device["name"]
        self._attr_unique_id = f"{hub.entry.entry_id}_device_{uid}"
        self.entity_id = f"{device['kind']}.amx_dynet_{hub.mode}_{uid}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, hub.entry.entry_id)}, name=hub.entry.title
        )

    @property
    def device(self):
        return self.hub.devices.get(self.uid, {})

    @property
    def links(self):
        return self.device.get("links", {})

    @property
    def name(self):
        return self.device.get("name", self._attr_name)

    @property
    def extra_state_attributes(self):
        attrs = {"amx_device": True, "amx_room": self.device.get("room", "")}
        if self.hub.mode == DEMO:
            attrs["mode"] = DEMO
        return attrs

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        for signal in (self.hub.signal, f"{self.hub.signal}_monitor"):
            self.async_on_remove(
                async_dispatcher_connect(self.hass, signal, self.async_write_ha_state)
            )

    @property
    def available(self):
        return self.hub.device_ready(self.uid)

    def feedback(self, slot):
        return self.hub.values.get(self.links.get(slot))

    def indicator(self, slot):
        value = self.feedback(slot)
        return value if type(value) is bool else None

    async def command(self, slot, value=None):
        if slot not in self.links:
            raise ServiceValidationError("This command is not mapped")
        await self.hub.device_control(self.uid, slot, value)

    async def async_toggle(self, **kwargs):
        if self.hub.webconsole:
            await self.hub.web_refresh(self.links.get("state"))
        # Several HA platforms default to an action when feedback is missing.
        if self.state is None:
            raise ServiceValidationError("Wait for state feedback before toggling")
        await super().async_toggle(**kwargs)


class PowerControl(Appliance):
    """Separate on and off buttons and an independent power indicator."""

    @property
    def is_on(self):
        return self.indicator("state")

    async def async_turn_on(self, **kwargs):
        await self.command("on")

    async def async_turn_off(self, **kwargs):
        await self.command("off")
