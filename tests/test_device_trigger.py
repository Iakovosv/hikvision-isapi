"""Device triggers: which device offers which detection."""

from __future__ import annotations

import pytest
import voluptuous as vol
from homeassistant.const import CONF_DEVICE_ID, CONF_DOMAIN, CONF_ENTITY_ID, CONF_PLATFORM, CONF_TYPE
from homeassistant.helpers import device_registry as dr

from custom_components.hikvision_isapi.const import DOMAIN
from custom_components.hikvision_isapi.device_trigger import (
    async_attach_trigger,
    async_get_triggers,
    async_validate_trigger_config,
)


def _device(hass, serial: str) -> str:
    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, serial)})
    assert device is not None
    return device.id


async def test_a_camera_offers_its_detections(hass, entry):  # noqa: ARG001
    triggers = await async_get_triggers(hass, _device(hass, "DS-2CD2146G2-ISU20200101"))
    types = {trigger[CONF_TYPE] for trigger in triggers}

    assert types == {"motion_detected", "intrusion_detected", "line_crossing_detected"}
    assert all(trigger[CONF_ENTITY_ID].startswith("binary_sensor.front_door") for trigger in triggers)


async def test_the_recorder_offers_no_trigger_for_its_alarm_inputs(hass, entry):  # noqa: ARG001
    assert hass.states.get("binary_sensor.test_nvr_alarm_input_1") is not None
    assert await async_get_triggers(hass, _device(hass, "DS-7608NXI0120260101")) == []


async def test_an_alarm_input_type_is_not_a_trigger(hass, entry):  # noqa: ARG001
    with pytest.raises(vol.Invalid):
        await async_validate_trigger_config(
            hass,
            {
                CONF_PLATFORM: "device",
                CONF_DOMAIN: DOMAIN,
                CONF_DEVICE_ID: _device(hass, "DS-7608NXI0120260101"),
                CONF_TYPE: "alarm_input_detected",
            },
        )


async def test_the_trigger_fires_when_the_sensor_turns_on(hass, entry):  # noqa: ARG001
    fired: list[dict] = []

    def action(run_variables, context=None):
        fired.append(run_variables)

    trigger = await async_attach_trigger(
        hass,
        {
            CONF_PLATFORM: "device",
            CONF_DOMAIN: DOMAIN,
            CONF_DEVICE_ID: _device(hass, "DS-2CD2146G2-ISU20200101"),
            CONF_TYPE: "motion_detected",
        },
        action,
        {"trigger_data": {}, "variables": {}},
    )
    hass.states.async_set("binary_sensor.front_door_motion", "on")
    await hass.async_block_till_done()

    assert fired
    trigger()


async def test_a_trigger_without_an_entity_is_refused(hass, entry):  # noqa: ARG001
    from homeassistant.exceptions import HomeAssistantError

    with pytest.raises(HomeAssistantError):
        await async_attach_trigger(
            hass,
            {
                CONF_PLATFORM: "device",
                CONF_DOMAIN: DOMAIN,
                CONF_DEVICE_ID: _device(hass, "DS-7608NXI0120260101"),
                CONF_TYPE: "motion_detected",
            },
            lambda run_variables, context=None: None,
            {"trigger_data": {}, "variables": {}},
        )
