"""Diagnostic sensors: storage volumes and stream codecs."""

from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .entity import CameraScoped, RootScoped
from .models import Camera as CameraModel
from .models import StorageVolume, Stream
from .runtime import HikvisionRuntime

PARALLEL_UPDATES = 0

ALARM_HOST_FIELDS = {
    "protocol_type": ("Alarm server protocol", "mdi:protocol"),
    "address": ("Alarm server address", "mdi:ip-network"),
    "port_no": ("Alarm server port", "mdi:ip-network"),
    "path": ("Alarm server path", "mdi:link"),
}


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    """Create storage and codec sensors."""
    runtime: HikvisionRuntime = entry.runtime_data
    entities: list[SensorEntity] = [VolumeSensor(runtime, volume) for volume in runtime.hub.storage]
    if runtime.hub.alarm_host:
        entities.extend(AlarmHostSensor(runtime, field) for field in ALARM_HOST_FIELDS)
    entities.extend(
        CodecSensor(runtime, camera, stream)
        for camera in runtime.hub.cameras.values()
        for stream in camera.streams.values()
        if stream.index <= 2
    )
    async_add_entities(entities)


class VolumeSensor(RootScoped, CoordinatorEntity, SensorEntity):
    """State and free space of a recording volume."""

    _attr_has_entity_name = True
    _attr_icon = "mdi:harddisk"

    def __init__(self, runtime: HikvisionRuntime, volume: StorageVolume) -> None:
        """Initialise the sensor."""
        CoordinatorEntity.__init__(self, runtime.coordinator)
        RootScoped.__init__(self, runtime)
        self.volume = volume
        self._attr_name = volume.name
        self._attr_unique_id = f"{runtime.hub.serial}_storage_{volume.id}"

    @property
    def native_value(self) -> str:
        """Health of the volume as reported by the device."""
        return self.volume.status

    @property
    def extra_state_attributes(self) -> dict:
        """Capacity details."""
        return {
            "kind": self.volume.kind,
            "capacity_gb": round(self.volume.capacity_mb / 1024, 1),
            "free_gb": round(self.volume.free_mb / 1024, 1),
            "used_percent": self.volume.used_percent,
            "address": self.volume.address,
        }


class CodecSensor(CameraScoped, SensorEntity):
    """Codec and resolution of one stream, useful when a stream looks wrong."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:video-settings"
    _attr_should_poll = False

    def __init__(self, runtime: HikvisionRuntime, camera: CameraModel, stream: Stream) -> None:
        """Initialise the sensor."""
        CameraScoped.__init__(self, runtime, camera)
        self.stream = stream
        self._attr_name = f"{stream.label} codec"
        self._attr_unique_id = f"{camera.serial}_{stream.id}_codec"

    @property
    def native_value(self) -> str:
        """Codec of the stream."""
        return self.stream.codec or "unknown"

    @property
    def extra_state_attributes(self) -> dict:
        """Resolution and frame rate."""
        return {
            "width": self.stream.width,
            "height": self.stream.height,
            "frame_rate": self.stream.fps,
            "enabled": self.stream.enabled,
        }


class AlarmHostSensor(RootScoped, CoordinatorEntity, SensorEntity):
    """One field of the alarm host the device was told to call."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, runtime: HikvisionRuntime, field: str) -> None:
        """Initialise the sensor."""
        CoordinatorEntity.__init__(self, runtime.coordinator)
        RootScoped.__init__(self, runtime)
        self.field = field
        label, icon = ALARM_HOST_FIELDS[field]
        self._attr_name = label
        self._attr_icon = icon
        self._attr_unique_id = f"{runtime.hub.serial}_alarm_host_{field}"

    @property
    def native_value(self) -> str | None:
        """The value the device reports for this field."""
        return self.hub.alarm_host.get(self.field) or None
