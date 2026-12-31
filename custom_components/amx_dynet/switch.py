"""Switches backed by separate panel commands and power feedback."""

from homeassistant.components.switch import SwitchEntity

from .appliance import PowerControl, setup_devices


async def async_setup_entry(hass, entry, async_add_entities):
    setup_devices(entry.runtime_data, "switch", LocalSwitch, async_add_entities)


class LocalSwitch(PowerControl, SwitchEntity):
    """A feedback-driven switch."""
