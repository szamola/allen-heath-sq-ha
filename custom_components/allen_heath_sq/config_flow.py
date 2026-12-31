"""Configure an SQ mixer using only a read-only MIDI query."""
import voluptuous as vol
from homeassistant import config_entries
from .client import SQError, probe
from .const import DOMAIN, DEFAULTS
from .protocol import build_strips


def _selection(text: str, limit: int) -> list[int]:
    if not text.strip():
        return []
    parts = [int(x.strip()) for x in text.split(",")]
    if len(set(parts)) != len(parts) or any(not 1 <= i <= limit for i in parts):
        raise ValueError("Invalid channel selection")
    return parts


def _schema(defaults):
    return vol.Schema({
        vol.Required("host", default=defaults["host"]): str,
        vol.Required("port", default=defaults["port"]): vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
        vol.Required("midi_channel", default=defaults["midi_channel"]): vol.All(vol.Coerce(int), vol.Range(min=1, max=16)),
        vol.Required("fader_law", default=defaults["fader_law"]): vol.In(["linear", "audio"]),
        vol.Optional("inputs", default=defaults["inputs"]): str,
        vol.Optional("auxes", default=defaults["auxes"]): str,
        vol.Optional("matrices", default=defaults["matrices"]): str,
        vol.Required("master", default=defaults["master"]): bool,
    })


class SQConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        return await self._form("user", user_input)

    async def async_step_reconfigure(self, user_input=None):
        return await self._form("reconfigure", user_input, self._get_reconfigure_entry())

    async def _form(self, step, user_input, entry=None):
        defaults = dict(DEFAULTS)
        if entry:
            defaults.update(entry.data)
            for key in ("inputs", "auxes", "matrices"):
                defaults[key] = ", ".join(map(str, defaults[key]))
        errors = {}
        if user_input is not None:
            defaults.update(user_input)
            data = dict(user_input)
            try:
                data["host"] = data["host"].strip()
                if not data["host"]:
                    raise ValueError
                for key, limit in (("inputs", 48), ("auxes", 12), ("matrices", 6)):
                    data[key] = _selection(data.get(key, ""), limit)
                if not build_strips(data["inputs"], data["auxes"], data["matrices"], data["master"]):
                    raise ValueError
            except (ValueError, TypeError):
                errors["base"] = "invalid_selection"
            else:
                if any(e.entry_id != (entry.entry_id if entry else None)
                       and e.data.get("host") == data["host"]
                       and e.data.get("port") == data["port"]
                       for e in self._async_current_entries()):
                    errors["base"] = "already_configured"
                else:
                    try:
                        # Keep reconfiguration of the same connection possible
                        # even on mixers with limited simultaneous clients.
                        if not entry or any(data[k] != entry.data[k] for k in ("host", "port", "midi_channel")):
                            await probe(data["host"], data["port"], data["midi_channel"])
                    except (OSError, TimeoutError, SQError):
                        errors["base"] = "cannot_connect"
                    else:
                        if entry:
                            return self.async_update_reload_and_abort(entry, data_updates=data)
                        return self.async_create_entry(title="SQ-5", data=data)
        return self.async_show_form(step_id=step, data_schema=_schema(defaults), errors=errors)
