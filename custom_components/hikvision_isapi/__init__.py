"""Set up the Hikvision ISAPI integration."""

from __future__ import annotations

import asyncio
import logging

from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME, CONF_VERIFY_SSL, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady

from .alerts import AlertView, alert_callback_url, alert_url_from_options, unusable_alert_url
from .api import IsapiAuthError, IsapiClient, IsapiError
from .const import (
    CONF_ALARM_SERVER,
    CONF_RTSP_PORT,
    DEFAULT_RTSP_PORT,
    DOMAIN,
    UNLOAD_TIMEOUT,
)
from .coordinator import HikvisionCoordinator
from .device import async_register_devices
from .hub import HikvisionHub
from .issues import (
    async_clear_alarm_issues,
    async_raise_alarm_server_refused,
    async_raise_alert_slot_taken,
    async_raise_no_alert_url,
    async_raise_unusable_alert_url,
)
from .runtime import HikvisionConfigEntry, HikvisionRuntime
from .services import async_register_services, async_unregister_services

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.CAMERA,
    Platform.EVENT,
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
        raise ConfigEntryAuthFailed(str(err)) from err
    except IsapiError as err:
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

    await _async_configure_alarm_server(hass, entry, hub)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _report_leftovers(entry, hub)
    async_register_services(hass)

    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    return True


def _report_leftovers(entry: HikvisionConfigEntry, hub: HikvisionHub) -> None:
    """Name the entities a channel the device no longer has left in the registry."""
    for channel, entities in hub.leftover_entities(entry).items():
        _LOGGER.info(
            "Channel %s of %s is not there; %s entities from an earlier version are left over "
            "and can be deleted in Settings, Devices and Services, Entities",
            channel,
            entry.title,
            len(entities),
        )
        _LOGGER.debug("Left over on channel %s: %s", channel, entities)


async def async_unload_entry(hass: HomeAssistant, entry: HikvisionConfigEntry) -> bool:
    """Unload a config entry and give the device its alert host list back."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if not unloaded:
        return False

    hub = entry.runtime_data.hub
    await _async_release_alarm_server(hass, entry, hub)

    hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    async_clear_alarm_issues(hass, entry.entry_id)

    if not hass.data.get(DOMAIN):
        async_unregister_services(hass)
    return True


async def _async_release_alarm_server(hass: HomeAssistant, entry: HikvisionConfigEntry, hub: HikvisionHub) -> None:
    """Remove this instance from the alert hosts the device knows.

    Best effort: an unload must never fail because a device is unreachable.
    """
    if not _alarm_server_enabled(entry):
        return

    callback = alert_callback_url(hass, entry)
    if callback is None:
        return

    try:
        async with asyncio.timeout(UNLOAD_TIMEOUT):
            await hub.async_remove_alarm_host(callback)
    except Exception as err:  # noqa: BLE001 - an unload must never fail on a device error
        _LOGGER.debug("Could not remove the alarm host from %s: %s", hub.client.host, err)


def _alarm_server_enabled(entry: HikvisionConfigEntry) -> bool:
    """Whether the entry asked to register this instance as an alert host."""
    return bool(entry.options.get(CONF_ALARM_SERVER, entry.data.get(CONF_ALARM_SERVER, True)))


async def _async_reload_entry(hass: HomeAssistant, entry: HikvisionConfigEntry) -> None:
    """Apply changed options."""
    await hass.config_entries.async_reload(entry.entry_id)


async def _async_configure_alarm_server(hass: HomeAssistant, entry: HikvisionConfigEntry, hub: HikvisionHub) -> None:
    """Point the device at this Home Assistant instance, or take it back out."""
    callback = alert_callback_url(hass, entry)
    if callback is not None:
        hub.alert_callback = callback

    if not _alarm_server_enabled(entry):
        if callback is not None:
            try:
                async with asyncio.timeout(UNLOAD_TIMEOUT):
                    await hub.async_remove_alarm_host(callback)
            except Exception as err:  # noqa: BLE001 - a device error must not block setup
                _LOGGER.debug("Could not remove the alarm host from %s: %s", hub.client.host, err)
        async_clear_alarm_issues(hass, entry.entry_id)
        return

    if callback is None:
        _LOGGER.debug("No Home Assistant URL is set, so %s has no alert address to use", hub.client.host)
        async_raise_no_alert_url(hass, entry.entry_id)
        return

    if unusable_alert_url(callback, explicit=alert_url_from_options(entry) is not None) is not None:
        _LOGGER.debug("Home Assistant announces %s, which a Hikvision device cannot reach", callback)
        async_raise_unusable_alert_url(hass, entry.entry_id, callback)
        return

    try:
        configured = await hub.async_configure_alarm_server(callback)
    except IsapiError as err:
        _LOGGER.debug("Could not register %s as alarm server: %s", callback, err)
        async_raise_alarm_server_refused(hass, entry.entry_id, hub.client.host)
        return

    if hub.alert_slot_taken_by is not None:
        _LOGGER.debug("The alert slot of %s is held by %s", hub.client.host, hub.alert_slot_taken_by)
        async_raise_alert_slot_taken(hass, entry.entry_id, hub.client.host, hub.alert_slot_taken_by)
        return

    if not configured:
        _LOGGER.debug("Device %s refused the alarm server configuration", hub.client.host)
        async_raise_alarm_server_refused(hass, entry.entry_id, hub.client.host)
        return

    async_clear_alarm_issues(hass, entry.entry_id)
