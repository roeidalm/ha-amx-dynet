"""AMX air conditioning with optional measured and target temperatures."""

from homeassistant.components.climate import (
    ATTR_HVAC_MODE,
    ClimateEntity,
    ClimateEntityFeature,
    HVACMode,
)
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.exceptions import ServiceValidationError

from .appliance import Appliance, setup_devices


async def async_setup_entry(hass, entry, async_add_entities):
    setup_devices(entry.runtime_data, "climate", LocalClimate, async_add_entities)


class LocalClimate(Appliance, ClimateEntity):
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS

    @property
    def target_temperature_step(self):
        return 1 if "target" in self.links else None

    @property
    def hvac_modes(self):
        modes = [HVACMode.OFF, HVACMode.COOL]
        if "heat" in self.links:
            modes.append(HVACMode.HEAT)
        return modes

    @property
    def supported_features(self):
        features = ClimateEntityFeature.TURN_OFF
        if "target" in self.links:
            features |= ClimateEntityFeature.TARGET_TEMPERATURE
        # No generic power-on command can choose between heat and cool.
        if "heat" not in self.links:
            features |= ClimateEntityFeature.TURN_ON
        return features

    @property
    def hvac_mode(self):
        if (power := self.indicator("state")) is None:
            return None
        if not power:
            return HVACMode.OFF
        if "heat" in self.links:
            if (heating := self.indicator("heating")) is None:
                return None
            return HVACMode.HEAT if heating else HVACMode.COOL
        return HVACMode.COOL

    @property
    def _target(self):
        point = self.hub.points.get(self.links.get("target"), {})
        return point.get("proposal", point)

    @property
    def min_temp(self):
        return self._target.get("min", super().min_temp)

    @property
    def max_temp(self):
        return self._target.get("max", super().max_temp)

    @property
    def native_current_temperature(self):
        value = self.feedback("current")
        if type(value) is not int:
            return None
        point = self.hub.points.get(self.links.get("current"), {})
        if point.get("type") == "temp10":
            return value / 10
        return value if point.get("type") == "temp" else None

    @property
    def native_target_temperature(self):
        value = self.feedback("target")
        if type(value) is int and self.min_temp <= value <= self.max_temp:
            return value
        return None

    # HA 2026.8 predates the native temperature properties.
    if not hasattr(ClimateEntity, "native_temperature_unit"):
        _attr_temperature_unit = _attr_native_temperature_unit
        current_temperature = native_current_temperature
        target_temperature = native_target_temperature

    async def async_set_hvac_mode(self, hvac_mode):
        if hvac_mode not in self.hvac_modes:
            raise ServiceValidationError("This HVAC mode is not mapped")
        await self.command(HVACMode(hvac_mode).value)

    async def async_turn_on(self):
        if "heat" in self.links:
            raise ServiceValidationError("Choose heating or cooling explicitly")
        await self.command("cool")

    async def async_turn_off(self):
        await self.command("off")

    async def async_set_temperature(self, **kwargs):
        if "target" not in self.links:
            raise ServiceValidationError("No temperature target is mapped")
        if kwargs.get(ATTR_HVAC_MODE) is not None:
            raise ServiceValidationError("Set HVAC mode and temperature separately")
        value = kwargs.get(ATTR_TEMPERATURE)
        if (
            type(value) not in (int, float)
            or not self.min_temp <= value <= self.max_temp
            or int(value) != value
        ):
            raise ServiceValidationError(
                "Select a whole degree Celsius within the configured range"
            )
        await self.command("target", int(value))
