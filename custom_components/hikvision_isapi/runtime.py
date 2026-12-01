"""Runtime objects shared between the integration and its platforms."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry

from .coordinator import HikvisionCoordinator
from .hub import HikvisionHub


@dataclass
class HikvisionRuntime:
    """Everything a platform needs for one config entry."""

    hub: HikvisionHub
    coordinator: HikvisionCoordinator
    root_device_id: str
    entry_id: str


type HikvisionConfigEntry = ConfigEntry[HikvisionRuntime]
