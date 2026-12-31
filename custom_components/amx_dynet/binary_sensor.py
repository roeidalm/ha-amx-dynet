"""Observed panel feedback, independent from button presses."""

from homeassistant.components.binary_sensor import BinarySensorEntity

from .entity import Local, mapped


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(
        mapped(entry.runtime_data, "binary_sensor", Indicator, async_add_entities)
    )


class Indicator(Local, BinarySensorEntity):
    @property
    def is_on(self):
        return self.hub.values.get(self.key)
