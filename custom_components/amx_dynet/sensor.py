"""Status, observation history and mapped numeric feedback."""

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import UnitOfTemperature

from .batch import coverage
from .const import AMX, DYNET
from .entity import Local, mapped


async def async_setup_entry(hass, entry, async_add_entities):
    hub = entry.runtime_data
    async_add_entities(
        [
            Status(hub, "status", "status", "Connection"),
            Latest(hub, "last", "last", "Last signal"),
            *(
                [Gaps(hub, "gaps", "gaps", "Unmapped signals")]
                if hub.mode in (AMX, DYNET)
                else []
            ),
            *mapped(hub, "sensor", Value, async_add_entities),
        ]
    )


class Status(Local, SensorEntity):
    _attr_icon = "mdi:lan-connect"
    _attr_translation_key = "connection"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [
        "offline",
        "diagnostics_only",
        "ready",
        "connecting",
        "listening",
        "registering",
        "waiting",
        "needs_panel",
        "release_unconfirmed",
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
        if self.role == "counter":
            return self.hub.seen.get(self.key)
        value = self.hub.values.get(self.key)
        return value / 10 if value is not None and self.role == "temp10" else value


class Gaps(Local, SensorEntity):
    """Expose omissions in recent feedback, never a claim of full coverage."""

    _attr_translation_key = "gaps"
    _attr_icon = "mdi:playlist-check"
    _unrecorded_attributes = frozenset({"unmapped_signals"})

    @property
    def available(self):
        return True

    @property
    def native_value(self):
        if not self.hub.seen:
            return None
        return len(self.hub.seen.keys() - self.hub.points.keys())

    @property
    def extra_state_attributes(self):
        return {
            **coverage(self.hub.points, self.hub.seen),
            "device_count": len(self.hub.devices),
            "planned_devices": sum(not d["enabled"] for d in self.hub.devices.values()),
            "unhandled_icsp_messages": sum(self.hub.unsupported.values()),
            "unmapped_signals": [
                k for k in reversed(self.hub.seen) if k not in self.hub.points
            ],
        }
