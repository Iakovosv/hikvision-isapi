"""Discovery and control logic, exercised against a canned device."""

from __future__ import annotations

import pytest

from custom_components.hikvision_isapi.hub import HikvisionHub


@pytest.fixture
async def hub(fake_client):
    """A hub that has completed discovery."""
    hub = HikvisionHub(fake_client)
    await hub.async_setup()
    return hub


async def test_identity(hub):
    assert hub.identity.serial == "DS-7608NXI0120260101"
    assert hub.identity.model == "DS-7608NXI"
    assert hub.identity.is_recorder is True
    assert hub.identity.mac == "44-19-B6-00-00-01"


async def test_cameras(hub):
    assert sorted(hub.cameras) == [1, 2, 3]

    front = hub.cameras[1]
    assert front.name == "Front Door"
    assert front.serial == "DS-2CD2146G2-ISU20200101"
    assert front.proxied is True
    assert front.is_ip is True
    assert front.ptz is False
    assert front.main_stream.id == 101
    assert front.main_stream.codec == "H.264"
    assert front.main_stream.width == 2688
    assert front.main_stream.fps == 25
    assert front.sub_stream.id == 102

    assert hub.cameras[2].ptz is True
    assert hub.cameras[3].serial == "DS-7608NXI0120260101-A3"
    assert hub.cameras[3].is_ip is False


SINGLE_STREAM = """<?xml version="1.0" encoding="UTF-8"?>
<StreamingChannel version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <id>301</id>
  <channelName>Yard</channelName>
  <enabled>true</enabled>
  <Video>
    <videoCodecType>H.265</videoCodecType>
    <videoResolutionWidth>1920</videoResolutionWidth>
    <videoResolutionHeight>1080</videoResolutionHeight>
    <maxFrameRate>2500</maxFrameRate>
    <enabled>true</enabled>
  </Video>
</StreamingChannel>
"""


async def test_channel_streams_are_probed_when_the_list_omits_them(fake_client):
    """A channel the list leaves out is asked for one stream at a time."""
    fake_client.documents["Streaming/channels/301"] = SINGLE_STREAM
    hub = HikvisionHub(fake_client)
    await hub.async_setup()

    yard = hub.cameras[3]
    assert yard.main_stream.id == 301
    assert yard.main_stream.codec == "H.265"
    assert yard.main_stream.width == 1920


async def test_channel_without_stream_is_reported(fake_client, caplog):
    """A configured channel with no stream is named in the log, not dropped silently."""
    hub = HikvisionHub(fake_client)
    with caplog.at_level("WARNING"):
        await hub.async_setup()

    assert hub.cameras[3].streams == {}
    assert any("Channel 3" in record.message and "no stream" in record.message for record in caplog.records)


async def test_events_from_triggers_and_capabilities(hub):
    front = hub.cameras[1]
    assert set(front.events) == {"motion", "intrusion", "line_crossing"}
    assert front.events["motion"].url == "ContentMgmt/InputProxy/channels/1/video/motionDetection"
    assert front.events["intrusion"].url == "Smart/FieldDetection/1"
    assert front.events["motion"].notifications == ("center",)

    assert set(hub.cameras[2].events) == {"motion"}


async def test_event_states(hub):
    assert hub.event_states[(1, "motion")] is True
    assert hub.event_states[(1, "intrusion")] is True
    assert hub.event_states[(1, "line_crossing")] is False


async def test_set_event_state_writes_enabled_flag(hub, fake_client):
    spec = hub.cameras[1].events["intrusion"]
    await hub.async_set_event_state(spec, False)

    path, document = fake_client.writes[-1]
    assert path == "Smart/FieldDetection/1"
    assert "<enabled>false</enabled>" in document
    assert hub.event_states[(1, "intrusion")] is False


async def test_storage(hub):
    assert [volume.id for volume in hub.storage] == ["hdd1", "nas1"]
    assert hub.storage[0].kind == "HDD"
    assert hub.storage[0].used_percent == 50.0
    assert hub.storage[1].address == "192.168.1.10"


async def test_outputs_and_holiday(hub, fake_client):
    assert [output.port for output in hub.outputs] == [1]
    assert hub.outputs[0].state == "off"
    assert hub.holiday_enabled is False

    await hub.async_set_output(1, True)
    assert "high" in fake_client.writes[-1][1]
    assert hub.outputs[0].state == "on"

    await hub.async_set_holiday(True)
    assert hub.holiday_enabled is True


async def test_alarm_server_registration(hub, fake_client):
    assert await hub.async_configure_alarm_server("http://homeassistant.local:8123/api/hikvision_isapi/alert") is True

    path, document = fake_client.writes[-1]
    assert path == "Event/notification/httpHosts"
    assert "<url>/api/hikvision_isapi/alert</url>" in document
    assert "<hostName>homeassistant.local</hostName>" in document
    assert "<portNo>8123</portNo>" in document
    assert "<protocolType>HTTP</protocolType>" in document
    assert document.count("<HttpHostNotification>") == 2


async def test_alarm_server_uses_an_ip_when_the_url_has_one(hub, fake_client):
    assert await hub.async_configure_alarm_server("https://192.168.1.10:8443/api/hikvision_isapi/alert") is True

    _, document = fake_client.writes[-1]
    assert "<addressingFormatType>ipaddress</addressingFormatType>" in document
    assert "<ipAddress>192.168.1.10</ipAddress>" in document
    assert "<portNo>8443</portNo>" in document
    assert "<protocolType>HTTPS</protocolType>" in document


async def test_alarm_server_keeps_an_address_it_cannot_split(hub, fake_client):
    assert await hub.async_configure_alarm_server("homeassistant.local:8123/api/hikvision_isapi/alert") is True

    _, document = fake_client.writes[-1]
    assert "<url>homeassistant.local:8123/api/hikvision_isapi/alert</url>" in document


async def test_alarm_server_already_registered(hub, fake_client):
    fake_client.documents["Event/notification/httpHosts"] = fake_client.documents[
        "Event/notification/httpHosts"
    ].replace("/old/hook", "/api/hikvision_isapi/alert")
    await hub.async_configure_alarm_server("http://192.168.1.2:80/api/hikvision_isapi/alert")
    assert not fake_client.writes


async def test_stream_source_and_ptz(hub, fake_client):
    stream = hub.cameras[1].main_stream
    assert hub.stream_source(stream) == "rtsp://admin:secret@192.168.1.100:554/Streaming/channels/101"

    await hub.async_move_ptz(2, 1, 0, 0, 500)
    path, document = fake_client.writes[-1]
    assert path == "PTZCtrl/channels/2/momentary"
    assert "<pan>1</pan>" in document
    assert "<duration>500</duration>" in document


async def test_snapshot(hub):
    assert await hub.async_snapshot(hub.cameras[1].main_stream) == b"\xff\xd8\xff\xe0jpeg"


async def test_resolve_alert(hub):
    from custom_components.hikvision_isapi.models import Alert

    camera, key, port = hub.resolve_alert(Alert(event_type="VMD", state="active", channel=1))
    assert (camera.channel, key, port) == (1, "motion", 0)

    camera, key, _ = hub.resolve_alert(
        Alert(event_type="fielddetection", state="active", serial="DS-2CD2346G2-ISU20200102")
    )
    assert camera.channel == 2
    assert key == "intrusion"

    camera, key, port = hub.resolve_alert(Alert(event_type="IO", state="active", io_port=1))
    assert camera is hub.device_camera
    assert (key, port) == ("alarm_input", 1)


async def test_continuous_ptz_and_stop(hub, fake_client):
    await hub.async_move_ptz(2, 60, 0, 0, 0)
    path, document = fake_client.writes[-1]
    assert path == "PTZCtrl/channels/2/continuous"
    assert "<pan>60</pan>" in document
    assert "Momentary" not in document

    await hub.async_ptz_stop(2)
    path, document = fake_client.writes[-1]
    assert path == "PTZCtrl/channels/2/continuous"
    assert "<pan>0</pan>" in document


async def test_alarm_host_is_remembered(hub, fake_client):
    await hub.async_configure_alarm_server("http://homeassistant.local:8123/api/hikvision_isapi/alert")
    assert hub.alarm_host["protocol_type"] == "HTTP"
    assert hub.alarm_host["address"] == "homeassistant.local"
    assert hub.alarm_host["port_no"] == "8123"
    assert hub.alarm_host["path"] == "/api/hikvision_isapi/alert"
