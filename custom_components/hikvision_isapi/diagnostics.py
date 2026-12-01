"""Diagnostics support."""

from __future__ import annotations

from dataclasses import asdict

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .runtime import HikvisionRuntime


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: ConfigEntry) -> dict:
    """Return a redacted dump of what the integration discovered."""
    runtime: HikvisionRuntime = entry.runtime_data
    hub = runtime.hub

    return {
        "host": hub.client.host,
        "identity": asdict(hub.identity) if hub.identity else None,
        "cameras": [
            {
                "channel": camera.channel,
                "name": camera.name,
                "serial": camera.serial,
                "model": camera.model,
                "firmware": camera.firmware,
                "is_ip": camera.is_ip,
                "proxied": camera.proxied,
                "ptz": camera.ptz,
                "streams": {index: asdict(stream) for index, stream in camera.streams.items()},
                "events": {key: asdict(spec) for key, spec in camera.events.items()},
            }
            for camera in hub.cameras.values()
        ],
        "storage": [asdict(volume) for volume in hub.storage],
        "outputs": [asdict(output) for output in hub.outputs],
        "event_states": {f"{channel}_{key}": state for (channel, key), state in hub.event_states.items()},
        "holiday_enabled": hub.holiday_enabled,
    }
