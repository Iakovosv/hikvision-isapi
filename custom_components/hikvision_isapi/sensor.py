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
    "protocol_type": ("alarm_protocol", "mdi:protocol"),
    "address": ("alarm_address", "mdi:ip-network"),
    "port_no": ("alarm_port", "mdi:ip-network"),
    "path": ("alarm_path", "mdi:link"),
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
    )
    entities.extend(PtzPositionSensor(runtime, camera) for camera in runtime.hub.cameras.values() if camera.ptz)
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
        """Capacity details in whole units.

        Free space moves with every recording, so a fractional value changes on
        every poll and writes a new state row to the recorder each time. Whole
        gigabytes only change when the volume actually crosses a step, which is
        what keeps this entity from writing continuously.
        """
        return {
            "kind": self.volume.kind,
            "capacity_gb": round(self.volume.capacity_mb / 1024),
            "free_gb": round(self.volume.free_mb / 1024),
            "used_percent": round(self.volume.used_percent),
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
        self._attr_translation_key = f"codec_{stream.index}"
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
        key, icon = ALARM_HOST_FIELDS[field]
        self._attr_translation_key = key
        self._attr_icon = icon
        self._attr_unique_id = f"{runtime.hub.serial}_alarm_host_{field}"

    @property
    def native_value(self) -> str | None:
        """The value the device reports for this field."""
        return (self.hub.alarm_host or {}).get(self.field) or None


class PtzPositionSensor(CameraScoped, CoordinatorEntity, SensorEntity):
    """Where a PTZ camera points, when the device reports it at all.

    Several models answer the status endpoint with zeros whatever the head does, so the
    sensor starts disabled: enabling it is a decision, not a guess.
    """

    _attr_has_entity_name = True
    _attr_translation_key = "ptz_position"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False
    _attr_icon = "mdi:compass-outline"

    def __init__(self, runtime: HikvisionRuntime, camera: CameraModel) -> None:
        """Initialise the sensor."""
        CoordinatorEntity.__init__(self, runtime.coordinator)
        CameraScoped.__init__(self, runtime, camera)
        self._attr_unique_id = f"{camera.serial}_ptz_position"

    async def async_added_to_hass(self) -> None:
        """Ask for the extra request only while the sensor is enabled."""
        await super().async_added_to_hass()
        self.hub.ptz_position_channels.add(self.camera.channel)
        await self.coordinator.async_request_refresh()

    async def async_will_remove_from_hass(self) -> None:
        """Stop asking for a reading nobody looks at."""
        self.hub.ptz_position_channels.discard(self.camera.channel)
        await super().async_will_remove_from_hass()

    @property
    def native_value(self) -> float | None:
        """Horizontal angle, in whatever unit the device uses."""
        return self.camera.pan_position

    @property
    def extra_state_attributes(self) -> dict:
        """The other two axes, and the unit the device uses."""
        return {
            "elevation": self.camera.tilt_position,
            "zoom": self.camera.zoom_position,
            "unit_note": "as reported by the device, often tenths of a degree",
        }
