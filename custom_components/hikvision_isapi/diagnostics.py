"""Diagnostics support."""

from __future__ import annotations

from dataclasses import asdict

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .runtime import HikvisionRuntime


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: ConfigEntry) -> dict:
    """Return a dump of what the integration discovered.

    The password is never part of it; addresses are kept because they are what
    a support case needs to compare with the device.
    """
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
        "device_events": {key: asdict(spec) for key, spec in hub.device_camera.events.items()}
        if hub.device_camera
        else {},
        "discovery": {
            "input_ports": hub.input_ports,
            "io_ports": hub.io_ports,
            "proxy_channels": hub.proxy_channels,
            "analog_channels": hub.analog_channels,
            "stream_channels": hub.stream_channels,
            # Channels the device answers notSupport for. Entities an earlier version
            # made for them are still in the registry, and are named here to be deleted.
            "absent_channels": [camera.channel for camera in hub.absent_cameras],
            "leftover_entities": hub.leftover_entities(entry),
        },
        "alarm_host": hub.alarm_host,
        "alarm_hosts": hub.alarm_hosts,
        "last_alert": hub.last_alert,
        "snapshots": {str(stream_id): state for stream_id, state in hub.snapshot_health.items()},
        "storage": [asdict(volume) for volume in hub.storage],
        "outputs": [asdict(output) for output in hub.outputs],
        "event_states": {f"{channel}_{key}": state for (channel, key), state in hub.event_states.items()},
        "holiday_enabled": hub.holiday_enabled,
    }
