"""Fans with power control and independent feedback."""

from homeassistant.components.fan import FanEntity, FanEntityFeature
from homeassistant.exceptions import ServiceValidationError

from .appliance import PowerControl, setup_devices


async def async_setup_entry(hass, entry, async_add_entities):
    setup_devices(entry.runtime_data, "fan", LocalFan, async_add_entities)


class LocalFan(PowerControl, FanEntity):
    _attr_supported_features = FanEntityFeature.TURN_ON | FanEntityFeature.TURN_OFF

    async def async_turn_on(self, percentage=None, preset_mode=None, **kwargs):
        if percentage is not None or preset_mode is not None:
            raise ServiceValidationError("Only fan power control is mapped")
        await super().async_turn_on(**kwargs)
