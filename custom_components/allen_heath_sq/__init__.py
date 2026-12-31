"""Allen & Heath SQ custom integration."""
from dataclasses import dataclass
import asyncio
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from .client import SQClient
from .protocol import Strip, build_strips

PLATFORMS = [Platform.SWITCH, Platform.NUMBER]


@dataclass
class Runtime:
    client: SQClient
    strips: list[Strip]
    law: str
    task: asyncio.Task | None = None


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    data = entry.data
    strips = build_strips(data["inputs"], data["auxes"], data["matrices"], data["master"])
    parameters = {}
    for strip in strips:
        parameters[strip.mute] = "mute"
        parameters[strip.level] = "level"
    client = SQClient(data["host"], data["port"], data["midi_channel"], parameters)
    runtime = Runtime(client, strips, data["fader_law"])
    entry.runtime_data = runtime
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    runtime.task = entry.async_create_background_task(hass, client.run(), "Allen & Heath SQ connection")
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    if task := entry.runtime_data.task:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    return True
