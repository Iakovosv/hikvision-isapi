"""Services exposed by the integration."""

from __future__ import annotations

import logging

import voluptuous as vol
from homeassistant.const import ATTR_DEVICE_ID
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr

from .alerts import async_set_alert_server
from .api import IsapiError
from .const import DOMAIN
from .runtime import HikvisionRuntime

_LOGGER = logging.getLogger(__name__)

SERVICE_REBOOT = "reboot"
SERVICE_PTZ = "ptz"
SERVICE_PTZ_PRESET = "ptz_preset"
SERVICE_PUSH_EVENTS = "push_events"
SERVICE_ISAPI_REQUEST = "isapi_request"

ATTR_CHANNEL = "channel"
ATTR_ENABLED = "enabled"
ATTR_DIRECTION = "direction"
ATTR_PRESET = "preset"
ATTR_DURATION = "duration"
ATTR_SPEED = "speed"
ATTR_METHOD = "method"
ATTR_PATH = "path"
ATTR_PAYLOAD = "payload"

# Unit vectors, multiplied by the requested speed.
DIRECTIONS: dict[str, tuple[int, int, int]] = {
    "up": (0, 1, 0),
    "down": (0, -1, 0),
    "left": (-1, 0, 0),
    "right": (1, 0, 0),
    "zoom_in": (0, 0, 1),
    "zoom_out": (0, 0, -1),
    "stop": (0, 0, 0),
}

DEFAULT_SPEED = 50
DEFAULT_DURATION = 500
MAX_DURATION = 30000

SCHEMA_REBOOT = vol.Schema({vol.Optional(ATTR_DEVICE_ID): cv.ensure_list})
SCHEMA_PTZ = vol.Schema(
    {
        vol.Optional(ATTR_DEVICE_ID): cv.ensure_list,
        vol.Required(ATTR_DIRECTION): vol.In(DIRECTIONS),
        vol.Optional(ATTR_SPEED, default=DEFAULT_SPEED): vol.All(int, vol.Range(min=1, max=100)),
        vol.Optional(ATTR_DURATION, default=DEFAULT_DURATION): vol.All(int, vol.Range(min=0, max=MAX_DURATION)),
    }
)
SCHEMA_PTZ_PRESET = vol.Schema(
    {
        vol.Optional(ATTR_DEVICE_ID): cv.ensure_list,
        vol.Required(ATTR_PRESET): vol.All(int, cv.positive_int, vol.Range(max=300)),
        vol.Optional(ATTR_CHANNEL): vol.All(int, cv.positive_int),
    }
)
SCHEMA_PUSH_EVENTS = vol.Schema(
    {
        vol.Optional(ATTR_DEVICE_ID): cv.ensure_list,
        vol.Required(ATTR_ENABLED): cv.boolean,
    }
)
SCHEMA_ISAPI_REQUEST = vol.Schema(
    {
        vol.Required(ATTR_DEVICE_ID): cv.ensure_list,
        vol.Required(ATTR_METHOD, default="GET"): vol.In(["GET", "POST", "PUT"]),
        vol.Required(ATTR_PATH): cv.string,
        vol.Optional(ATTR_PAYLOAD): cv.string,
    }
)


def _targets(hass: HomeAssistant, call: ServiceCall) -> list[HikvisionRuntime]:
    """Resolve the runtimes a call applies to."""
    runtimes: list[HikvisionRuntime] = list(hass.data.get(DOMAIN, {}).values())
    device_ids = call.data.get(ATTR_DEVICE_ID)
    if not device_ids:
        return runtimes

    wanted = {device_ids} if isinstance(device_ids, str) else set(device_ids)
    registry = dr.async_get(hass)
    selected = []
    for runtime in runtimes:
        known = {runtime.root_device_id}
        for camera in runtime.hub.cameras.values():
            entry = registry.async_get_device(identifiers={(DOMAIN, camera.serial)})
            if entry is not None:
                known.add(entry.id)
        if known & wanted:
            selected.append(runtime)
    return selected


async def _async_reboot(call: ServiceCall) -> None:
    """Restart every targeted device."""
    for runtime in _targets(call.hass, call):
        try:
            await runtime.hub.async_reboot()
        except IsapiError as err:
            _LOGGER.error("Reboot of %s failed: %s", runtime.hub.client.host, err)


async def _async_ptz(call: ServiceCall) -> None:
    """Move the PTZ cameras of the targeted devices."""
    unit = DIRECTIONS[call.data[ATTR_DIRECTION]]
    speed = call.data[ATTR_SPEED]
    duration = call.data[ATTR_DURATION]
    pan, tilt, zoom = (component * speed for component in unit)

    for runtime in _targets(call.hass, call):
        for camera in runtime.hub.cameras.values():
            if not camera.ptz:
                continue
            try:
                await runtime.hub.async_move_ptz(camera.channel, pan, tilt, zoom, duration)
            except IsapiError as err:
                _LOGGER.error("PTZ move on %s failed: %s", camera.name, err)


async def _async_ptz_preset(call: ServiceCall) -> None:
    """Send the targeted cameras to a preset they already store."""
    preset = call.data[ATTR_PRESET]
    channel = call.data.get(ATTR_CHANNEL)

    for runtime in _targets(call.hass, call):
        for camera in runtime.hub.cameras.values():
            if not camera.ptz or (channel is not None and camera.channel != channel):
                continue
            try:
                await runtime.hub.async_goto_preset(camera.channel, preset)
            except IsapiError as err:
                _LOGGER.error("Preset %s on %s failed: %s", preset, camera.name, err)


async def _async_push_events(call: ServiceCall) -> None:
    """Turn the alert host registration on or off, addressed by device."""
    enabled = call.data[ATTR_ENABLED]

    for runtime in _targets(call.hass, call):
        entry = call.hass.config_entries.async_get_entry(runtime.entry_id)
        if entry is None:
            continue
        try:
            await async_set_alert_server(call.hass, entry, enabled)
        except HomeAssistantError as err:
            _LOGGER.error("Push events on %s failed: %s", runtime.hub.client.host, err)


async def _async_isapi_request(call: ServiceCall) -> ServiceResponse:
    """Send a hand written request to the device and return the answer."""
    method = call.data[ATTR_METHOD].upper()
    path = call.data[ATTR_PATH]
    payload = call.data.get(ATTR_PAYLOAD)

    responses: dict[str, str] = {}
    for runtime in _targets(call.hass, call):
        try:
            responses[runtime.entry_id] = await runtime.hub.client.request(method, path, payload)
        except IsapiError as err:
            _LOGGER.error("ISAPI request %s %s failed: %s", method, path, err)
            responses[runtime.entry_id] = str(err)
    return {"response": responses}


def async_register_services(hass: HomeAssistant) -> None:
    """Register the integration services once."""
    if hass.services.has_service(DOMAIN, SERVICE_REBOOT):
        return
    hass.services.async_register(DOMAIN, SERVICE_REBOOT, _async_reboot, schema=SCHEMA_REBOOT)
    hass.services.async_register(DOMAIN, SERVICE_PTZ, _async_ptz, schema=SCHEMA_PTZ)
    hass.services.async_register(DOMAIN, SERVICE_PTZ_PRESET, _async_ptz_preset, schema=SCHEMA_PTZ_PRESET)
    hass.services.async_register(DOMAIN, SERVICE_PUSH_EVENTS, _async_push_events, schema=SCHEMA_PUSH_EVENTS)
    hass.services.async_register(
        DOMAIN,
        SERVICE_ISAPI_REQUEST,
        _async_isapi_request,
        schema=SCHEMA_ISAPI_REQUEST,
        supports_response=SupportsResponse.OPTIONAL,
    )


def async_unregister_services(hass: HomeAssistant) -> None:
    """Remove the services when the last entry goes away."""
    for service in (SERVICE_REBOOT, SERVICE_PTZ, SERVICE_PTZ_PRESET, SERVICE_PUSH_EVENTS, SERVICE_ISAPI_REQUEST):
        if hass.services.has_service(DOMAIN, service):
            hass.services.async_remove(DOMAIN, service)
