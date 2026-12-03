"""Switches: detection types, relay outputs and holiday mode."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .alerts import async_set_alert_server
from .api import IsapiError
from .const import EVENT_KIND_BY_KEY
from .entity import CameraScoped, RootScoped
from .models import Camera as CameraModel
from .models import EventChannel, IoOutput
from .runtime import HikvisionRuntime

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 1


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    """Create the switches for one device."""
    runtime: HikvisionRuntime = entry.runtime_data
    entities: list[SwitchEntity] = [
        DetectionSwitch(runtime, camera, spec)
        for camera in runtime.hub.event_cameras
        for spec in camera.events.values()
    ]
    entities.extend(OutputSwitch(runtime, output) for output in runtime.hub.outputs)
    entities.append(AlertServerSwitch(runtime))
    if runtime.hub.is_recorder:
        entities.append(HolidayModeSwitch(runtime))
    async_add_entities(entities)


class DetectionSwitch(CameraScoped, CoordinatorEntity, SwitchEntity):
    """Enable or disable one detection type."""

    _attr_has_entity_name = True

    def __init__(self, runtime: HikvisionRuntime, camera: CameraModel, spec: EventChannel) -> None:
        """Initialise the switch."""
        CoordinatorEntity.__init__(self, runtime.coordinator)
        CameraScoped.__init__(self, runtime, camera)
        self.spec = spec
        self.kind = EVENT_KIND_BY_KEY[spec.key]
        suffix = f" {spec.io_port}" if spec.io_port else ""
        self._attr_translation_key = self.kind.key
        self._attr_translation_placeholders = {"suffix": suffix}
        self._attr_unique_id = f"{camera.serial}_{spec.key}{suffix.replace(' ', '_')}_enabled"
        self._attr_icon = "mdi:motion-sensor"

    @property
    def is_on(self) -> bool | None:
        """Whether the device currently reports this detection."""
        return self.hub.event_states.get((self.camera.channel, self.spec.signal_key))

    async def async_turn_on(self, **kwargs) -> None:
        """Enable the detection."""
        await self._async_apply(True)

    async def async_turn_off(self, **kwargs) -> None:
        """Disable the detection."""
        await self._async_apply(False)

    async def _async_apply(self, enabled: bool) -> None:
        try:
            await self.hub.async_set_event_state(self.spec, enabled)
        except IsapiError as err:
            raise HomeAssistantError(f"Could not change {self.kind.label} on {self.camera.name}: {err}") from err
        self.async_write_ha_state()


class OutputSwitch(RootScoped, CoordinatorEntity, SwitchEntity):
    """A relay output of the recorder."""

    _attr_has_entity_name = True
    _attr_icon = "mdi:electric-switch"

    def __init__(self, runtime: HikvisionRuntime, output: IoOutput) -> None:
        """Initialise the switch."""
        CoordinatorEntity.__init__(self, runtime.coordinator)
        RootScoped.__init__(self, runtime)
        self.output = output
        self._attr_name = output.name
        self._attr_unique_id = f"{runtime.hub.serial}_output_{output.port}"

    @property
    def is_on(self) -> bool:
        """Whether the relay is energised."""
        return self.output.state in ("on", "high", "active")

    async def async_turn_on(self, **kwargs) -> None:
        """Energise the relay."""
        await self._async_apply(True)

    async def async_turn_off(self, **kwargs) -> None:
        """Release the relay."""
        await self._async_apply(False)

    async def _async_apply(self, turn_on: bool) -> None:
        try:
            await self.hub.async_set_output(self.output.port, turn_on)
        except IsapiError as err:
            raise HomeAssistantError(f"Could not switch {self.output.name}: {err}") from err
        self.async_write_ha_state()


class HolidayModeSwitch(RootScoped, CoordinatorEntity, SwitchEntity):
    """Holiday schedule of a recorder."""

    _attr_has_entity_name = True
    _attr_translation_key = "holiday_mode"
    _attr_icon = "mdi:beach"

    def __init__(self, runtime: HikvisionRuntime) -> None:
        """Initialise the switch."""
        CoordinatorEntity.__init__(self, runtime.coordinator)
        RootScoped.__init__(self, runtime)
        self._attr_unique_id = f"{runtime.hub.serial}_holiday"

    @property
    def is_on(self) -> bool:
        """Whether the holiday schedule is active."""
        return self.hub.holiday_enabled

    async def async_turn_on(self, **kwargs) -> None:
        """Activate the holiday schedule."""
        await self._async_apply(True)

    async def async_turn_off(self, **kwargs) -> None:
        """Deactivate the holiday schedule."""
        await self._async_apply(False)

    async def _async_apply(self, enabled: bool) -> None:
        try:
            await self.hub.async_set_holiday(enabled)
        except IsapiError as err:
            raise HomeAssistantError(f"Could not change holiday mode: {err}") from err
        self.async_write_ha_state()


class AlertServerSwitch(RootScoped, CoordinatorEntity, SwitchEntity):
    """Whether the device posts its detections to this Home Assistant instance."""

    _attr_has_entity_name = True
    _attr_translation_key = "alert_server"
    _attr_icon = "mdi:bell-ring-outline"

    def __init__(self, runtime: HikvisionRuntime) -> None:
        """Initialise the switch."""
        CoordinatorEntity.__init__(self, runtime.coordinator)
        RootScoped.__init__(self, runtime)
        self._attr_unique_id = f"{runtime.hub.serial}_alert_server"

    @property
    def is_on(self) -> bool:
        """Whether the device keeps this instance among its alert hosts."""
        return self.hub.alert_host_registered

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Ask the device to post its detections here."""
        await self._async_apply(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Stop the device posting its detections here."""
        await self._async_apply(False)

    async def _async_apply(self, enabled: bool) -> None:
        entry = self.hass.config_entries.async_get_entry(self.runtime.entry_id)
        if entry is None:
            raise HomeAssistantError("The integration is no longer loaded")
        await async_set_alert_server(self.hass, entry, enabled)
