"""Image platform: the newest still image of every camera."""

from __future__ import annotations

import logging
from pathlib import Path

import voluptuous as vol
from homeassistant.components.image import ImageEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_ENTITY_ID, CONF_FILENAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_platform
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.template import Template
from homeassistant.util import dt as dt_util

from .api import IsapiError
from .entity import CameraScoped
from .models import Camera as CameraModel
from .runtime import HikvisionRuntime

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 1

SERVICE_UPDATE_SNAPSHOT = "update_snapshot"


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    """Create a snapshot image entity per camera."""
    runtime: HikvisionRuntime = entry.runtime_data
    async_add_entities(
        SnapshotImage(runtime, camera) for camera in runtime.hub.cameras.values() if camera.main_stream is not None
    )

    entity_platform.async_get_current_platform().async_register_entity_service(
        SERVICE_UPDATE_SNAPSHOT,
        {vol.Required(CONF_FILENAME): cv.template},
        "async_show_file",
    )


class SnapshotImage(CameraScoped, ImageEntity):
    """The newest still image of a camera.

    The entity pulls a fresh JPEG from the device unless a file was pinned with
    the update_snapshot service, in which case that file is shown instead.
    """

    _attr_has_entity_name = True
    _attr_translation_key = "snapshot"
    _attr_content_type = "image/jpeg"

    def __init__(self, runtime: HikvisionRuntime, camera: CameraModel) -> None:
        """Initialise the image entity."""
        ImageEntity.__init__(self, runtime.coordinator.hass)
        CameraScoped.__init__(self, runtime, camera)
        self._attr_unique_id = f"{camera.serial}_snapshot"
        self._last_image: bytes | None = None
        self._file_path: str | None = None

    async def async_image(self) -> bytes | None:
        """Return the pinned file, or fetch a fresh snapshot."""
        if self._file_path:
            image = await self.hass.async_add_executor_job(self._read_file)
            if image is not None:
                return image

        stream = self.camera.main_stream
        if stream is None:
            return None
        try:
            self._last_image = await self.hub.async_snapshot(stream)
        except IsapiError as err:
            _LOGGER.debug("Snapshot for %s failed: %s", self.camera.name, err)
        self._attr_image_last_updated = dt_util.utcnow()
        return self._last_image

    def _read_file(self) -> bytes | None:
        """Read the pinned file, if it still exists."""
        path = Path(self._file_path or "")
        try:
            return path.read_bytes()
        except OSError as err:
            _LOGGER.warning("Cannot read snapshot file %s: %s", path, err)
            self._file_path = None
            return None

    async def async_show_file(self, filename: Template) -> None:
        """Show a snapshot that was written to disk by an automation."""
        self._file_path = filename.async_render(variables={ATTR_ENTITY_ID: self.entity_id})
        self._attr_image_last_updated = dt_util.utcnow()
        self.async_write_ha_state()
