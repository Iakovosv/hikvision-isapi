"""Shared fixtures: a canned ISAPI device that needs no network."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.hikvision_isapi.const import DOMAIN

pytest_plugins = "pytest_homeassistant_custom_component"

ENTRY_DATA = {
    CONF_HOST: "192.168.1.100",
    CONF_USERNAME: "admin",
    CONF_PASSWORD: "secret",
    "verify_ssl": True,
    "rtsp_port": 554,
    "alarm_server": True,
}

DEVICE_INFO = """<?xml version="1.0" encoding="UTF-8"?>
<DeviceInfo version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <deviceName>Test NVR</deviceName>
  <deviceID>1</deviceID>
  <deviceDescription>NVR</deviceDescription>
  <deviceType>NVR</deviceType>
  <model>DS-7608NXI</model>
  <serialNumber>DS-7608NXI0120260101</serialNumber>
  <macAddress>44-19-b6-00-00-01</macAddress>
  <firmwareVersion>V4.30.000</firmwareVersion>
</DeviceInfo>
"""

PROXY_CHANNELS = """<?xml version="1.0" encoding="UTF-8"?>
<InputProxyChannelList version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <InputProxyChannel>
    <id>1</id>
    <name>Front Door</name>
    <sourceInputPortDescriptor>
      <ipAddress>192.168.1.64</ipAddress>
      <srcInputPort>8000</srcInputPort>
      <proxyProtocol>HIKVISION</proxyProtocol>
      <serialNumber>DS-2CD2146G2-ISU20200101</serialNumber>
      <model>DS-2CD2146G2-ISU</model>
      <firmwareVersion>V5.6.0</firmwareVersion>
    </sourceInputPortDescriptor>
  </InputProxyChannel>
  <InputProxyChannel>
    <id>2</id>
    <name>Driveway</name>
    <sourceInputPortDescriptor>
      <ipAddress>192.168.1.65</ipAddress>
      <serialNumber>DS-2CD2346G2-ISU20200102</serialNumber>
      <model>DS-2CD2346G2-ISU</model>
      <firmwareVersion>V5.6.0</firmwareVersion>
    </sourceInputPortDescriptor>
  </InputProxyChannel>
</InputProxyChannelList>
"""

ANALOG_CHANNELS = """<?xml version="1.0" encoding="UTF-8"?>
<VideoInputChannelList version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <VideoInputChannel>
    <id>3</id>
    <name>Yard</name>
    <resDesc>720P25</resDesc>
  </VideoInputChannel>
</VideoInputChannelList>
"""

STREAMS = """<?xml version="1.0" encoding="UTF-8"?>
<StreamingChannelList version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <StreamingChannel>
    <id>101</id>
    <channelName>Front Door</channelName>
    <enabled>true</enabled>
    <Video>
      <videoCodecType>H.264</videoCodecType>
      <videoResolutionWidth>2688</videoResolutionWidth>
      <videoResolutionHeight>1520</videoResolutionHeight>
      <maxFrameRate>2500</maxFrameRate>
      <enabled>true</enabled>
    </Video>
  </StreamingChannel>
  <StreamingChannel>
    <id>102</id>
    <channelName>Front Door</channelName>
    <enabled>true</enabled>
    <Video>
      <videoCodecType>H.264</videoCodecType>
      <videoResolutionWidth>704</videoResolutionWidth>
      <videoResolutionHeight>576</videoResolutionHeight>
      <maxFrameRate>1500</maxFrameRate>
      <enabled>true</enabled>
    </Video>
  </StreamingChannel>
  <StreamingChannel>
    <id>201</id>
    <channelName>Driveway</channelName>
    <enabled>true</enabled>
    <Video>
      <videoCodecType>H.265</videoCodecType>
      <videoResolutionWidth>1920</videoResolutionWidth>
      <videoResolutionHeight>1080</videoResolutionHeight>
      <maxFrameRate>2000</maxFrameRate>
      <enabled>true</enabled>
    </Video>
  </StreamingChannel>
</StreamingChannelList>
"""

PTZ_CHANNELS = """<?xml version="1.0" encoding="UTF-8"?>
<PTZChannelList version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <PTZChannel>
    <id>2</id>
  </PTZChannel>
</PTZChannelList>
"""

EVENT_TRIGGERS = """<?xml version="1.0" encoding="UTF-8"?>
<EventNotification version="1.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <EventTriggerList>
    <EventTrigger>
      <id>VMD-1</id>
      <eventType>VMD</eventType>
      <videoInputChannelID>1</videoInputChannelID>
      <EventTriggerNotificationList>
        <EventTriggerNotification>
          <id>center</id>
          <notificationMethod>center</notificationMethod>
        </EventTriggerNotification>
      </EventTriggerNotificationList>
    </EventTrigger>
    <EventTrigger>
      <id>VMD-2</id>
      <eventType>VMD</eventType>
      <videoInputChannelID>2</videoInputChannelID>
    </EventTrigger>
    <EventTrigger>
      <id>io-1</id>
      <eventType>IO</eventType>
      <inputIOPortID>1</inputIOPortID>
    </EventTrigger>
  </EventTriggerList>
</EventNotification>
"""

IO_INPUTS = """<?xml version="1.0" encoding="UTF-8"?>
<IOInputPort version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <id>1</id>
  <enabled>true</enabled>
  <name>Alarm Input 1</name>
</IOInputPort>
"""

CHANNEL_CAPABILITIES = """<?xml version="1.0" encoding="UTF-8"?>
<ChannelEventCapList version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <ChannelEventCap>
    <channelID>1</channelID>
    <eventType opt="motionDetection,fieldDetection,lineDetection">motionDetection</eventType>
  </ChannelEventCap>
  <ChannelEventCap>
    <channelID>2</channelID>
    <eventType opt="motionDetection">motionDetection</eventType>
  </ChannelEventCap>
</ChannelEventCapList>
"""

FIELD_DETECTION = """<?xml version="1.0" encoding="UTF-8"?>
<FieldDetection version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <enabled>true</enabled>
  <normalizedScreenSize><normalizedScreenWidth>1000</normalizedScreenWidth></normalizedScreenSize>
</FieldDetection>
"""

LINE_DETECTION = """<?xml version="1.0" encoding="UTF-8"?>
<LineDetection version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <enabled>false</enabled>
</LineDetection>
"""

MOTION_DETECTION = """<?xml version="1.0" encoding="UTF-8"?>
<MotionDetection version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <enabled>true</enabled>
  <MotionDetectionLayout><sensitivityLevel>60</sensitivityLevel></MotionDetectionLayout>
</MotionDetection>
"""

STORAGE = """<?xml version="1.0" encoding="UTF-8"?>
<Storage version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <hdd id="1">
    <hddName>HDD1</hddName>
    <status>ok</status>
    <capacity>1907729</capacity>
    <freeSpace>953000</freeSpace>
  </hdd>
  <nas id="1">
    <nasName>NAS1</nasName>
    <ipAddress>192.168.1.10</ipAddress>
    <status>ok</status>
    <capacity>1000000</capacity>
    <freeSpace>400000</freeSpace>
  </nas>
</Storage>
"""

IO_OUTPUTS = """<?xml version="1.0" encoding="UTF-8"?>
<IOOutputPortList version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <IOOutputPort>
    <id>1</id>
    <name>Alarm Out 1</name>
    <IOState>off</IOState>
  </IOOutputPort>
</IOOutputPortList>
"""

HOLIDAYS = """<?xml version="1.0" encoding="UTF-8"?>
<Holiday version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <enabled>false</enabled>
  <holidayMode>continuous</holidayMode>
</Holiday>
"""

HTTP_HOSTS = """<?xml version="1.0" encoding="UTF-8"?>
<HttpHostNotificationList version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <HttpHostNotification>
    <id>1</id>
    <url>/old/hook</url>
    <protocolType>HTTP</protocolType>
    <parameterFormatType>XML</parameterFormatType>
    <addressingFormatType>ipaddress</addressingFormatType>
    <ipAddress>192.168.1.2</ipAddress>
    <portNo>80</portNo>
    <httpAuthenticationMethod>none</httpAuthenticationMethod>
  </HttpHostNotification>
</HttpHostNotificationList>
"""

ALERT_DOCUMENT = """<?xml version="1.0" encoding="UTF-8"?>
<EventNotificationAlert version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <ipAddress>192.168.1.64</ipAddress>
  <channelID>1</channelID>
  <dateTime>2026-11-30T10:00:00+02:00</dateTime>
  <eventType>VMD</eventType>
  <eventState>active</eventState>
  <macAddress>44:19:b6:00:00:02</macAddress>
  <Extensions><serialNumber>DS-2CD2146G2-ISU20200101</serialNumber></Extensions>
</EventNotificationAlert>
"""

ALARM_INPUT_DOCUMENT = """<?xml version="1.0" encoding="UTF-8"?>
<EventNotificationAlert version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
  <ipAddress>192.168.1.100</ipAddress>
  <dateTime>2026-11-30T10:00:00+02:00</dateTime>
  <eventType>IO</eventType>
  <eventState>active</eventState>
  <inputIOPortID>1</inputIOPortID>
  <macAddress>44:19:b6:00:00:01</macAddress>
  <Extensions><serialNumber>DS-7608NXI0120260101</serialNumber></Extensions>
</EventNotificationAlert>
"""


class FakeClient:
    """Stands in for IsapiClient with canned documents."""

    def __init__(self, *args, **kwargs) -> None:
        """Accept the real constructor signature."""
        self.hass = args[0] if args else kwargs.get("hass")
        self.host = args[1] if len(args) > 1 else kwargs.get("host", "http://192.168.1.100")
        self.username = "admin"
        self.password = "secret"
        self.locked = False
        self.reject_hosts = False
        self.writes: list[tuple[str, str]] = []
        self.documents: dict[str, str] = {
            "System/deviceInfo": DEVICE_INFO,
            "ContentMgmt/InputProxy/channels": PROXY_CHANNELS,
            "System/Video/inputs/channels": ANALOG_CHANNELS,
            "Streaming/channels": STREAMS,
            "PTZCtrl/channels": PTZ_CHANNELS,
            "Event/triggers": EVENT_TRIGGERS,
            "Event/channels/capabilities": CHANNEL_CAPABILITIES,
            "Event/triggers/FieldDetection-1": FIELD_DETECTION,
            "Event/triggers/LineDetection-1": LINE_DETECTION,
            "ContentMgmt/InputProxy/channels/1/video/motionDetection": MOTION_DETECTION,
            "ContentMgmt/InputProxy/channels/2/video/motionDetection": MOTION_DETECTION,
            "Smart/FieldDetection/1": FIELD_DETECTION,
            "Smart/LineDetection/1": LINE_DETECTION,
            "ContentMgmt/Storage": STORAGE,
            "System/IO/outputs": IO_OUTPUTS,
            "System/IO/inputs/1": IO_INPUTS,
            "System/Holidays": HOLIDAYS,
            "Event/notification/httpHosts": HTTP_HOSTS,
        }

    async def get(self, path: str, **params: str) -> dict:
        from custom_components.hikvision_isapi.api import IsapiError
        from custom_components.hikvision_isapi.xmlutil import load

        document = self.documents.get(path)
        if document is None:
            lowered = {key.lower(): value for key, value in self.documents.items()}
            document = lowered.get(path.lower())
        if document is None:
            raise IsapiError(f"no canned response for {path}")
        return load(document)

    async def get_text(self, path: str) -> str:
        lowered = {key.lower(): value for key, value in self.documents.items()}
        return lowered[path.lower()]

    async def get_bytes(self, path: str, **params: str) -> bytes:
        return b"\xff\xd8\xff\xe0jpeg"

    async def put(self, path: str, data: str) -> dict:
        from custom_components.hikvision_isapi.api import IsapiError

        self.writes.append((path, data))
        if self.reject_hosts and path.lower() == "event/notification/httphosts":
            raise IsapiError("device refused the change")
        self.documents[path] = data
        return {}

    def path_url(self, path: str) -> str:
        return f"{self.host}/ISAPI/{path.lstrip('/')}"

    async def request(self, method: str, path: str, payload: str | None = None) -> str:
        cleaned = path.strip().lstrip("/")
        if cleaned.lower().startswith("isapi/"):
            cleaned = cleaned[6:]
        if method.upper() == "GET":
            return await self.get_text(cleaned)
        self.writes.append((cleaned, payload or ""))
        return "<ResponseStatus><statusCode>1</statusCode></ResponseStatus>"

    async def probe(self) -> dict:
        return await self.get("System/deviceInfo")

    async def close(self) -> None:
        return None


@pytest.fixture
def fake_client() -> FakeClient:
    """Return a fake device."""
    return FakeClient(None, "http://192.168.1.100")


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
