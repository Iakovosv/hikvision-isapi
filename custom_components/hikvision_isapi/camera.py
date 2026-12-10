"""Camera platform: live view and snapshots."""

from __future__ import annotations

import logging

from homeassistant.components.camera import Camera, CameraEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import IsapiError
from .entity import CameraScoped
from .models import Camera as CameraModel
from .models import Stream
from .runtime import HikvisionRuntime

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 1


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    """Create one camera entity per exposed stream."""
    runtime: HikvisionRuntime = entry.runtime_data
    entities = [
        CameraView(runtime, camera, stream)
        for camera in runtime.hub.cameras.values()
        for index, stream in sorted(camera.streams.items())
        if index <= 2
    ]
    async_add_entities(entities)


class CameraView(CameraScoped, Camera):
    """A stream of a Hikvision camera."""

    _attr_has_entity_name = True
    _attr_supported_features = CameraEntityFeature.STREAM

    def __init__(self, runtime: HikvisionRuntime, camera: CameraModel, stream: Stream) -> None:
        """Initialise the camera entity."""
        Camera.__init__(self)
        CameraScoped.__init__(self, runtime, camera)
        self.stream_info = stream
        self._last_image: bytes | None = None
        self._attr_unique_id = f"{camera.serial}_{stream.id}"
        if stream.index == 1:
            self._attr_name = None
        else:
            self._attr_translation_key = f"stream_{stream.index}"
        self._attr_brand = camera.model or None
        self._attr_model = camera.model or None

    @property
    def available(self) -> bool:
        """Whether this integration can serve the camera.

        Home Assistant's Camera marks itself unavailable as soon as its stream worker stops,
        and that worker is optional: the still image and the stream source both come from
        here and keep working. A card that shows a still must not go grey because a decoder
        gave up on a heavy stream.
        """
        return True

    @property
    def extra_state_attributes(self) -> dict:
        """Whether this device posts its detections here, read back from the device."""
        return {"push_events": self.hub.alert_host_registered}

    async def stream_source(self) -> str | None:
        """Return the RTSP source."""
        return self.hub.stream_source(self.stream_info)

    async def async_camera_image(self, width: int | None = None, height: int | None = None) -> bytes | None:
        """Return a still image, or the last one that worked."""
        stream = self.camera.still_stream(width, height) or self.stream_info
        try:
            image = await self.hub.async_snapshot(stream, width=width, height=height)
        except IsapiError as err:
            _LOGGER.debug("Snapshot for %s failed: %s", self.entity_id, err)
            return self._last_image
        self._last_image = image
        return image
