"""An integer level with a project-specific, verified working range."""

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.exceptions import HomeAssistantError

from .entity import Local, mapped


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(mapped(entry.runtime_data, "number", Level, async_add_entities))


class Level(Local, NumberEntity):
    _attr_mode = NumberMode.BOX
    _attr_native_step = 1

    @property
    def native_min_value(self):
        return self.hub.points.get(self.key, {}).get("min", 0)

    @property
    def native_max_value(self):
        return self.hub.points.get(self.key, {}).get("max", 255)

    @property
    def native_value(self):
        value = self.hub.values.get(self.key)
        if (
            type(value) is int
            and self.native_min_value <= value <= self.native_max_value
        ):
            return value
        return None

    async def async_set_native_value(self, value):
        if not float(value).is_integer():
            raise HomeAssistantError("Expected a whole number")
        await self.hub.control(self.key, int(value), role="number")
