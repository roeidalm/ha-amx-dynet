"""Only mapped momentary actions."""

from homeassistant.components.button import ButtonEntity

from .entity import Local, mapped


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(mapped(entry.runtime_data, "button", Action, async_add_entities))


class Action(Local, ButtonEntity):
    _attr_icon = "mdi:gesture-tap-button"

    async def async_press(self):
        await self.hub.control(self.key)
