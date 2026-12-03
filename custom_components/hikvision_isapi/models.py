"""Typed snapshots of the data this integration reads from a device."""

from __future__ import annotations

from dataclasses import dataclass, field

from .const import STREAM_LABELS


@dataclass(slots=True, frozen=True)
class Identity:
    """Static description of the device the config entry points at."""

    serial: str
    name: str
    model: str
    firmware: str
    mac: str
    device_type: str
    is_recorder: bool


@dataclass(slots=True)
class Stream:
    """One RTSP stream of a camera."""

    id: int
    channel: int
    index: int
    codec: str
    width: int
    height: int
    fps: int
    enabled: bool
    name: str = ""

    @property
    def label(self) -> str:
        """Human readable stream name."""
        return STREAM_LABELS.get(self.index, f"Stream {self.index}")


@dataclass(slots=True)
class EventChannel:
    """A detection type the device can report for one camera."""

    key: str
    channel: int
    io_port: int
    url: str
    proxied: bool
    notifications: tuple[str, ...] = ()

    @property
    def signal_key(self) -> str:
        """Key that tells several alarm inputs of one device apart."""
        return f"{self.key}_{self.io_port}" if self.io_port else self.key


@dataclass(slots=True)
class Camera:
    """A camera channel, either a channel of a recorder or the device itself."""

    channel: int
    name: str
    serial: str
    model: str
    firmware: str
    is_ip: bool
    proxied: bool
    ptz: bool = False
    ptz_pan: bool = False
    ptz_tilt: bool = False
    ptz_zoom: bool = False
    pan_position: float | None = None
    tilt_position: float | None = None
    zoom_position: float | None = None
    streams: dict[int, Stream] = field(default_factory=dict)
    events: dict[str, EventChannel] = field(default_factory=dict)

    @property
    def main_stream(self) -> Stream | None:
        """Highest quality stream available."""
        return self.streams.get(1) or next(iter(self.streams.values()), None)

    @property
    def sub_stream(self) -> Stream | None:
        """Secondary stream, when the device exposes one."""
        return self.streams.get(2)


@dataclass(slots=True)
class StorageVolume:
    """A recording volume reported by a recorder."""

    id: str
    name: str
    kind: str
    status: str
    capacity_mb: int
    free_mb: int
    address: str = ""

    @property
    def used_percent(self) -> float:
        """Share of the volume that is in use."""
        if self.capacity_mb <= 0:
            return 0.0
        return round((self.capacity_mb - self.free_mb) / self.capacity_mb * 100, 1)


@dataclass(slots=True)
class IoOutput:
    """A relay output of a recorder."""

    port: int
    name: str
    state: str


@dataclass(slots=True)
class Alert:
    """A decoded EventNotificationAlert message pushed by a device."""

    event_type: str
    state: str
    channel: int = 0
    io_port: int = 0
    serial: str = ""
    mac: str = ""
    target: str = ""
    raw: dict | None = None
