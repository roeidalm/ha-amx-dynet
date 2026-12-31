"""Open, close and stop with a fully-closed indicator."""

from homeassistant.components.cover import CoverEntity, CoverEntityFeature

from .appliance import Appliance, setup_devices


async def async_setup_entry(hass, entry, async_add_entities):
    setup_devices(entry.runtime_data, "cover", LocalCover, async_add_entities)


class LocalCover(Appliance, CoverEntity):
    _attr_supported_features = (
        CoverEntityFeature.OPEN | CoverEntityFeature.CLOSE | CoverEntityFeature.STOP
    )

    @property
    def is_closed(self):
        return self.indicator("closed")

    async def async_open_cover(self, **kwargs):
        await self.command("open")

    async def async_close_cover(self, **kwargs):
        await self.command("close")

    async def async_stop_cover(self, **kwargs):
        await self.command("stop")
