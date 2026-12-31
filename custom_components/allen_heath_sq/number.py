"""Absolute Fader sliders in dB."""
from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.exceptions import HomeAssistantError
from .entity import SQEntity
from .protocol import MIN_DB, MAX_DB, db_to_raw, raw_to_db


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([SQFader(entry, strip) for strip in entry.runtime_data.strips])


class SQFader(SQEntity, NumberEntity):
    _attr_mode = NumberMode.SLIDER
    _attr_native_min_value = MIN_DB
    _attr_native_max_value = MAX_DB
    _attr_native_step = 0.1
    _attr_native_unit_of_measurement = "dB"
    _attr_icon = "mdi:tune-vertical"

    def __init__(self, entry, strip):
        super().__init__(entry, strip, "level")
        self._law = entry.runtime_data.law

    @property
    def native_value(self):
        return raw_to_db(self.raw, self._law) if self.raw is not None else None

    @property
    def extra_state_attributes(self):
        return {"nrpn_raw": self.raw, "fader_law": self._law, "minus_infinity_at_db": MIN_DB}

    async def async_set_native_value(self, value):
        try:
            raw = db_to_raw(value, self._law)
        except ValueError as exc:
            raise HomeAssistantError(str(exc)) from exc
        await self._set(raw)
