"""Power feedback and optional transport and volume buttons."""

from homeassistant.components.media_player import (
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
)
from homeassistant.exceptions import ServiceValidationError

from .appliance import PowerControl, setup_devices


async def async_setup_entry(hass, entry, async_add_entities):
    setup_devices(entry.runtime_data, "media_player", LocalPlayer, async_add_entities)


class LocalPlayer(PowerControl, MediaPlayerEntity):
    @property
    def supported_features(self):
        features = MediaPlayerEntityFeature.TURN_ON | MediaPlayerEntityFeature.TURN_OFF
        if {"play", "pause"} <= self.links.keys():
            features |= MediaPlayerEntityFeature.PLAY | MediaPlayerEntityFeature.PAUSE
        if {"volume_up", "volume_down"} <= self.links.keys():
            features |= MediaPlayerEntityFeature.VOLUME_STEP
        return features

    @property
    def state(self):
        if (power := self.is_on) is None:
            return None
        return MediaPlayerState.ON if power else MediaPlayerState.OFF

    async def async_media_play(self):
        await self.command("play")

    async def async_media_pause(self):
        await self.command("pause")

    async def async_media_play_pause(self):
        # HA's default toggler would repeatedly send play for power-only feedback.
        raise ServiceValidationError("Use play or pause without a playback indicator")

    async def async_volume_up(self):
        await self.command("volume_up")

    async def async_volume_down(self):
        await self.command("volume_down")
