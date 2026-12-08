"""Binary sensors for the detection events a device reports."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .alerts import alert_signal
from .const import EVENT_KIND_BY_KEY
from .entity import CameraScoped
from .models import Alert, EventChannel
from .models import Camera as CameraModel
from .runtime import HikvisionRuntime

PARALLEL_UPDATES = 0


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    """Create a binary sensor per detection type of every camera."""
    runtime: HikvisionRuntime = entry.runtime_data
    async_add_entities(
        DetectionSensor(runtime, camera, spec)
        for camera in runtime.hub.event_cameras
        for spec in camera.events.values()
    )


class DetectionSensor(CameraScoped, BinarySensorEntity):
    """Turns on while the device reports the matching event."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, runtime: HikvisionRuntime, camera: CameraModel, spec: EventChannel) -> None:
        """Initialise the sensor."""
        CameraScoped.__init__(self, runtime, camera)
        self.spec = spec
        self.kind = EVENT_KIND_BY_KEY[spec.key]
        suffix = f" {spec.io_port}" if spec.io_port else ""
        self._attr_translation_key = self.kind.key
        self._attr_translation_placeholders = {"suffix": suffix}
        self._attr_unique_id = f"{camera.serial}_{spec.key}{suffix.replace(' ', '_')}"
        self._attr_device_class = self.kind.device_class
        self._attr_is_on = False

    @property
    def available(self) -> bool:
        """Whether the device can deliver this alert at all.

        The sensor never polls: its state comes only from the alerts the device posts. A
        device that was never given an address to post to would leave it reporting a calm
        nobody measured, so it says it does not know instead.
        """
        return self.hub.alert_host_registered

    async def async_added_to_hass(self) -> None:
        """Listen for pushed alerts."""
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                alert_signal(self.runtime.entry_id, self.camera.channel, self.spec.key, self.spec.io_port),
                self._handle_alert,
            )
        )

    @callback
    def _handle_alert(self, active: bool, _alert: Alert | None) -> None:
        """Apply one state change coming from the device."""
        if self._attr_is_on == active:
            return
        self._attr_is_on = active
        self.async_write_ha_state()
