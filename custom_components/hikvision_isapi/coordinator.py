"""Polling coordinator for a Hikvision device."""

from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import IsapiAuthError, IsapiError
from .const import DEFAULT_SCAN_INTERVAL, DOMAIN
from .hub import HikvisionHub

_LOGGER = logging.getLogger(__name__)


class HikvisionCoordinator(DataUpdateCoordinator[HikvisionHub]):
    """Keep the slow moving device state in sync."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, hub: HikvisionHub) -> None:
        """Initialise the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}:{hub.client.host}",
            update_interval=timedelta(seconds=DEFAULT_SCAN_INTERVAL),
        )
        self.entry = entry
        self.hub = hub

    async def _async_update_data(self) -> HikvisionHub:
        try:
            await self.hub.async_update()
        except IsapiAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except IsapiError as err:
            raise UpdateFailed(str(err)) from err
        return self.hub
