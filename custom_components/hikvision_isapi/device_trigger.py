"""Device triggers for the detections a camera reports."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components.device_automation import DEVICE_TRIGGER_BASE_SCHEMA
from homeassistant.components.homeassistant.triggers import state as state_trigger
from homeassistant.const import CONF_DEVICE_ID, CONF_DOMAIN, CONF_ENTITY_ID, CONF_PLATFORM, CONF_TYPE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN, EVENT_KINDS, FAMILY_IO

# A trigger type carries no port, and every alarm input of a device shares the
# kind, so those stay entities and state triggers instead of device triggers.
TRIGGER_TYPES = {f"{kind.key}_detected" for kind in EVENT_KINDS if kind.family != FAMILY_IO}

TRIGGER_SCHEMA = DEVICE_TRIGGER_BASE_SCHEMA.extend(
    {vol.Required(CONF_TYPE): vol.In(TRIGGER_TYPES)},
    extra=vol.ALLOW_EXTRA,
)


async def async_validate_trigger_config(hass: HomeAssistant, config: ConfigType) -> ConfigType:
    """Accept the triggers this integration offers."""
    return TRIGGER_SCHEMA(config)


async def async_get_triggers(hass: HomeAssistant, device_id: str) -> list[dict[str, Any]]:
    """List the detections a camera device can trigger on."""
    device = dr.async_get(hass).async_get(device_id)
    if device is None:
        return []

    entity_registry = er.async_get(hass)
    triggers: list[dict[str, Any]] = []
    for domain, identifier in device.identifiers:
        if domain != DOMAIN:
            continue
        for runtime in hass.data.get(DOMAIN, {}).values():
            camera = next((item for item in runtime.hub.event_cameras if item.serial == identifier), None)
            if camera is None:
                continue
            for spec in camera.events.values():
                if spec.io_port:
                    continue
                entity_id = entity_registry.async_get_entity_id("binary_sensor", DOMAIN, f"{camera.serial}_{spec.key}")
                if entity_id is None:
                    continue
                triggers.append(
                    {
                        CONF_PLATFORM: "device",
                        CONF_DOMAIN: DOMAIN,
                        CONF_DEVICE_ID: device_id,
                        CONF_ENTITY_ID: entity_id,
                        CONF_TYPE: f"{spec.key}_detected",
                    }
                )
    return triggers


async def async_attach_trigger(
    hass: HomeAssistant,
    config: ConfigType,
    action: Any,
    trigger_info: Any,
    platform_type: Any = None,
) -> Any:
    """Turn one device trigger into a state trigger on the detection sensor."""
    entity_id = config.get(CONF_ENTITY_ID)
    if entity_id is None:
        # Automations built in the UI store the type, not the entity.
        triggers = await async_get_triggers(hass, config[CONF_DEVICE_ID])
        entity_id = next(
            (item[CONF_ENTITY_ID] for item in triggers if item[CONF_TYPE] == config[CONF_TYPE]),
            None,
        )
    if entity_id is None:
        raise HomeAssistantError(f"No detection entity for trigger {config[CONF_TYPE]}")

    state_config = {
        CONF_PLATFORM: "state",
        CONF_ENTITY_ID: entity_id,
        "to": "on",
    }
    return await state_trigger.async_attach_trigger(hass, state_config, action, trigger_info)
