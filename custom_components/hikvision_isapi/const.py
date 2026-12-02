"""Constants for the Hikvision ISAPI integration."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from homeassistant.components.binary_sensor import BinarySensorDeviceClass

DOMAIN: Final = "hikvision_isapi"

CONF_ALARM_SERVER: Final = "alarm_server"
CONF_ALERT_URL: Final = "alert_url"
CONF_RTSP_PORT: Final = "rtsp_port"

DEFAULT_RTSP_PORT: Final = 554
DEFAULT_TIMEOUT: Final = 20
DEFAULT_SCAN_INTERVAL: Final = 60
ALERT_CLEAR_SECONDS: Final = 10
UNLOAD_TIMEOUT: Final = 10

ALERT_PATH: Final = "/api/hikvision_isapi/alert"
EVENT_FIRED: Final = f"{DOMAIN}_event"

MANUFACTURER: Final = "Hikvision"

FAMILY_BASIC: Final = "basic"
FAMILY_SMART: Final = "smart"
FAMILY_IO: Final = "io"
FAMILY_PIR: Final = "pir"
FAMILY_THERMAL: Final = "thermal"


@dataclass(frozen=True, kw_only=True)
class EventKind:
    """One detection type this integration exposes as entities."""

    key: str
    label: str
    slug: str
    family: str
    device_class: BinarySensorDeviceClass
    aliases: tuple[str, ...]


EVENT_KINDS: Final[tuple[EventKind, ...]] = (
    EventKind(
        key="motion",
        label="Motion",
        slug="motionDetection",
        family=FAMILY_BASIC,
        device_class=BinarySensorDeviceClass.MOTION,
        aliases=("vmd", "vmdhumanvehicle", "motiondetection"),
    ),
    EventKind(
        key="tamper",
        label="Video Tampering",
        slug="tamperDetection",
        family=FAMILY_BASIC,
        device_class=BinarySensorDeviceClass.TAMPER,
        aliases=("tamperdetection", "shelteralarm"),
    ),
    EventKind(
        key="video_loss",
        label="Video Loss",
        slug="videoLoss",
        family=FAMILY_BASIC,
        device_class=BinarySensorDeviceClass.PROBLEM,
        aliases=("videoloss",),
    ),
    EventKind(
        key="scene_change",
        label="Scene Change",
        slug="SceneChangeDetection",
        family=FAMILY_SMART,
        device_class=BinarySensorDeviceClass.TAMPER,
        aliases=("scenechangedetection",),
    ),
    EventKind(
        key="intrusion",
        label="Intrusion",
        slug="FieldDetection",
        family=FAMILY_SMART,
        device_class=BinarySensorDeviceClass.MOTION,
        aliases=("fielddetection",),
    ),
    EventKind(
        key="line_crossing",
        label="Line Crossing",
        slug="LineDetection",
        family=FAMILY_SMART,
        device_class=BinarySensorDeviceClass.MOTION,
        aliases=("linedetection",),
    ),
    EventKind(
        key="region_entrance",
        label="Region Entrance",
        slug="regionEntrance",
        family=FAMILY_SMART,
        device_class=BinarySensorDeviceClass.MOTION,
        aliases=("regionentrance",),
    ),
    EventKind(
        key="region_exiting",
        label="Region Exiting",
        slug="regionExiting",
        family=FAMILY_SMART,
        device_class=BinarySensorDeviceClass.MOTION,
        aliases=("regionexiting",),
    ),
    EventKind(
        key="alarm_input",
        label="Alarm Input",
        slug="inputs",
        family=FAMILY_IO,
        device_class=BinarySensorDeviceClass.MOTION,
        aliases=("io",),
    ),
    EventKind(
        key="pir",
        label="PIR",
        slug="WLAlarm/PIR",
        family=FAMILY_PIR,
        device_class=BinarySensorDeviceClass.MOTION,
        aliases=("pir",),
    ),
    EventKind(
        key="thermometry",
        label="Thermometry",
        slug="thermometry/basicParam",
        family=FAMILY_THERMAL,
        device_class=BinarySensorDeviceClass.HEAT,
        aliases=("thermometry",),
    ),
)

EVENT_KIND_BY_KEY: Final = {kind.key: kind for kind in EVENT_KINDS}

EVENT_KIND_BY_ALIAS: Final = {alias: kind for kind in EVENT_KINDS for alias in (*kind.aliases, kind.key)}

STREAM_LABELS: Final = {1: "Main Stream", 2: "Sub Stream", 3: "Third Stream", 4: "Transcoded Stream"}

# Detections that belong to the device itself (alarm inputs) have no camera
# channel; they are gathered under this stand-in channel.
DEVICE_CHANNEL: Final = 0
