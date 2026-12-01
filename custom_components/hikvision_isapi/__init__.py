"""Set up the Hikvision ISAPI integration."""

from __future__ import annotations

import logging

from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME, CONF_VERIFY_SSL, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady

from .alerts import AlertView
from .api import IsapiAuthError, IsapiClient, IsapiError
from .const import ALERT_PATH, CONF_ALARM_SERVER, CONF_ALERT_URL, CONF_RTSP_PORT, DEFAULT_RTSP_PORT, DOMAIN
from .coordinator import HikvisionCoordinator
from .device import async_register_devices
from .hub import HikvisionHub
from .runtime import HikvisionConfigEntry, HikvisionRuntime
from .services import async_register_services, async_unregister_services

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.CAMERA,
    Platform.IMAGE,
    Platform.SENSOR,
    Platform.SWITCH,
]

ALERT_VIEW = "alert_view"


async def async_setup_entry(hass: HomeAssistant, entry: HikvisionConfigEntry) -> bool:
    """Connect to the device and start the platforms."""
    client = IsapiClient(
        hass,
        entry.data[CONF_HOST],
        entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD],
        verify_ssl=entry.data.get(CONF_VERIFY_SSL, True),
    )
    hub = HikvisionHub(client, rtsp_port=entry.data.get(CONF_RTSP_PORT, DEFAULT_RTSP_PORT))

    try:
        await hub.async_setup()
    except IsapiAuthError as err:
        await client.close()
        raise ConfigEntryAuthFailed(str(err)) from err
    except IsapiError as err:
        await client.close()
        raise ConfigEntryNotReady(str(err)) from err

    coordinator = HikvisionCoordinator(hass, entry, hub)
    coordinator.data = hub

    runtime = HikvisionRuntime(
        hub=hub,
        coordinator=coordinator,
        root_device_id=await async_register_devices(hass, entry, hub),
        entry_id=entry.entry_id,
    )
    entry.runtime_data = runtime
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = runtime

    if ALERT_VIEW not in hass.data:
        hass.http.register_view(AlertView(hass))
        hass.data[ALERT_VIEW] = True

    if entry.options.get(CONF_ALARM_SERVER, entry.data.get(CONF_ALARM_SERVER, True)):
        await _async_configure_alarm_server(hass, entry, hub)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    async_register_services(hass)

    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: HikvisionConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if not unloaded:
        return False

    hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    await entry.runtime_data.hub.client.close()

    if not hass.data.get(DOMAIN):
        async_unregister_services(hass)
    return True


async def _async_reload_entry(hass: HomeAssistant, entry: HikvisionConfigEntry) -> None:
    """Apply changed options."""
    await hass.config_entries.async_reload(entry.entry_id)


async def _async_configure_alarm_server(hass: HomeAssistant, entry: HikvisionConfigEntry, hub: HikvisionHub) -> None:
    """Point the device at this Home Assistant instance."""
    base_url = (
        entry.options.get(CONF_ALERT_URL)
        or entry.data.get(CONF_ALERT_URL)
        or hass.config.external_url
        or hass.config.internal_url
    )
    if not base_url:
        _LOGGER.warning(
            "Set an internal or external URL in Home Assistant so %s can deliver event notifications",
            hub.client.host,
        )
        return

    callback = base_url.rstrip("/")
    if not callback.endswith(ALERT_PATH):
        callback = f"{callback}{ALERT_PATH}"
    try:
        configured = await hub.async_configure_alarm_server(callback)
    except IsapiError as err:
        _LOGGER.warning("Could not register %s as alarm server: %s", callback, err)
        return

    if not configured:
        _LOGGER.warning("Device %s refused the alarm server configuration", hub.client.host)
