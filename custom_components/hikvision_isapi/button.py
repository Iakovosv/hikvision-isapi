"""Buttons: reboot and PTZ movement."""

from __future__ import annotations

import logging

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import IsapiError
from .entity import CameraScoped, RootScoped
from .models import Camera as CameraModel
from .runtime import HikvisionRuntime
from .services import DIRECTIONS

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 1

PTZ_BUTTONS = {
    "up": ("Tilt up", "mdi:arrow-up-bold"),
    "down": ("Tilt down", "mdi:arrow-down-bold"),
    "left": ("Pan left", "mdi:arrow-left-bold"),
    "right": ("Pan right", "mdi:arrow-right-bold"),
    "zoom_in": ("Zoom in", "mdi:magnify-plus"),
    "zoom_out": ("Zoom out", "mdi:magnify-minus"),
    "stop": ("Stop", "mdi:stop"),
}


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    """Create the reboot button and the PTZ buttons."""
    runtime: HikvisionRuntime = entry.runtime_data
    entities: list[ButtonEntity] = [RebootButton(runtime)]
    entities.extend(
        PtzButton(runtime, camera, direction)
        for camera in runtime.hub.cameras.values()
        if camera.ptz
        for direction in PTZ_BUTTONS
    )
    async_add_entities(entities)


class RebootButton(RootScoped, ButtonEntity):
    """Restart the device."""

    _attr_has_entity_name = True
    _attr_name = "Reboot"
    _attr_icon = "mdi:restart"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_should_poll = False

    def __init__(self, runtime: HikvisionRuntime) -> None:
        """Initialise the button."""
        RootScoped.__init__(self, runtime)
        self._attr_unique_id = f"{runtime.hub.serial}_reboot"

    async def async_press(self) -> None:
        """Ask the device to reboot."""
        try:
            await self.hub.async_reboot()
        except IsapiError as err:
            raise HomeAssistantError(f"Reboot failed: {err}") from err


class PtzButton(CameraScoped, ButtonEntity):
    """Move a PTZ camera one step."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.CONFIG
    _attr_should_poll = False

    def __init__(self, runtime: HikvisionRuntime, camera: CameraModel, direction: str) -> None:
        """Initialise the button."""
        CameraScoped.__init__(self, runtime, camera)
        self.direction = direction
        label, icon = PTZ_BUTTONS[direction]
        self._attr_name = label
        self._attr_icon = icon
        self._attr_unique_id = f"{camera.serial}_ptz_{direction}"

    async def async_press(self) -> None:
        """Move the camera, or stop it."""
        try:
            if self.direction == "stop":
                await self.hub.async_ptz_stop(self.camera.channel)
                return
            pan, tilt, zoom = DIRECTIONS[self.direction]
            await self.hub.async_move_ptz(self.camera.channel, pan, tilt, zoom)
        except IsapiError as err:
            raise HomeAssistantError(f"PTZ move on {self.camera.name} failed: {err}") from err
