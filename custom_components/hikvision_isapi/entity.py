"""Shared entity bases."""

from __future__ import annotations

from homeassistant.helpers.entity import Entity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER
from .device import device_info as build_camera_info
from .hub import HikvisionHub
from .models import Camera
from .runtime import HikvisionRuntime


class CameraScoped:
    """Entity that lives on one camera of the device."""

    def __init__(self, runtime: HikvisionRuntime, camera: Camera) -> None:
        """Remember the camera this entity belongs to."""
        self.runtime = runtime
        self.hub = runtime.hub
        self.camera = camera

    @property
    def device_info(self):
        """Describe the camera device entry."""
        return build_camera_info(self.hub, self.camera, self.runtime.root_device_id)


class RootScoped:
    """Entity that lives on the device entry itself."""

    def __init__(self, runtime: HikvisionRuntime) -> None:
        """Remember the hub."""
        self.runtime = runtime
        self.hub = runtime.hub

    @property
    def device_info(self):
        """Describe the device entry."""
        identity = self.hub.identity
        return {
            "identifiers": {(DOMAIN, identity.serial)},
            "name": identity.name,
            "manufacturer": MANUFACTURER,
            "model": identity.model or None,
            "sw_version": identity.firmware or None,
            "serial_number": identity.serial,
        }


class HikvisionEntity(Entity):
    """Entity that reads its state from the hub."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, runtime: HikvisionRuntime) -> None:
        """Store the runtime."""
        self.runtime = runtime
        self.hub = runtime.hub


class HikvisionCoordinatorEntity(CoordinatorEntity[HikvisionHub]):
    """Entity kept up to date by the polling coordinator."""

    _attr_has_entity_name = True

    def __init__(self, runtime: HikvisionRuntime) -> None:
        """Subscribe to the coordinator."""
        super().__init__(runtime.coordinator)
        self.runtime = runtime
        self.hub = runtime.hub
