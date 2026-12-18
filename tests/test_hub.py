"""Discovery and control logic, exercised against a canned device."""

from __future__ import annotations

import pytest

from custom_components.hikvision_isapi.api import IsapiForbiddenError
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


async def test_a_channel_without_a_stream_still_gets_a_camera(fake_client, caplog):
    """A listed channel keeps its camera, on the stream address it usually has."""
    hub = HikvisionHub(fake_client)
    with caplog.at_level("WARNING"):
        await hub.async_setup()

    yard = hub.cameras[3]
    assert yard.main_stream.id == 301
    assert yard.main_stream.name == "Yard"
    assert any("assuming" in record.message and "Channel 3" in record.message for record in caplog.records)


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


async def test_a_snapshot_asks_for_the_size_the_frontend_wants(hub, fake_client):
    await hub.async_snapshot(hub.cameras[1].main_stream, width=320, height=180)
    _, params = fake_client.bytes_requests[-1]
    assert params == {"videoResolutionWidth": "320", "videoResolutionHeight": "180"}


async def test_a_snapshot_falls_back_to_the_stream_size(hub, fake_client):
    stream = hub.cameras[1].main_stream
    fake_client.fail_next_bytes = 2

    assert await hub.async_snapshot(stream, width=320, height=180) == b"\xff\xd8\xff\xe0jpeg"
    _, params = fake_client.bytes_requests[-1]
    assert params == {
        "videoResolutionWidth": str(stream.width),
        "videoResolutionHeight": str(stream.height),
    }


async def test_a_failed_snapshot_keeps_the_last_still(hub, fake_client):
    from custom_components.hikvision_isapi.camera import CameraView
    from custom_components.hikvision_isapi.runtime import HikvisionRuntime

    camera = hub.cameras[1]
    runtime = HikvisionRuntime(hub=hub, coordinator=None, root_device_id="root", entry_id="entry")
    view = CameraView(runtime, camera, camera.main_stream)

    first = await view.async_camera_image()
    assert first == b"\xff\xd8\xff\xe0jpeg"

    fake_client.fail_next_bytes = 10
    assert await view.async_camera_image() == first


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


DVR_PROXY = """<?xml version="1.0" encoding="UTF-8"?>
<InputProxyChannelList version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <InputProxyChannel>
    <id>1</id>
    <dvrChannel>33</dvrChannel>
    <name>Back Yard</name>
    <sourceInputPortDescriptor>
      <ipAddress>192.168.1.70</ipAddress>
      <serialNumber>DS-2CD2146G2-ISU20200700</serialNumber>
    </sourceInputPortDescriptor>
  </InputProxyChannel>
</InputProxyChannelList>
"""

DVR_STREAMS = """<?xml version="1.0" encoding="UTF-8"?>
<StreamingChannelList version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <StreamingChannel>
    <id>3301</id>
    <channelName>Back Yard</channelName>
    <Video>
      <videoCodecType>H.265</videoCodecType>
      <videoResolutionWidth>1920</videoResolutionWidth>
      <videoResolutionHeight>1080</videoResolutionHeight>
      <maxFrameRate>2500</maxFrameRate>
    </Video>
  </StreamingChannel>
</StreamingChannelList>
"""

GARAGE_STREAMS = """<?xml version="1.0" encoding="UTF-8"?>
<StreamingChannelList version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <StreamingChannel>
    <id>401</id>
    <channelName>Garage</channelName>
    <Video>
      <videoCodecType>H.264</videoCodecType>
      <videoResolutionWidth>1280</videoResolutionWidth>
      <videoResolutionHeight>720</videoResolutionHeight>
      <maxFrameRate>2000</maxFrameRate>
    </Video>
  </StreamingChannel>
</StreamingChannelList>
"""

STANDALONE_INFO = """<?xml version="1.0" encoding="UTF-8"?>
<DeviceInfo version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <deviceName>Yard Camera</deviceName>
  <deviceType>IPCamera</deviceType>
  <model>DS-2CD2146G2-ISU</model>
  <serialNumber>DS-2CD2146G2-ISU20200999</serialNumber>
  <firmwareVersion>V5.6.0</firmwareVersion>
</DeviceInfo>
"""

RECORDER_CAPABILITIES = """<?xml version="1.0" encoding="UTF-8"?>
<DeviceCap version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <isSupportInputProxy>true</isSupportInputProxy>
</DeviceCap>
"""

EMPTY_PROXY = """<?xml version="1.0" encoding="UTF-8"?>
<InputProxyChannelList version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
</InputProxyChannelList>
"""

NO_CHANNELS = """<?xml version="1.0" encoding="UTF-8"?>
<VideoInputChannelList version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
</VideoInputChannelList>
"""

ANONYMOUS_PROXY = """<?xml version="1.0" encoding="UTF-8"?>
<InputProxyChannelList version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <InputProxyChannel>
    <name>Nameless</name>
  </InputProxyChannel>
</InputProxyChannelList>
"""


DVR_AS_IPC_INFO = """<?xml version="1.0" encoding="UTF-8"?>
<DeviceInfo version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <deviceName>Embedded Net DVR</deviceName>
  <deviceType>IPC</deviceType>
  <model>DS-7204HQHI-K1</model>
  <serialNumber>DS-7204HQHI-K10420200327</serialNumber>
  <firmwareVersion>V4.25.001</firmwareVersion>
</DeviceInfo>
"""

FOUR_INPUT_CAPABILITIES = """<?xml version="1.0" encoding="UTF-8"?>
<DeviceCap version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <SysCap>
    <VideoCap>
      <videoInputPortNums>4</videoInputPortNums>
    </VideoCap>
  </SysCap>
  <RacmCap>
    <inputProxyNums>0</inputProxyNums>
  </RacmCap>
</DeviceCap>
"""

TWO_ANALOG_CHANNELS = """<?xml version="1.0" encoding="UTF-8"?>
<VideoInputChannelList version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <VideoInputChannel>
    <id>1</id>
    <name>Gate</name>
    <resDesc>1080P25</resDesc>
  </VideoInputChannel>
  <VideoInputChannel>
    <id>2</id>
    <name>Yard</name>
    <resDesc>1080P25</resDesc>
  </VideoInputChannel>
</VideoInputChannelList>
"""

FIRST_CHANNEL_STREAMS = """<?xml version="1.0" encoding="UTF-8"?>
<StreamingChannelList version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <StreamingChannel>
    <id>101</id>
    <channelName>101</channelName>
    <Video>
      <videoCodecType>H.265</videoCodecType>
      <videoResolutionWidth>1920</videoResolutionWidth>
      <videoResolutionHeight>1080</videoResolutionHeight>
      <maxFrameRate>1500</maxFrameRate>
    </Video>
  </StreamingChannel>
  <StreamingChannel>
    <id>102</id>
    <channelName>102</channelName>
    <Video>
      <videoCodecType>H.264</videoCodecType>
      <videoResolutionWidth>960</videoResolutionWidth>
      <videoResolutionHeight>576</videoResolutionHeight>
      <maxFrameRate>1200</maxFrameRate>
    </Video>
  </StreamingChannel>
</StreamingChannelList>
"""


DVR_CAPABILITIES = """<?xml version="1.0" encoding="UTF-8"?>
<DeviceCap version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <SysCap>
    <VideoCap>
      <videoInputPortNums>4</videoInputPortNums>
    </VideoCap>
    <IOCap>
      <IOInputPortNums>4</IOInputPortNums>
      <IOOutputPortNums>1</IOOutputPortNums>
    </IOCap>
  </SysCap>
  <RacmCap>
    <inputProxyNums>0</inputProxyNums>
  </RacmCap>
</DeviceCap>
"""

OUTPUT_STATUS = """<?xml version="1.0" encoding="UTF-8"?>
<IOPortData version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <outputState>high</outputState>
</IOPortData>
"""


async def test_outputs_fall_back_to_the_capability_count(fake_client):
    """A device that will not list its outputs still declares how many it has."""
    fake_client.documents["System/capabilities"] = DVR_CAPABILITIES
    fake_client.documents.pop("System/IO/outputs", None)
    fake_client.documents["System/IO/outputs/1/status"] = OUTPUT_STATUS

    hub = HikvisionHub(fake_client)
    await hub.async_setup()

    assert hub.io_ports == {"inputs": 4, "outputs": 1}
    assert [output.port for output in hub.outputs] == [1]
    assert hub.outputs[0].state == "on"


async def test_a_dvr_that_calls_itself_ipc_still_lists_its_channels(fake_client):
    """Four video inputs make a recorder, whatever deviceType claims."""
    fake_client.documents["System/deviceInfo"] = DVR_AS_IPC_INFO
    fake_client.documents["System/capabilities"] = FOUR_INPUT_CAPABILITIES
    fake_client.documents["ContentMgmt/InputProxy/channels"] = EMPTY_PROXY
    fake_client.documents["System/Video/inputs/channels"] = TWO_ANALOG_CHANNELS
    fake_client.documents["Streaming/channels"] = FIRST_CHANNEL_STREAMS

    hub = HikvisionHub(fake_client)
    await hub.async_setup()

    assert hub.identity.is_recorder is True
    assert hub.input_ports == {"analog": 4, "proxy": 0}
    assert sorted(hub.cameras) == [1, 2]
    assert hub.cameras[1].name == "Gate"
    assert hub.cameras[1].main_stream.id == 101
    assert hub.cameras[2].name == "Yard"
    assert hub.cameras[2].main_stream.id == 201


async def test_proxy_channel_follows_the_streamed_channel(fake_client):
    """A recorder that numbers proxy entries by position still gets its channel."""
    fake_client.documents["ContentMgmt/InputProxy/channels"] = DVR_PROXY
    fake_client.documents["System/Video/inputs/channels"] = NO_CHANNELS
    fake_client.documents["Streaming/channels"] = DVR_STREAMS

    hub = HikvisionHub(fake_client)
    await hub.async_setup()

    assert sorted(hub.cameras) == [33]
    assert hub.cameras[33].name == "Back Yard"
    assert hub.cameras[33].main_stream.id == 3301


async def test_a_streamed_channel_missing_from_the_lists_becomes_a_camera(fake_client):
    fake_client.documents["ContentMgmt/InputProxy/channels"] = EMPTY_PROXY
    fake_client.documents["System/capabilities"] = RECORDER_CAPABILITIES
    fake_client.documents["System/Video/inputs/channels"] = NO_CHANNELS
    fake_client.documents["Streaming/channels"] = GARAGE_STREAMS

    hub = HikvisionHub(fake_client)
    await hub.async_setup()

    assert sorted(hub.cameras) == [4]
    assert hub.cameras[4].name == "Garage"
    assert hub.cameras[4].serial == "DS-7608NXI0120260101-S4"
    assert hub.cameras[4].main_stream.id == 401


CLASHING_PROXY = """<?xml version="1.0" encoding="UTF-8"?>
<InputProxyChannelList version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <InputProxyChannel>
    <id>1</id>
    <name>First</name>
  </InputProxyChannel>
  <InputProxyChannel>
    <id>1</id>
    <name>Second</name>
  </InputProxyChannel>
</InputProxyChannelList>
"""


async def test_two_channels_with_the_same_number_are_reported(fake_client, caplog):
    fake_client.documents["ContentMgmt/InputProxy/channels"] = CLASHING_PROXY
    fake_client.documents["System/Video/inputs/channels"] = NO_CHANNELS

    hub = HikvisionHub(fake_client)
    with caplog.at_level("WARNING"):
        await hub.async_setup()

    assert hub.cameras[1].name == "First"
    assert any("claim channel 1" in record.message for record in caplog.records)


async def test_a_proxy_channel_without_a_number_is_reported(fake_client, caplog):
    fake_client.documents["ContentMgmt/InputProxy/channels"] = ANONYMOUS_PROXY
    fake_client.documents["System/Video/inputs/channels"] = NO_CHANNELS
    fake_client.documents["Streaming/channels"] = GARAGE_STREAMS

    hub = HikvisionHub(fake_client)
    await hub.async_setup()

    assert sorted(hub.cameras) == [4]
    assert "carries no channel number" in caplog.text


SPARE_CHANNEL_PROXY = """<?xml version="1.0" encoding="UTF-8"?>
<InputProxyChannelList version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <InputProxyChannel>
    <id>1</id>
    <name>Front Door</name>
  </InputProxyChannel>
  <InputProxyChannel>
    <id>2</id>
    <name>Driveway</name>
  </InputProxyChannel>
  <InputProxyChannel>
    <id>3</id>
    <name>Spare</name>
  </InputProxyChannel>
</InputProxyChannelList>
"""


async def test_a_channel_the_device_does_not_support_is_not_a_camera(fake_client, caplog):
    """A recorder that keeps a spare slot answers notSupport for it, and it is not a camera."""
    fake_client.documents["ContentMgmt/InputProxy/channels"] = SPARE_CHANNEL_PROXY
    fake_client.documents["System/Video/inputs/channels"] = NO_CHANNELS
    fake_client.unsupported = {
        "Streaming/channels/301",
        "Streaming/channels/302",
        "Streaming/channels/303",
    }

    hub = HikvisionHub(fake_client)
    with caplog.at_level("WARNING"):
        await hub.async_setup()

    assert sorted(hub.cameras) == [1, 2]
    assert "assuming" not in caplog.text


async def test_a_channel_that_stays_silent_is_kept(fake_client, caplog):
    """Firmware that does not answer for a channel keeps the fallback: the camera stays."""
    fake_client.documents["ContentMgmt/InputProxy/channels"] = SPARE_CHANNEL_PROXY
    fake_client.documents["System/Video/inputs/channels"] = NO_CHANNELS

    hub = HikvisionHub(fake_client)
    with caplog.at_level("WARNING"):
        await hub.async_setup()

    assert sorted(hub.cameras) == [1, 2, 3]
    assert hub.cameras[3].main_stream.id == 301
    assert "assuming Streaming/channels/301" in caplog.text


async def test_a_standalone_camera_ignores_extra_stream_channels(fake_client):
    fake_client.documents["System/deviceInfo"] = STANDALONE_INFO
    fake_client.documents["ContentMgmt/InputProxy/channels"] = EMPTY_PROXY
    fake_client.documents["Streaming/channels"] = GARAGE_STREAMS

    hub = HikvisionHub(fake_client)
    await hub.async_setup()

    assert sorted(hub.cameras) == [1]


def test_a_bare_stream_id_is_a_channel_with_one_stream():
    stream = HikvisionHub._stream({"id": "3", "channelName": "Yard"})

    assert (stream.channel, stream.index) == (3, 1)
    assert stream.name == "Yard"


async def test_removing_the_only_alert_host_clears_the_list(fake_client):
    hub = HikvisionHub(fake_client)
    url = "http://homeassistant.local:8123/api/hikvision_isapi/alert"
    fake_client.documents["Event/notification/httpHosts"] = (
        '<HttpHostNotificationList version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema"></HttpHostNotificationList>'
    )

    assert await hub.async_configure_alarm_server(url) is True
    assert hub.alert_host_registered is True

    assert await hub.async_remove_alarm_host(url) is True
    assert hub.alert_host_registered is False
    assert "<HttpHostNotification>" not in fake_client.documents["Event/notification/httpHosts"]


async def test_a_device_with_one_slot_takes_a_replacement(fake_client):
    """Firmware that keeps a single alert host refuses a second entry, not an edit."""
    url = "http://homeassistant.local:8123/api/hikvision_isapi/alert"
    fake_client.host_limit = 1
    fake_client.documents["Event/notification/httpHosts"] = """<HttpHostNotificationList version="2.0">
  <HttpHostNotification>
    <id>1</id><url>/</url><protocolType>HTTP</protocolType>
    <parameterFormatType>XML</parameterFormatType><addressingFormatType>ipaddress</addressingFormatType>
    <ipAddress>0.0.0.0</ipAddress><portNo>80</portNo>
    <httpAuthenticationMethod>none</httpAuthenticationMethod>
  </HttpHostNotification>
</HttpHostNotificationList>"""
    hub = HikvisionHub(fake_client)

    assert await hub.async_configure_alarm_server(url) is True

    _, document = fake_client.writes[-1]
    assert document.count("<HttpHostNotification>") == 1
    assert "<id>1</id>" in document
    assert "<url>/api/hikvision_isapi/alert</url>" in document
    assert "<hostName>homeassistant.local</hostName>" in document
    assert hub.alert_host_registered is True
    assert hub.alarm_host["path"] == "/api/hikvision_isapi/alert"


async def test_a_403_on_a_second_entry_is_a_full_slot_not_a_permission_failure(fake_client):
    """The DS-7608NXI-K2 answers the extra entry with 403 and invalidOperation."""
    url = "http://192.168.1.10:8123/api/hikvision_isapi/alert"
    fake_client.refuse_extra_hosts = True
    fake_client.documents["Event/notification/httpHosts"] = """<HttpHostNotificationList version="2.0">
  <HttpHostNotification>
    <id>3</id><url>/</url><protocolType>HTTP</protocolType>
    <parameterFormatType>XML</parameterFormatType><addressingFormatType>ipaddress</addressingFormatType>
    <ipAddress>0.0.0.0</ipAddress><portNo>80</portNo>
    <httpAuthenticationMethod>none</httpAuthenticationMethod>
  </HttpHostNotification>
</HttpHostNotificationList>"""
    hub = HikvisionHub(fake_client)

    assert await hub.async_configure_alarm_server(url) is True
    assert hub.alert_host_registered is True
    assert "<id>3</id>" in fake_client.documents["Event/notification/httpHosts"]
    assert "<ipAddress>192.168.1.10</ipAddress>" in fake_client.documents["Event/notification/httpHosts"]


async def test_a_live_entry_of_another_tool_is_not_taken_without_asking(fake_client):
    """On a one-slot device the entry may belong to something that still works."""
    url = "http://192.168.1.10:8123/api/hikvision_isapi/alert"
    fake_client.refuse_extra_hosts = True
    hub = HikvisionHub(fake_client)

    assert await hub.async_configure_alarm_server(url) is False
    assert hub.alert_host_registered is False
    assert hub.alert_slot_taken_by == {"address": "192.168.1.2", "path": "/old/hook"}
    assert len(fake_client.writes) == 1


async def test_taking_the_slot_replaces_the_entry_that_held_it(fake_client):
    """What the repair asks for, once the user agrees."""
    url = "http://192.168.1.10:8123/api/hikvision_isapi/alert"
    fake_client.refuse_extra_hosts = True
    hub = HikvisionHub(fake_client)

    assert await hub.async_take_over_alert_host(url) is True
    document = fake_client.documents["Event/notification/httpHosts"]
    assert "<url>/old/hook</url>" not in document
    assert "<id>1</id>" in document
    assert hub.alert_host_registered is True
    assert hub.alert_slot_taken_by is None


async def test_a_forbidden_write_is_not_retried_as_a_replacement(fake_client):
    """A missing permission must not be answered by overwriting somebody else's host."""
    fake_client.forbid_hosts = True
    hub = HikvisionHub(fake_client)

    with pytest.raises(IsapiForbiddenError):
        await hub.async_configure_alarm_server("http://homeassistant.local:8123/api/hikvision_isapi/alert")

    assert len(fake_client.writes) == 1


async def test_a_placeholder_is_given_up_before_another_tool_s_host(fake_client):
    """A host that posts nowhere is the one to overwrite, not somebody's real one."""
    url = "http://homeassistant.local:8123/api/hikvision_isapi/alert"
    fake_client.host_limit = 2
    fake_client.documents["Event/notification/httpHosts"] = """<HttpHostNotificationList version="2.0">
  <HttpHostNotification>
    <id>1</id><url>/other/tool</url><protocolType>HTTP</protocolType>
    <parameterFormatType>XML</parameterFormatType><addressingFormatType>ipaddress</addressingFormatType>
    <ipAddress>192.168.1.9</ipAddress><portNo>8123</portNo>
    <httpAuthenticationMethod>none</httpAuthenticationMethod>
  </HttpHostNotification>
  <HttpHostNotification>
    <id>2</id><url>/</url><protocolType>HTTP</protocolType>
    <parameterFormatType>XML</parameterFormatType><addressingFormatType>ipaddress</addressingFormatType>
    <ipAddress>0.0.0.0</ipAddress><portNo>80</portNo>
    <httpAuthenticationMethod>none</httpAuthenticationMethod>
  </HttpHostNotification>
</HttpHostNotificationList>"""
    hub = HikvisionHub(fake_client)

    assert await hub.async_configure_alarm_server(url) is True

    _, document = fake_client.writes[-1]
    assert document.count("<HttpHostNotification>") == 2
    assert "<url>/other/tool</url>" in document
    assert "<url>/api/hikvision_isapi/alert</url>" in document
    assert "<id>2</id>" in document
    assert "<ipAddress>0.0.0.0</ipAddress>" not in document


async def test_removing_the_last_host_leaves_a_placeholder_when_the_list_must_not_be_empty(fake_client):
    """A device that refuses an empty list gets an entry that posts nowhere instead."""
    url = "http://homeassistant.local:8123/api/hikvision_isapi/alert"
    fake_client.host_limit = 1
    fake_client.documents["Event/notification/httpHosts"] = (
        '<HttpHostNotificationList version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">'
        "</HttpHostNotificationList>"
    )
    hub = HikvisionHub(fake_client)

    assert await hub.async_configure_alarm_server(url) is True
    assert await hub.async_remove_alarm_host(url) is True

    assert hub.alert_host_registered is False
    _, document = fake_client.writes[-1]
    assert document.count("<HttpHostNotification>") == 1
    assert "<id>1</id>" in document
    assert "<ipAddress>0.0.0.0</ipAddress>" in document
    assert "<url>/</url>" in document
    assert "hikvision_isapi" not in document


async def test_ptz_channel_says_which_axes_it_has(fake_client):
    fake_client.documents["PTZCtrl/channels"] = """<?xml version="1.0" encoding="UTF-8"?>
<PTZChannelList version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <PTZChannel>
    <id>2</id>
    <enabled>true</enabled>
    <panSupport>true</panSupport>
    <tiltSupport>false</tiltSupport>
    <zoomSupport>false</zoomSupport>
  </PTZChannel>
</PTZChannelList>
"""
    hub = HikvisionHub(fake_client)
    await hub.async_setup()

    camera = hub.cameras[2]
    assert camera.ptz is True
    assert camera.ptz_pan is True
    assert camera.ptz_tilt is False
    assert camera.ptz_zoom is False


async def test_disabled_ptz_channel_is_not_a_ptz_camera(fake_client):
    fake_client.documents["PTZCtrl/channels"] = """<?xml version="1.0" encoding="UTF-8"?>
<PTZChannelList version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <PTZChannel>
    <id>2</id>
    <enabled>false</enabled>
  </PTZChannel>
</PTZChannelList>
"""
    hub = HikvisionHub(fake_client)
    await hub.async_setup()

    assert hub.cameras[2].ptz is False


async def test_presets_are_read_by_number(hub, fake_client):
    fake_client.documents["PTZCtrl/channels/2/presets"] = """<?xml version="1.0" encoding="UTF-8"?>
<PTZPresetList version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <PTZPreset>
    <id>1</id>
    <presetName>Gate</presetName>
  </PTZPreset>
  <PTZPreset>
    <id>7</id>
    <presetName>Parking</presetName>
  </PTZPreset>
</PTZPresetList>
"""

    assert await hub.async_presets(2) == {1: "Gate", 7: "Parking"}


async def test_presets_answer_with_nothing_when_the_device_refuses(hub):
    assert await hub.async_presets(3) == {}


async def test_an_accepted_empty_list_that_changes_nothing_leaves_a_placeholder(fake_client):
    """The DS-7608NXI-K2 answers statusCode 1 to an empty list and keeps the entry."""
    url = "http://192.168.1.10:8123/api/hikvision_isapi/alert"
    fake_client.ignore_empty_list = True
    fake_client.documents["Event/notification/httpHosts"] = """<HttpHostNotificationList version="2.0">
  <HttpHostNotification>
    <id>1</id><url>/api/hikvision_isapi/alert</url><protocolType>HTTP</protocolType>
    <parameterFormatType>XML</parameterFormatType><addressingFormatType>ipaddress</addressingFormatType>
    <ipAddress>192.168.1.10</ipAddress><portNo>8123</portNo>
    <httpAuthenticationMethod>none</httpAuthenticationMethod>
  </HttpHostNotification>
</HttpHostNotificationList>"""
    hub = HikvisionHub(fake_client)
    assert await hub.async_configure_alarm_server(url) is True

    assert await hub.async_remove_alarm_host(url) is True
    assert hub.alert_host_registered is False

    document = fake_client.documents["Event/notification/httpHosts"]
    assert "<ipAddress>0.0.0.0</ipAddress>" in document, "the placeholder frees the slot"
    assert "192.168.1.10" not in document
