"""Dimmers with explicitly validated 0..255 scale."""

from homeassistant.components.light import ATTR_BRIGHTNESS, ColorMode, LightEntity
from homeassistant.exceptions import ServiceValidationError

from .entity import Local, mapped


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(mapped(entry.runtime_data, "light", Dimmer, async_add_entities))


class Dimmer(Local, LightEntity):
    _attr_color_mode = ColorMode.BRIGHTNESS
    _attr_supported_color_modes = {ColorMode.BRIGHTNESS}

    @property
    def brightness(self):
        v = self.hub.values.get(self.key)
        if type(v) is int and 0 <= v <= 255:
            return v
        return None

    @property
    def assumed_state(self):
        return self.key not in self.hub.confirmed

    @property
    def is_on(self):
        return None if self.brightness is None else self.brightness > 0

    async def async_toggle(self, **kwargs):
        if self.is_on is None or self.assumed_state:
            raise ServiceValidationError(
                "Wait for confirmed brightness or choose turn on or turn off"
            )
        await super().async_toggle(**kwargs)

    async def async_turn_on(self, **kwargs):
        await self.hub.control(self.key, kwargs.get(ATTR_BRIGHTNESS, 255))

    async def async_turn_off(self, **kwargs):
        await self.hub.control(self.key, 0)
