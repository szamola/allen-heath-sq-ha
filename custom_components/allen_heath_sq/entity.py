"""Shared SQ entity behavior."""
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.exceptions import HomeAssistantError
from .client import SQError
from .const import DOMAIN


class SQEntity(Entity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry, strip, kind):
        self._client = entry.runtime_data.client
        self._address = getattr(strip, kind)
        self._attr_unique_id = f"{entry.entry_id}_{strip.key}_{kind}"
        self._attr_name = f"{strip.name} {'Mute' if kind == 'mute' else 'Fader'}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            manufacturer="Allen & Heath",
            model="SQ-5",
            name=entry.title,
        )

    @property
    def available(self):
        return self._client.connected and self._address in self._client.values

    @property
    def raw(self):
        return self._client.values.get(self._address)

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(self._client.subscribe(self._address, self.async_write_ha_state))

    async def _set(self, raw):
        if not self.available:
            raise HomeAssistantError("SQ: Parameter ist nicht verfügbar / parameter unavailable")
        try:
            await self._client.set_value(self._address, raw)
        except (SQError, ValueError) as exc:
            raise HomeAssistantError(f"SQ: {exc}") from exc
