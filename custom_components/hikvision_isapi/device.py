"""Device registry helpers shared by all platforms."""

from __future__ import annotations

import inspect

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

try:  # Home Assistant moved DeviceInfo into the device registry helper
    from homeassistant.helpers.device_registry import DeviceInfo
except ImportError:  # pragma: no cover - older releases
    from homeassistant.helpers.entity import DeviceInfo

from .const import DOMAIN, MANUFACTURER
from .hub import HikvisionHub
from .models import Camera

# Home Assistant renamed the device link parameter; use whichever the running
# release understands so the same code works before and after the rename.
_DEVICE_LINK_KEY = (
    "via_device_id"
    if "via_device_id" in inspect.signature(dr.DeviceRegistry.async_get_or_create).parameters
    else "via_device"
)


def _connections(mac: str) -> set[tuple[str, str]]:
    """The network address of a device, when the device reports one."""
    return {(dr.CONNECTION_NETWORK_MAC, dr.format_mac(mac))} if mac else set()


def device_info(hub: HikvisionHub, camera: Camera, root_device_id: str | None) -> DeviceInfo:
    """Describe a camera, nested under the recorder when there is one."""
    info = DeviceInfo(
        identifiers={(DOMAIN, camera.serial)},
        name=camera.name,
        manufacturer=MANUFACTURER,
        model=camera.model or None,
        sw_version=camera.firmware or None,
        serial_number=camera.serial,
    )
    if hub.is_recorder and root_device_id and camera.serial != hub.serial:
        if _DEVICE_LINK_KEY == "via_device_id":
            info["via_device_id"] = root_device_id
        else:
            info["via_device"] = (DOMAIN, hub.serial)
    return info


async def async_register_devices(hass: HomeAssistant, entry: ConfigEntry, hub: HikvisionHub) -> str:
    """Create the device entries and return the id of the recorder entry."""
    registry = dr.async_get(hass)
    assert hub.identity is not None

    root = registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, hub.identity.serial)},
        connections=_connections(hub.identity.mac),
        name=hub.identity.name,
        manufacturer=MANUFACTURER,
        model=hub.identity.model or None,
        sw_version=hub.identity.firmware or None,
        serial_number=hub.identity.serial,
        configuration_url=f"http://{hub.client.host.split('://', 1)[-1]}",
    )

    for camera in hub.cameras.values():
        if camera.serial == hub.identity.serial:
            continue
        created = registry.async_get_or_create(
            config_entry_id=entry.entry_id,
            **device_info(hub, camera, root.id),
        )
        hub.device_ids[camera.serial] = created.id

    hub.device_ids[hub.identity.serial] = root.id
    return root.id
