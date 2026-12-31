"""Status, observation history and mapped numeric feedback."""

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import UnitOfTemperature

from .entity import Local, mapped


async def async_setup_entry(hass, entry, async_add_entities):
    hub = entry.runtime_data
    async_add_entities(
        [
            Status(hub, "status", "status", "Connection"),
            Latest(hub, "last", "last", "Last signal"),
            *mapped(hub, "sensor", Value, async_add_entities),
        ]
    )


class Status(Local, SensorEntity):
    _attr_icon = "mdi:lan-connect"
    _attr_translation_key = "connection"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [
        "ready",
        "connecting",
        "listening",
        "registering",
        "waiting",
        "needs_panel",
        "unsupported",
        "invalid_frame",
        "wrong_panel",
        "rejected",
        "disconnected",
        "no_greeting",
        "unconfirmed",
    ]

    @property
    def available(self):
        return True

    @property
    def native_value(self):
        return self.hub.status


class Latest(Local, SensorEntity):
    _attr_translation_key = "latest"
    _attr_icon = "mdi:access-point"
    _unrecorded_attributes = frozenset({"observed"})

    @property
    def available(self):
        return True

    @property
    def native_value(self):
        return self.hub.last

    @property
    def extra_state_attributes(self):
        return {"observed": dict(self.hub.seen), "mode": self.hub.mode}


class Value(Local, SensorEntity):
    def __init__(self, hub, key, role, name):
        super().__init__(hub, key, role, name)
        if role in ("temp", "temp10"):
            self._attr_device_class = SensorDeviceClass.TEMPERATURE
            self._attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS

    @property
    def native_value(self):
        value = self.hub.values.get(self.key)
        return value / 10 if value is not None and self.role == "temp10" else value
