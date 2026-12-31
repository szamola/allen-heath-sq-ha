"""True mute switches: on means muted, off means live."""
from homeassistant.components.switch import SwitchEntity
from .entity import SQEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([SQMute(entry, strip) for strip in entry.runtime_data.strips])


class SQMute(SQEntity, SwitchEntity):
    def __init__(self, entry, strip):
        super().__init__(entry, strip, "mute")

    @property
    def is_on(self):
        return self.raw == 1 if self.raw is not None else None

    @property
    def icon(self):
        return "mdi:volume-off" if self.is_on else "mdi:volume-high"

    async def async_turn_on(self, **kwargs):
        await self._set(1)

    async def async_turn_off(self, **kwargs):
        await self._set(0)
