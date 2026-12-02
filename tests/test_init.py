"""Full setup: devices, entities and the alert endpoint."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

import pytest
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.helpers import device_registry as dr
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.hikvision_isapi.const import ALERT_CLEAR_SECONDS, DOMAIN

from .conftest import ALARM_INPUT_DOCUMENT, ALERT_DOCUMENT, FakeClient

ENTRY_DATA = {
    CONF_HOST: "192.168.1.100",
    CONF_USERNAME: "admin",
    CONF_PASSWORD: "secret",
    "verify_ssl": True,
    "rtsp_port": 554,
    "alarm_server": True,
}


@pytest.fixture
def custom_integrations(enable_custom_integrations):
    """Enable the local integration directory."""
    return enable_custom_integrations


@pytest.fixture
async def entry(hass, custom_integrations):
    """A configured NVR."""
    hass.config.external_url = "http://homeassistant.local:8123"
    entry = MockConfigEntry(
        domain=DOMAIN,
        data=ENTRY_DATA,
        unique_id="DS-7608NXI0120260101",
        title="Test NVR",
    )
    entry.add_to_hass(hass)

    client = FakeClient(hass, "http://192.168.1.100", "admin", "secret")
    with patch("custom_components.hikvision_isapi.IsapiClient", lambda *args, **kwargs: client):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry


async def test_entities_are_created(hass, entry):
    assert hass.states.get("camera.front_door").state == "idle"
    assert hass.states.get("camera.front_door_sub_stream") is not None
    assert hass.states.get("image.front_door_snapshot") is not None

    assert hass.states.get("binary_sensor.front_door_motion") is not None
    assert hass.states.get("binary_sensor.front_door_intrusion") is not None
    assert hass.states.get("binary_sensor.driveway_motion") is not None
    assert hass.states.get("binary_sensor.test_nvr_alarm_input_1") is not None
    assert hass.states.get("switch.test_nvr_alarm_input_1_detection") is not None

    assert hass.states.get("switch.front_door_motion_detection").state == "on"
    assert hass.states.get("switch.front_door_line_crossing_detection").state == "off"
    assert hass.states.get("switch.test_nvr_holiday_mode").state == "off"
    assert hass.states.get("switch.test_nvr_alarm_out_1").state == "off"

    assert hass.states.get("sensor.test_nvr_hdd1").state == "ok"
    assert hass.states.get("sensor.front_door_main_stream_codec").state == "H.264"
    assert hass.states.get("button.test_nvr_reboot") is not None
    assert hass.states.get("button.driveway_pan_left") is not None


async def test_cameras_are_nested_under_the_recorder(hass, entry):
    registry = dr.async_get(hass)
    recorder = registry.async_get_device(identifiers={(DOMAIN, "DS-7608NXI0120260101")})
    camera = registry.async_get_device(identifiers={(DOMAIN, "DS-2CD2146G2-ISU20200101")})

    assert recorder is not None
    assert camera is not None
    assert camera.via_device_id == recorder.id
    assert recorder.via_device_id is None


async def test_alarm_server_registered(hass, entry):
    client = entry.runtime_data.hub.client
    assert any(
        "<hostName>homeassistant.local</hostName>" in document and "<url>/api/hikvision_isapi/alert</url>" in document
        for path, document in client.writes
        if path == "Event/notification/httpHosts"
    )


async def test_alert_turns_the_binary_sensor_on(hass, entry, hass_client):
    client = await hass_client()
    response = await client.post(
        "/api/hikvision_isapi/alert",
        data=ALERT_DOCUMENT,
        headers={"Content-Type": "application/xml"},
    )
    assert response.status == 200
    await hass.async_block_till_done()

    assert hass.states.get("binary_sensor.front_door_motion").state == "on"

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=ALERT_CLEAR_SECONDS + 1))
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.front_door_motion").state == "off"


async def test_alarm_input_alert_turns_the_sensor_on(hass, entry, hass_client):
    events = []
    hass.bus.async_listen(f"{DOMAIN}_event", events.append)

    client = await hass_client()
    response = await client.post(
        "/api/hikvision_isapi/alert",
        data=ALARM_INPUT_DOCUMENT,
        headers={"Content-Type": "application/xml"},
    )
    assert response.status == 200
    await hass.async_block_till_done()

    assert hass.states.get("binary_sensor.test_nvr_alarm_input_1").state == "on"
    assert events[0].data["event"] == "alarm_input"
    assert events[0].data["port"] == 1

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=ALERT_CLEAR_SECONDS + 1))
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.test_nvr_alarm_input_1").state == "off"


async def test_alert_fires_event(hass, entry, hass_client):
    events = []
    hass.bus.async_listen(f"{DOMAIN}_event", events.append)

    client = await hass_client()
    await client.post(
        "/api/hikvision_isapi/alert",
        data=ALERT_DOCUMENT,
        headers={"Content-Type": "application/xml"},
    )
    await hass.async_block_till_done()

    assert events
    assert events[0].data["event"] == "motion"
    assert events[0].data["camera"] == "Front Door"

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=ALERT_CLEAR_SECONDS + 1))
    await hass.async_block_till_done()


async def test_switch_writes_to_the_device(hass, entry):
    client = entry.runtime_data.hub.client
    await hass.services.async_call(
        "switch",
        "turn_off",
        {"entity_id": "switch.front_door_motion_detection"},
        blocking=True,
    )
    assert any(path.endswith("video/motionDetection") for path, _ in client.writes)
    assert hass.states.get("switch.front_door_motion_detection").state == "off"


async def test_unload(hass, entry):
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    state = hass.states.get("camera.front_door")
    assert state is None or state.state == "unavailable"


async def test_isapi_request_service_returns_the_answer(hass, entry):
    registry = dr.async_get(hass)
    device = registry.async_get_device(identifiers={(DOMAIN, "DS-7608NXI0120260101")})

    response = await hass.services.async_call(
        DOMAIN,
        "isapi_request",
        {"device_id": device.id, "method": "GET", "path": "/ISAPI/System/deviceInfo"},
        blocking=True,
        return_response=True,
    )
    assert "DS-7608NXI0120260101" in response["response"][entry.entry_id]


async def test_ptz_service_uses_speed(hass, entry):
    client = entry.runtime_data.hub.client
    registry = dr.async_get(hass)
    device = registry.async_get_device(identifiers={(DOMAIN, "DS-2CD2346G2-ISU20200102")})

    await hass.services.async_call(
        DOMAIN,
        "ptz",
        {"device_id": device.id, "direction": "left", "speed": 80, "duration": 300},
        blocking=True,
    )
    path, document = client.writes[-1]
    assert path == "PTZCtrl/channels/2/momentary"
    assert "<pan>-80</pan>" in document
    assert "<duration>300</duration>" in document


async def test_ptz_service_stop(hass, entry):
    client = entry.runtime_data.hub.client
    await hass.services.async_call(
        DOMAIN,
        "ptz",
        {"direction": "stop", "duration": 0},
        blocking=True,
    )
    path, document = client.writes[-1]
    assert path == "PTZCtrl/channels/2/continuous"
    assert "<zoom>0</zoom>" in document


async def test_update_snapshot_service(hass, entry, tmp_path):
    snapshot = tmp_path / "front.jpg"
    snapshot.write_bytes(b"\xff\xd8jpegdata")

    await hass.services.async_call(
        DOMAIN,
        "update_snapshot",
        {"entity_id": "image.front_door_snapshot", "filename": str(snapshot)},
        blocking=True,
    )

    entity = hass.data["entity_components"]["image"].get_entity("image.front_door_snapshot")
    assert entity._file_path == str(snapshot)
    assert await entity.async_image() == b"\xff\xd8jpegdata"


async def test_diagnostics_carry_the_device_level_detections(hass, entry):
    from custom_components.hikvision_isapi.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    diagnostics = await async_get_config_entry_diagnostics(hass, entry)

    assert "alarm_input_1" in diagnostics["device_events"]
    assert diagnostics["alarm_host"]["address"] == "homeassistant.local"
    assert diagnostics["event_states"]["0_alarm_input_1"] is True
    assert "password" not in str(diagnostics)


async def test_alarm_host_sensors(hass, entry):
    assert hass.states.get("sensor.test_nvr_alarm_server_protocol").state == "HTTP"
    assert hass.states.get("sensor.test_nvr_alarm_server_path").state.endswith("/api/hikvision_isapi/alert")


async def test_stop_button_exists(hass, entry):
    assert hass.states.get("button.driveway_stop") is not None
