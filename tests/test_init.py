"""Full setup: devices, entities and the alert endpoint."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

import pytest
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.hikvision_isapi.const import ALERT_CLEAR_SECONDS, CONF_ALARM_SERVER, DOMAIN

from .documents import ALARM_INPUT_DOCUMENT, ALERT_DOCUMENT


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


async def test_storage_attributes_are_whole_numbers(hass, entry):
    """Whole units keep a moving free space from writing a row on every poll."""
    state = hass.states.get("sensor.test_nvr_hdd1")

    assert state.attributes["capacity_gb"] == 1863
    assert state.attributes["free_gb"] == 931
    assert state.attributes["used_percent"] == 50
    for key in ("capacity_gb", "free_gb", "used_percent"):
        assert isinstance(state.attributes[key], int)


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
        "<ipAddress>192.168.1.10</ipAddress>" in document and "<url>/api/hikvision_isapi/alert</url>" in document
        for path, document in client.writes
        if path == "Event/notification/httpHosts"
    )


async def test_the_last_alert_is_recorded_for_diagnostics(hass, entry, hass_client):
    client = await hass_client()
    await client.post(
        "/api/hikvision_isapi/alert",
        data=ALERT_DOCUMENT,
        headers={"Content-Type": "application/xml"},
    )
    await hass.async_block_till_done()

    last = entry.runtime_data.hub.last_alert
    assert last["matched"] is True
    assert last["event_type"].lower() == "vmd"
    assert last["channel"] == 1
    assert last["state"] == "active"


async def test_an_alert_that_matches_nothing_is_still_recorded(hass, entry, hass_client):
    client = await hass_client()
    await client.post(
        "/api/hikvision_isapi/alert",
        data='<EventNotificationAlert version="2.0" '
        'xmlns="http://www.hikvision.com/ver20/XMLSchema">'
        "<ipAddress>192.168.1.200</ipAddress><channelID>9</channelID>"
        "<eventType>somethingUnheardOf</eventType><eventState>active</eventState>"
        "</EventNotificationAlert>",
        headers={"Content-Type": "application/xml"},
    )
    await hass.async_block_till_done()

    last = entry.runtime_data.hub.last_alert
    assert last["matched"] is False
    assert last["event_type"] == "somethingUnheardOf"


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


async def test_diagnostics_show_every_host_the_device_reports(hass, entry):
    from custom_components.hikvision_isapi.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    await entry.runtime_data.hub.async_load_alert_host()
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)

    assert diagnostics["alarm_hosts"] == [
        {"address": "192.168.1.2", "port_no": "80", "path": "/old/hook"},
        {"address": "192.168.1.10", "port_no": "8123", "path": "/api/hikvision_isapi/alert"},
    ]
    assert diagnostics["snapshots"] == {}


async def test_a_still_comes_from_the_stream_that_covers_the_card(entry):
    camera = entry.runtime_data.hub.cameras[1]

    assert camera.still_stream(480, 270).id == 102
    assert camera.still_stream(2688, 1520).id == 101
    assert camera.still_stream(4000, 3000).id == 101
    assert camera.still_stream().id == 101


async def test_a_camera_stays_available_when_its_stream_worker_dies(entry):
    from types import SimpleNamespace

    from custom_components.hikvision_isapi.camera import CameraView

    runtime = entry.runtime_data
    camera = runtime.hub.cameras[1]
    entity = CameraView(runtime, camera, camera.main_stream)
    entity.__dict__["stream"] = SimpleNamespace(available=False)

    assert entity.available is True


def test_an_alert_is_claimed_only_by_the_entry_that_knows_its_serial():
    from types import SimpleNamespace

    from custom_components.hikvision_isapi.alerts import AlertView, decode_alert

    alert = decode_alert(ALERT_DOCUMENT)
    mine = SimpleNamespace(hub=SimpleNamespace(serials={"ds-2cd2146g2-isu20200101"}))
    other = SimpleNamespace(hub=SimpleNamespace(serials={"ds-7608nxi0120260101"}))

    assert AlertView._owner(alert, {"mine": mine, "other": other}) == "mine"
    assert AlertView._owner(alert, {"other": other}) is None


def test_an_alert_that_names_no_device_falls_back_to_the_address_it_came_from():
    from types import SimpleNamespace

    from custom_components.hikvision_isapi.alerts import AlertView, decode_alert

    without_serial = ALERT_DOCUMENT.replace(
        "<Extensions><serialNumber>DS-2CD2146G2-ISU20200101</serialNumber></Extensions>", ""
    )
    alert = decode_alert(without_serial)
    assert alert.serial == ""

    near = SimpleNamespace(
        hub=SimpleNamespace(serials={"ds-7608nxi0120260101"}, client=SimpleNamespace(host="http://192.168.1.100"))
    )
    far = SimpleNamespace(
        hub=SimpleNamespace(serials={"ds-2cd0000other"}, client=SimpleNamespace(host="http://192.168.1.101"))
    )

    assert AlertView._owner(alert, {"near": near, "far": far}, "192.168.1.101") == "far"
    assert AlertView._owner(alert, {"near": near, "far": far}, "192.168.1.200") is None
    assert AlertView._owner(alert, {"near": near, "far": far}) is None


async def test_diagnostics_carry_the_device_level_detections(hass, entry):
    from custom_components.hikvision_isapi.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    diagnostics = await async_get_config_entry_diagnostics(hass, entry)

    assert "alarm_input_1" in diagnostics["device_events"]
    assert [item["id"] for item in diagnostics["discovery"]["proxy_channels"]] == ["1", "2"]
    assert diagnostics["discovery"]["stream_channels"] == [1, 2]
    assert diagnostics["alarm_host"]["address"] == "192.168.1.10"
    assert diagnostics["event_states"]["0_alarm_input_1"] is True
    assert "password" not in str(diagnostics)


async def test_the_entities_of_a_channel_the_device_drops_are_named(hass, entry, caplog):
    """A channel the device does not have leaves entities behind, and they are named."""
    from custom_components.hikvision_isapi.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    from .conftest import FakeClient

    client = FakeClient(hass, "http://192.168.1.100", "admin", "secret")
    client.unsupported = {
        "Streaming/channels/301",
        "Streaming/channels/302",
        "Streaming/channels/303",
    }

    with (
        caplog.at_level("INFO"),
        patch("custom_components.hikvision_isapi.IsapiClient", lambda *args, **kwargs: client),
    ):
        await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()

    diagnostics = await async_get_config_entry_diagnostics(hass, entry)

    assert diagnostics["discovery"]["absent_channels"] == [3]
    leftover = diagnostics["discovery"]["leftover_entities"][3]
    assert leftover
    assert all(
        entity_id.startswith(("camera.", "binary_sensor.", "sensor.", "switch.", "image.")) for entity_id in leftover
    )
    # Named once, so the user knows what to delete and how many.
    assert "Channel 3 of Test NVR is not there" in caplog.text
    assert f"{len(leftover)} entities from an earlier version are left over" in caplog.text
    # And the camera that is there is untouched.
    assert hass.states.get("camera.front_door") is not None


async def test_alarm_host_sensors(hass, entry):
    assert hass.states.get("sensor.test_nvr_alarm_server_protocol").state == "HTTP"
    assert hass.states.get("sensor.test_nvr_alarm_server_path").state.endswith("/api/hikvision_isapi/alert")


async def test_stop_button_exists(hass, entry):
    assert hass.states.get("button.driveway_stop") is not None


async def test_a_channel_without_a_described_stream_still_has_a_camera(hass, entry):
    yard = hass.states.get("camera.yard")

    assert yard is not None
    assert yard.attributes["friendly_name"] == "Yard"


async def test_push_switch_is_on_when_the_device_keeps_the_host(hass, entry):
    assert hass.states.get("switch.test_nvr_push_events").state == "on"


async def test_turning_push_off_releases_the_alert_host(hass, entry):
    client = entry.runtime_data.hub.client

    with patch("custom_components.hikvision_isapi.IsapiClient", lambda *args, **kwargs: client):
        await hass.services.async_call(
            "switch", "turn_off", {"entity_id": "switch.test_nvr_push_events"}, blocking=True
        )
        await hass.async_block_till_done()

    assert entry.options[CONF_ALARM_SERVER] is False
    hosts = [document for path, document in client.writes if path == "Event/notification/httpHosts"]
    assert "<ipAddress>192.168.1.10</ipAddress>" not in hosts[-1]
    assert hass.states.get("switch.test_nvr_push_events").state == "off"


async def test_push_cannot_be_enabled_without_an_address(hass, entry):
    hass.config.external_url = None
    hass.config.internal_url = None

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.test_nvr_push_events"}, blocking=True)


async def test_ptz_button_sends_the_service_speed(hass, entry):
    client = entry.runtime_data.hub.client

    await hass.services.async_call("button", "press", {"entity_id": "button.driveway_pan_left"}, blocking=True)

    document = [payload for path, payload in client.writes if path.endswith("/momentary")][-1]
    assert "<pan>-50</pan>" in document


async def test_zoom_buttons_appear_only_when_the_channel_can_zoom(hass, entry):
    client = entry.runtime_data.hub.client
    client.documents["PTZCtrl/channels"] = """<?xml version="1.0" encoding="UTF-8"?>
<PTZChannelList version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <PTZChannel>
    <id>2</id>
    <panSupport>true</panSupport>
    <tiltSupport>true</tiltSupport>
    <zoomSupport>false</zoomSupport>
  </PTZChannel>
</PTZChannelList>
"""

    with patch("custom_components.hikvision_isapi.IsapiClient", lambda *args, **kwargs: client):
        await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()

    zoom = hass.states.get("button.driveway_zoom_in")
    assert zoom is None or zoom.state == "unavailable"
    assert hass.states.get("button.driveway_pan_left").state != "unavailable"


async def test_ptz_preset_service_moves_the_right_channel(hass, entry):
    client = entry.runtime_data.hub.client

    await hass.services.async_call(DOMAIN, "ptz_preset", {"preset": 3, "channel": 2}, blocking=True)

    path, document = [write for write in client.writes if "/presets/3/goto" in write[0]][-1]
    assert path == "PTZCtrl/channels/2/presets/3/goto"
    assert "<id>3</id>" in document


async def test_ptz_preset_service_skips_channels_without_ptz(hass, entry):
    client = entry.runtime_data.hub.client

    await hass.services.async_call(DOMAIN, "ptz_preset", {"preset": 3, "channel": 1}, blocking=True)

    assert not [write for write in client.writes if "/presets/" in write[0]]


async def test_ptz_position_sensor_starts_disabled(hass, entry):
    registry = er.async_get(hass)

    registered = registry.async_get("sensor.driveway_ptz_position")
    assert registered is not None
    assert registered.disabled_by is not None
    assert hass.states.get("sensor.driveway_ptz_position") is None


async def test_ptz_position_sensor_reports_azimuth_when_enabled(hass, entry):
    client = entry.runtime_data.hub.client
    client.documents["PTZCtrl/channels/2/status"] = """<?xml version="1.0" encoding="UTF-8"?>
<PTZStatus version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <AbsoluteHigh>
    <elevation>-15</elevation>
    <azimuth>1234</azimuth>
    <absoluteZoom>0</absoluteZoom>
  </AbsoluteHigh>
</PTZStatus>
"""
    registry = er.async_get(hass)
    registered = registry.async_get("sensor.driveway_ptz_position")
    registry.async_update_entity(registered.entity_id, disabled_by=None)

    with patch("custom_components.hikvision_isapi.IsapiClient", lambda *args, **kwargs: client):
        await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()

    state = hass.states.get("sensor.driveway_ptz_position")
    assert state is not None
    assert float(state.state) == 1234.0
    assert state.attributes["elevation"] == -15.0


async def test_push_events_service_turns_the_host_off(hass, entry):
    client = entry.runtime_data.hub.client

    with patch("custom_components.hikvision_isapi.IsapiClient", lambda *args, **kwargs: client):
        await hass.services.async_call(DOMAIN, "push_events", {"enabled": False}, blocking=True)
        await hass.async_block_till_done()

    assert entry.options[CONF_ALARM_SERVER] is False
    hosts = [document for path, document in client.writes if path == "Event/notification/httpHosts"]
    assert "<ipAddress>192.168.1.10</ipAddress>" not in hosts[-1]


async def test_camera_says_whether_push_events_are_on(hass, entry):
    state = hass.states.get("camera.driveway")
    assert state.attributes["push_events"] is True


async def test_the_switch_refuses_a_local_name(hass, entry):
    """A device usually cannot resolve homeassistant.local, so it is not written."""
    from unittest.mock import AsyncMock

    from custom_components.hikvision_isapi.alerts import async_set_alert_server

    hass.config.external_url = "http://homeassistant.local:8123"
    hass.config.internal_url = "http://homeassistant.local:8123"

    with (
        patch.object(hass.config_entries, "async_reload", AsyncMock()) as reload,
        pytest.raises(HomeAssistantError),
    ):
        await async_set_alert_server(hass, entry, True)
    reload.assert_not_awaited()


async def test_asking_for_the_state_it_already_has_reloads_the_entry(hass, entry):
    """Home Assistant fires no listener for an unchanged options dict."""
    from unittest.mock import AsyncMock

    from custom_components.hikvision_isapi.alerts import async_set_alert_server

    hass.config_entries.async_update_entry(entry, options={CONF_ALARM_SERVER: True})
    with patch.object(hass.config_entries, "async_reload", AsyncMock()) as reload:
        await async_set_alert_server(hass, entry, True)
    reload.assert_awaited_once_with(entry.entry_id)


def test_the_camera_entry_is_a_plain_mapping():
    """Home Assistant warns on DeviceInfo item access since it became a dataclass."""
    from custom_components.hikvision_isapi.device import device_info
    from custom_components.hikvision_isapi.hub import HikvisionHub
    from custom_components.hikvision_isapi.models import Camera, Identity

    from .conftest import FakeClient

    hub = HikvisionHub(FakeClient(None, "http://192.168.1.100"))
    hub.identity = Identity(
        serial="DS-7608NXI0120260101",
        name="Test NVR",
        model="DS-7608NXI-K2",
        firmware="V4.83.013",
        mac="44:19:B6:00:00:01",
        device_type="NVR",
        is_recorder=True,
    )
    camera = Camera(
        channel=2,
        name="Yard",
        serial="DS-2CD2146G2-ISU20200102",
        model="DS-2CD2146G2-ISU",
        firmware="V5.7.3",
        is_ip=True,
        proxied=True,
    )

    info = device_info(hub, camera, "root-device-id")

    assert type(info) is dict
    assert info["identifiers"] == {("hikvision_isapi", camera.serial)}
    assert info["serial_number"] == camera.serial
    assert "via_device_id" in info or "via_device" in info
