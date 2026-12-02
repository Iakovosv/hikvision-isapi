"""Event entities for the detections a device pushes."""

from __future__ import annotations

from homeassistant.components.event import EventEntity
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

EVENT_TYPE_DETECTED = "detected"
EVENT_TYPE_CLEARED = "cleared"


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    """Create one event entity per detection type of every camera.

    They are disabled by default: the binary sensor already carries the state,
    and these exist for automations that want the occurrence and its details.
    """
    runtime: HikvisionRuntime = entry.runtime_data
    async_add_entities(
        DetectionEvent(runtime, camera, spec) for camera in runtime.hub.event_cameras for spec in camera.events.values()
    )


class DetectionEvent(CameraScoped, EventEntity):
    """Fires whenever the device reports the matching detection."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_entity_registry_enabled_default = False
    _attr_event_types = [EVENT_TYPE_DETECTED, EVENT_TYPE_CLEARED]

    def __init__(self, runtime: HikvisionRuntime, camera: CameraModel, spec: EventChannel) -> None:
        """Initialise the event entity."""
        CameraScoped.__init__(self, runtime, camera)
        self.spec = spec
        self.kind = EVENT_KIND_BY_KEY[spec.key]
        suffix = f" {spec.io_port}" if spec.io_port else ""
        self._attr_translation_key = self.kind.key
        self._attr_translation_placeholders = {"suffix": suffix}
        self._attr_unique_id = f"{camera.serial}_{spec.key}{suffix.replace(' ', '_')}_event"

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
    def _handle_alert(self, active: bool, alert: Alert | None) -> None:
        """Fire once when a detection starts, and once when it ends."""
        if not active:
            self._trigger_event(EVENT_TYPE_CLEARED, {})
        elif alert is not None:
            self._trigger_event(
                EVENT_TYPE_DETECTED,
                {
                    "device_event": alert.event_type,
                    "target": alert.target or None,
                    "state": alert.state,
                },
            )
        else:
            return
        self.async_write_ha_state()
