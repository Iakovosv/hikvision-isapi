"""Discovery and control of a Hikvision device over ISAPI."""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import time
from contextlib import suppress
from typing import Any
from urllib.parse import quote, urlsplit

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .api import IsapiClient, IsapiError
from .const import (
    DEFAULT_RTSP_PORT,
    DEVICE_CHANNEL,
    EVENT_KIND_BY_ALIAS,
    FAMILY_BASIC,
    FAMILY_IO,
    FAMILY_PIR,
    FAMILY_THERMAL,
)
from .models import Alert, Camera, EventChannel, Identity, IoOutput, StorageVolume, Stream
from .xmlutil import ISAPI_NS, as_bool, as_float, as_int, as_list, dig, load, parse, serialize, set_text

_LOGGER = logging.getLogger(__name__)

MAX_PARALLEL = 4


# Snapshots are heavier for the device than a document read, and a dashboard asks for every
# camera at once. Three at a time keeps the queue short without exhausting its connections.
SNAPSHOT_CONCURRENCY = 3
MAX_ALARM_HOSTS = 3


def _refusal(data: bytes) -> str:
    """Why a body that is not a JPEG was not one, for the diagnostics."""
    try:
        sub = str(dig(load(data), "ResponseStatus.subStatusCode", "") or "")
    except Exception:  # noqa: BLE001 - a refusal need not be XML
        sub = ""
    return f"200 {sub}" if sub else f"200, {len(data)} bytes, not a JPEG"


# What a device that refuses an empty alert host list is left with instead: an
# entry that posts nowhere, so the slot is free for the next registration.
PLACEHOLDER_ALERT_HOST: dict[str, str] = {
    "url": "/",
    "protocolType": "HTTP",
    "parameterFormatType": "XML",
    "addressingFormatType": "ipaddress",
    "ipAddress": "0.0.0.0",
    "portNo": "80",
    "httpAuthenticationMethod": "none",
}


def alarm_host_fields(callback_url: str) -> dict[str, str]:
    """Split a callback URL into the elements a Hikvision device expects.

    Devices keep the address and the port in their own elements and only the path
    in <url>; firmware ignores a full URL there.
    """
    parts = urlsplit(callback_url)
    host = parts.hostname or ""
    if not host:
        # An address without a scheme leaves nothing to split; keep it whole.
        return {
            "url": callback_url,
            "protocolType": "HTTP",
            "parameterFormatType": "XML",
            "addressingFormatType": "ipaddress",
            "httpAuthenticationMethod": "none",
        }
    try:
        ipaddress.ip_address(host)
        addressing = {"addressingFormatType": "ipaddress", "ipAddress": host}
    except ValueError:
        addressing = {"addressingFormatType": "hostname", "hostName": host}
    return {
        "url": parts.path or "/",
        "protocolType": (parts.scheme or "http").upper(),
        "parameterFormatType": "XML",
        "portNo": str(parts.port or (443 if parts.scheme == "https" else 80)),
        "httpAuthenticationMethod": "none",
        **addressing,
    }


def _is_our_entry(host: dict, fields: dict[str, str]) -> bool:
    """Whether an entry carries this integration's path at this address, whatever its port."""
    if not _shares_our_path(host, fields):
        return False
    address = str(host.get("ipAddress") or host.get("hostName") or "").lower()
    return address == (fields.get("ipAddress") or fields.get("hostName") or "").lower()


def _is_alert_host(host: dict, callback_url: str, fields: dict[str, str]) -> bool:
    """Whether a host entry is the one this instance registered, port included.

    The port is part of the entry, and a device keeps posting to the one it holds. An
    entry with our path and address but the wrong port is ours and stale, not registered.
    """
    url = str(host.get("url", "")).rstrip("/")
    if url == callback_url.rstrip("/"):
        return True  # written by an older version, which stored the whole URL
    if not _is_our_entry(host, fields):
        return False
    port = str(host.get("portNo") or "")
    return not port or port == fields["portNo"]


def _is_placeholder(host: dict) -> bool:
    """Whether an alert host entry posts nowhere."""
    url = str(host.get("url") or "").strip().strip("/")
    address = str(host.get("ipAddress") or host.get("hostName") or "")
    return not url or address in ("", "0.0.0.0")


def _shares_our_path(host: dict, fields: dict[str, str]) -> bool:
    """Whether an entry already carries the path this integration registers."""
    return str(host.get("url") or "").rstrip("/") == fields["url"].rstrip("/")


def _describe_host(host: dict) -> dict[str, str]:
    """Name the entry that holds the slot, for the repair that asks about it."""
    return {
        "address": str(host.get("ipAddress") or host.get("hostName") or "an unknown address"),
        "path": str(host.get("url") or "/"),
    }


def _flatten(items: Any, tag: str) -> list[dict]:
    """Return the records of a list whose entries may wrap them in a tag of their own."""
    records: list[dict] = []
    for entry in as_list(items):
        if not isinstance(entry, dict):
            continue
        inner = entry.get(tag)
        if isinstance(inner, dict | list):
            records.extend(item for item in as_list(inner) if isinstance(item, dict))
        else:
            records.append(entry)
    return records


class HikvisionHub:
    """Everything the entities need to know about one device."""

    def __init__(self, client: IsapiClient, *, rtsp_port: int = DEFAULT_RTSP_PORT) -> None:
        """Initialise the hub."""
        self.client = client
        self.rtsp_port = rtsp_port
        self._snapshot_gate = asyncio.Semaphore(SNAPSHOT_CONCURRENCY)
        self.identity: Identity | None = None
        self.cameras: dict[int, Camera] = {}
        self.device_camera: Camera | None = None
        self.storage: list[StorageVolume] = []
        self.outputs: list[IoOutput] = []
        self.holiday_enabled = False
        self.event_states: dict[tuple[int, str], bool] = {}
        self.alarm_host: dict[str, str] = {}
        # Everything the device reports, so a registration that does not stick can be seen.
        self.alarm_hosts: list[dict[str, str]] = []
        self.snapshot_health: dict[int, dict[str, Any]] = {}
        self.alert_callback: str | None = None
        self.ptz_position_channels: set[int] = set()
        self.alert_host_registered = False
        self.last_alert: dict[str, Any] | None = None
        # Set when the only slot is held by something that is not ours, so the
        # caller can ask before taking it over.
        self.alert_slot_taken_by: dict[str, str] | None = None
        self.device_ids: dict[str, str] = {}
        self.proxy_channels: list[dict] = []
        self.analog_channels: list[dict] = []
        self.stream_channels: list[int] = []
        # Channels the device says it does not have. Entities an earlier version made
        # for them stay in the registry, so they are reported rather than removed.
        self.absent_cameras: list[Camera] = []
        self.input_ports: dict[str, int] = {"analog": 0, "proxy": 0}
        self.io_ports: dict[str, int] = {"inputs": 0, "outputs": 0}

    @property
    def serial(self) -> str:
        """Device serial number, empty until discovery ran."""
        return self.identity.serial if self.identity else ""

    @property
    def is_recorder(self) -> bool:
        """Whether the device aggregates other cameras."""
        return bool(self.identity and self.identity.is_recorder)

    async def async_setup(self) -> None:
        """Read the topology and the current state of the device."""
        await self.async_load_identity()
        await self.async_load_cameras()
        await self.async_load_events()
        await self.async_load_storage()
        await self.async_load_outputs()
        await self.async_load_holiday()

    async def async_update(self) -> None:
        """Refresh everything that changes at runtime."""
        await self.async_load_alert_host()
        for channel in sorted(self.ptz_position_channels):
            await self.async_load_ptz_position(channel)
        await self.async_load_storage()
        await self.async_load_outputs()
        await self.async_refresh_event_states()

    # ------------------------------------------------------------------ identity

    async def async_load_identity(self) -> None:
        """Read the device description and detect whether it is a recorder."""
        data = await self.client.get("System/deviceInfo")
        info = dig(data, "DeviceInfo", {})
        if not isinstance(info, dict):
            raise IsapiError("Device did not return a deviceInfo document")

        capabilities = await self._capabilities()
        proxy_channels = await self._probe_proxy_channels()
        self.input_ports = {
            "analog": as_int(dig(capabilities, "DeviceCap.SysCap.VideoCap.videoInputPortNums", 0)),
            "proxy": as_int(dig(capabilities, "DeviceCap.RacmCap.inputProxyNums", 0)),
        }
        self.io_ports = {
            "inputs": as_int(dig(capabilities, "DeviceCap.SysCap.IOCap.IOInputPortNums", 0)),
            "outputs": as_int(dig(capabilities, "DeviceCap.SysCap.IOCap.IOOutputPortNums", 0)),
        }

        # deviceType is not trustworthy: a DVR can call itself IPC. The number of video
        # inputs is what makes a device a recorder, so more than one input settles it.
        self.identity = Identity(
            serial=str(dig(info, "serialNumber", "") or ""),
            name=str(dig(info, "deviceName", "") or "Hikvision"),
            model=str(dig(info, "model", "") or ""),
            firmware=str(dig(info, "firmwareVersion", "") or ""),
            mac=str(dig(info, "macAddress", "") or "").upper(),
            device_type=str(dig(info, "deviceType", "") or ""),
            is_recorder=bool(proxy_channels)
            or sum(self.input_ports.values()) > 1
            or as_bool(dig(capabilities, "DeviceCap.isSupportInputProxy", False)),
        )

    async def _capabilities(self) -> dict:
        try:
            return await self.client.get("System/capabilities")
        except IsapiError:
            return {}

    async def _probe_proxy_channels(self) -> list[dict]:
        try:
            data = await self.client.get("ContentMgmt/InputProxy/channels")
        except IsapiError:
            return []
        return as_list(dig(data, "InputProxyChannelList.InputProxyChannel", []))

    # ------------------------------------------------------------------- cameras

    async def async_load_cameras(self) -> None:
        """Build the camera list, with streams, PTZ support and events."""
        assert self.identity is not None
        cameras: dict[int, Camera] = {}
        streams = await self._streams()
        self.stream_channels = sorted(streams)

        if self.identity.is_recorder:
            self.proxy_channels = await self._probe_proxy_channels()
            for item in self.proxy_channels:
                camera = self._proxy_camera(item, streams)
                if camera is None:
                    continue
                if camera.channel in cameras:
                    _LOGGER.warning(
                        "Two channels of %s claim channel %s; keeping %s and dropping %s",
                        self.identity.name,
                        camera.channel,
                        cameras[camera.channel].name,
                        camera.name,
                    )
                    continue
                cameras[camera.channel] = camera
            for camera in await self._analog_cameras():
                cameras.setdefault(camera.channel, camera)
            for channel in self.stream_channels:
                if channel in cameras:
                    continue
                # A recorder that streams a channel but leaves it out of both channel
                # lists still has a camera behind that stream.
                name = next(
                    (stream.name for stream in streams[channel].values() if stream.name and not stream.name.isdigit()),
                    "",
                )
                cameras[channel] = Camera(
                    channel=channel,
                    name=name or f"Channel {channel}",
                    serial=f"{self.serial}-S{channel}",
                    model="",
                    firmware="",
                    is_ip=True,
                    proxied=True,
                )
                _LOGGER.info(
                    "Channel %s of %s (%s) streams but is missing from the channel lists; "
                    "adding it from Streaming/channels",
                    channel,
                    self.identity.name,
                    cameras[channel].name,
                )
        else:
            cameras[1] = Camera(
                channel=1,
                name=self.identity.name,
                serial=self.identity.serial,
                model=self.identity.model,
                firmware=self.identity.firmware,
                is_ip=True,
                proxied=False,
            )

        if not cameras:
            # Nothing was listed; the device itself is still a camera.
            cameras[1] = Camera(
                channel=1,
                name=self.identity.name,
                serial=self.identity.serial,
                model=self.identity.model,
                firmware=self.identity.firmware,
                is_ip=True,
                proxied=False,
            )

        ptz_channels = await self._ptz_channels()
        absent: list[int] = []
        for camera in cameras.values():
            camera.streams = streams.get(camera.channel, {})
            if camera.channel and not camera.streams:
                # Some firmware leaves channels out of the Streaming/channels list while
                # still answering for them one at a time, so ask per channel before
                # concluding that the channel has no streams at all.
                probed = await self._probe_streams(camera.channel)
                if probed is None:
                    absent.append(camera.channel)
                    continue
                camera.streams = probed
            if (capabilities := ptz_channels.get(camera.channel)) is not None:
                camera.ptz = True
                camera.ptz_pan, camera.ptz_tilt, camera.ptz_zoom = capabilities
            if not camera.streams:
                # A channel the device lists but does not describe still has a camera on
                # it. Keep the entity and assume the usual main stream address, so the
                # camera is there even when the device refuses to describe its streams.
                camera.streams = {1: self._assumed_stream(camera)}
                _LOGGER.warning(
                    "Channel %s of %s (%s) is listed but neither Streaming/channels nor "
                    "Streaming/channels/%s01 to 03 describe a stream; assuming "
                    "Streaming/channels/%s01",
                    camera.channel,
                    self.identity.name,
                    camera.name,
                    camera.channel,
                    camera.channel,
                )

        # A spare slot in a recorder's channel list is not a camera: the device answers
        # notSupport for it, and every entity built from it would sit unavailable for
        # as long as the entry exists. Drop it before the platforms see it.
        if absent and len(absent) < len(cameras):
            self.absent_cameras = [cameras[channel] for channel in absent if channel in cameras]
            for channel in absent:
                cameras.pop(channel, None)
            _LOGGER.debug("%s has no channel %s", self.identity.name, absent)

        _LOGGER.debug(
            "Channels discovered on %s: %s; channels with streams: %s",
            self.identity.name,
            sorted(cameras),
            sorted(streams),
        )
        self.cameras = cameras

    def _proxy_camera(self, item: dict, streams: dict[int, dict[int, Stream]]) -> Camera | None:
        channel = self._channel_for(item, streams)
        if not channel:
            _LOGGER.warning(
                "A proxy channel of %s carries no channel number, so it is skipped: %s",
                self.identity.name if self.identity else "the device",
                {key: value for key, value in item.items() if not isinstance(value, dict | list)},
            )
            return None
        source = dig(item, "sourceInputPortDescriptor", {})
        if not isinstance(source, dict):
            source = {}
        serial = str(source.get("serialNumber", "") or "") or f"{self.serial}-VI{channel}"
        return Camera(
            channel=channel,
            name=str(item.get("name") or source.get("deviceName") or f"Channel {channel}"),
            serial=serial,
            model=str(source.get("model", "") or ""),
            firmware=str(source.get("firmwareVersion", "") or ""),
            is_ip=True,
            proxied=True,
        )

    @staticmethod
    def _channel_for(item: dict, streams: dict[int, dict[int, Stream]]) -> int:
        """Pick the channel number the device streams a proxy camera under.

        `id` is the usual answer. Recorders that also have analog inputs sometimes report
        the position in the proxy list there and the real channel in `dvrChannel` or
        `srcInputPort`, so the candidate that the device actually streams wins.
        """
        source = dig(item, "sourceInputPortDescriptor", {})
        if not isinstance(source, dict):
            source = {}
        candidates = [as_int(item.get(key)) for key in ("id", "dvrChannel", "srcInputPort")]
        candidates.append(as_int(source.get("srcInputPort")))
        candidates = [value for value in candidates if value]
        for candidate in candidates:
            if candidate in streams:
                return candidate
        return candidates[0] if candidates else 0

    async def _analog_cameras(self) -> list[Camera]:
        try:
            data = await self.client.get("System/Video/inputs/channels")
        except IsapiError:
            return []
        self.analog_channels = as_list(dig(data, "VideoInputChannelList.VideoInputChannel", []))
        cameras = []
        for item in self.analog_channels:
            channel = as_int(item.get("id"))
            if not channel:
                continue
            cameras.append(
                Camera(
                    channel=channel,
                    name=str(item.get("name") or f"Channel {channel}"),
                    serial=f"{self.serial}-A{channel}",
                    model=str(item.get("resDesc", "") or ""),
                    firmware="",
                    is_ip=False,
                    proxied=False,
                )
            )
        return cameras

    async def _probe_streams(self, channel: int) -> dict[int, Stream] | None:
        """Read the streams of one channel, one request per stream.

        None means the device said the channel does not exist. A device that stays
        silent, or refuses for another reason, keeps the fallback: a camera is not
        worth losing over a firmware that does not answer.
        """
        streams: dict[int, Stream] = {}
        for index in (1, 2, 3):
            try:
                data = await self.client.get(f"Streaming/channels/{channel}0{index}")
            except IsapiError as err:
                if index == 1 and (err.sub_status or "").lower() == "notsupport":
                    return None
                continue
            stream = self._stream(dig(data, "StreamingChannel", {}) or {})
            if stream is not None:
                streams[stream.index] = stream
        return streams

    async def _streams(self) -> dict[int, dict[int, Stream]]:
        try:
            data = await self.client.get("Streaming/channels")
        except IsapiError:
            return {}

        result: dict[int, dict[int, Stream]] = {}
        for item in as_list(dig(data, "StreamingChannelList.StreamingChannel", [])):
            stream = self._stream(item)
            if stream is None:
                continue
            result.setdefault(stream.channel, {})[stream.index] = stream
        return result

    @staticmethod
    def _assumed_stream(camera: Camera) -> Stream:
        """The main stream a channel usually has, when the device does not say."""
        stream_id = camera.channel * 100 + 1
        return Stream(
            id=stream_id,
            channel=camera.channel,
            index=1,
            codec="",
            width=0,
            height=0,
            fps=0,
            enabled=True,
            name=camera.name,
        )

    @staticmethod
    def _stream(item: dict) -> Stream | None:
        stream_id = as_int(item.get("id"))
        if not stream_id:
            return None
        # Stream ids are the channel followed by the stream index, 101 for channel 1.
        # A bare channel number means the device exposes only one stream for it.
        channel, index = (stream_id, 1) if stream_id < 100 else (stream_id // 100, stream_id % 100)
        return Stream(
            id=stream_id,
            channel=channel,
            index=index,
            codec=str(dig(item, "Video.videoCodecType", "") or ""),
            width=as_int(dig(item, "Video.videoResolutionWidth", 0)),
            height=as_int(dig(item, "Video.videoResolutionHeight", 0)),
            fps=as_int(dig(item, "Video.maxFrameRate", 0)) // 100,
            enabled=as_bool(dig(item, "Video.enabled", True), True),
            name=str(item.get("channelName", "") or ""),
        )

    async def _ptz_channels(self) -> dict[int, tuple[bool, bool, bool]]:
        """Map each channel that can move to what it can move.

        A missing support flag means the device did not say, so the axis stays
        available: hiding a button that works is worse than one that does nothing.
        """
        try:
            data = await self.client.get("PTZCtrl/channels")
        except IsapiError:
            return {}

        channels: dict[int, tuple[bool, bool, bool]] = {}
        for item in as_list(dig(data, "PTZChannelList.PTZChannel", [])):
            channel = as_int(item.get("id"))
            if not channel or not as_bool(item.get("enabled"), True):
                continue
            channels[channel] = (
                as_bool(item.get("panSupport"), True),
                as_bool(item.get("tiltSupport"), True),
                as_bool(item.get("zoomSupport"), True),
            )
        return channels

    # -------------------------------------------------------------------- events

    async def async_load_events(self) -> None:
        """Attach the detection types each camera reports to that camera."""
        triggers = await self._trigger_list()
        specs = self._specs_from_triggers(triggers)
        await self._complete_from_channel_capabilities(specs)

        for camera in self.cameras.values():
            camera.events = {key: spec for (channel, key), spec in specs.items() if channel == camera.channel}

        # Alarm inputs belong to the device, not to a camera: their triggers carry an
        # IO port and no channel. They get a camera of their own so the platforms,
        # which all speak cameras, can still build the entities.
        device_specs = {
            key: spec for (channel, key), spec in specs.items() if channel not in self.cameras and spec.io_port
        }
        self.device_camera = self._device_camera(device_specs) if device_specs else None
        await self.async_refresh_event_states()

    @property
    def event_cameras(self) -> list[Camera]:
        """Every camera-like thing that can report detections."""
        cameras = list(self.cameras.values())
        if self.device_camera is not None:
            cameras.append(self.device_camera)
        return cameras

    def _device_camera(self, specs: dict[str, EventChannel]) -> Camera:
        """Stand in for the device when a detection has no camera of its own."""
        assert self.identity is not None
        return Camera(
            channel=DEVICE_CHANNEL,
            name=self.identity.name,
            serial=self.identity.serial,
            model=self.identity.model,
            firmware=self.identity.firmware,
            is_ip=False,
            proxied=False,
            events=specs,
        )

    async def _trigger_list(self) -> list[dict]:
        try:
            data = await self.client.get("Event/triggers")
        except IsapiError:
            return []
        return as_list(
            dig(data, "EventNotification.EventTriggerList.EventTrigger")
            or dig(data, "EventTriggerList.EventTrigger", [])
        )

    def _specs_from_triggers(self, triggers: list[dict]) -> dict[tuple[int, str], EventChannel]:
        specs: dict[tuple[int, str], EventChannel] = {}
        for trigger in triggers:
            spec = self._spec_from_trigger(trigger)
            if spec is not None:
                specs[(spec.channel, spec.signal_key)] = spec
        return specs

    def _spec_from_trigger(self, trigger: dict) -> EventChannel | None:
        if not isinstance(trigger, dict):
            return None
        raw_types = as_list(trigger.get("eventType")) or [trigger.get("id")]
        kind = None
        for raw in raw_types:
            if isinstance(raw, dict):
                raw = raw.get("#text")
            kind = self._kind(str(raw or ""))
            if kind is not None:
                break
        if kind is None:
            return None

        channel = as_int(trigger.get("videoInputChannelID"))
        if not channel:
            channel = as_int(trigger.get("dynVideoInputChannelID"))
        io_port = as_int(trigger.get("inputIOPortID"))
        if kind.family == FAMILY_IO and not io_port:
            io_port = as_int(trigger.get("dynInputIOPortID"))
        if not channel and not io_port:
            channel = self._channel_from_id(trigger.get("id"))

        camera = self.cameras.get(channel)
        if kind.family == FAMILY_IO:
            proxied = bool(trigger.get("dynInputIOPortID"))
        elif camera is not None:
            proxied = camera.proxied
        else:
            proxied = bool(trigger.get("dynVideoInputChannelID"))

        notifications = []
        for entry in as_list(dig(trigger, "EventTriggerNotificationList.EventTriggerNotification", [])):
            method = entry.get("notificationMethod") if isinstance(entry, dict) else entry
            if method:
                notifications.append(str(method))

        return EventChannel(
            key=kind.key,
            channel=channel,
            io_port=io_port,
            url=self._event_url(kind.key, channel, io_port, proxied),
            proxied=proxied,
            notifications=tuple(notifications),
        )

    @staticmethod
    def _kind(raw: str):
        """Map a device event name onto a known detection type."""
        value = raw.strip().lower()
        kind = EVENT_KIND_BY_ALIAS.get(value)
        if kind is not None:
            return kind
        if "-" in value:
            return EVENT_KIND_BY_ALIAS.get(value.split("-", 1)[0])
        return None

    @staticmethod
    def _channel_from_id(raw: Any) -> int:
        if isinstance(raw, list):
            raw = raw[0] if raw else None
        if isinstance(raw, dict):
            raw = raw.get("#text")
        if not raw or "-" not in str(raw):
            return 0
        return as_int(str(raw).rsplit("-", 1)[1])

    @staticmethod
    def _event_url(key: str, channel: int, io_port: int, proxied: bool) -> str:
        kind = EVENT_KIND_BY_ALIAS[key]
        if kind.family == FAMILY_BASIC:
            prefix = (
                f"ContentMgmt/InputProxy/channels/{channel}/video"
                if proxied
                else f"System/Video/inputs/channels/{channel}"
            )
            return f"{prefix}/{kind.slug}"
        if kind.family == FAMILY_IO:
            return f"ContentMgmt/IOProxy/{kind.slug}/{io_port}" if proxied else f"System/IO/{kind.slug}/{io_port}"
        if kind.family == FAMILY_PIR:
            return kind.slug
        if kind.family == FAMILY_THERMAL:
            return f"Thermal/channels/{channel}/{kind.slug}"
        return f"Smart/{kind.slug}/{channel}"

    async def _complete_from_channel_capabilities(self, specs: dict[tuple[int, str], EventChannel]) -> None:
        """Ask the device which events each channel supports and fill the gaps."""
        try:
            data = await self.client.get("Event/channels/capabilities")
        except IsapiError:
            return

        prefixes = await self._trigger_prefixes()
        pending: list[tuple[int, str]] = []
        for entry in as_list(dig(data, "ChannelEventCapList.ChannelEventCap", [])):
            if not isinstance(entry, dict):
                continue
            channel = as_int(entry.get("channelID"))
            if not channel:
                continue
            for name in self._capability_names(entry):
                kind = self._kind(name)
                if kind is None or (channel, kind.key) in specs:
                    continue
                pending.append((channel, name))

        semaphore = asyncio.Semaphore(MAX_PARALLEL)

        async def load(channel: int, name: str) -> EventChannel | None:
            kind = self._kind(name)
            if kind is None:
                return None
            prefix = prefixes.get(name.lower()) or prefixes.get(kind.key) or name
            async with semaphore:
                with suppress(IsapiError):
                    data = await self.client.get(f"Event/triggers/{prefix}-{channel}")
                    trigger = dig(data, "EventTrigger", {})
                    if isinstance(trigger, dict) and trigger:
                        return self._spec_from_trigger({**trigger, "videoInputChannelID": channel})
            camera = self.cameras.get(channel)
            proxied = camera.proxied if camera is not None else False
            return EventChannel(
                key=kind.key,
                channel=channel,
                io_port=0,
                url=self._event_url(kind.key, channel, 0, proxied),
                proxied=proxied,
                notifications=("center",),
            )

        for spec in await asyncio.gather(*(load(channel, name) for channel, name in pending)):
            if spec is not None:
                specs.setdefault((spec.channel, spec.signal_key), spec)

    @staticmethod
    def _capability_names(entry: dict) -> list[str]:
        raw = entry.get("eventType")
        if isinstance(raw, dict):
            raw = raw.get("@opt") or raw.get("#text") or ""
        return [name.strip() for name in str(raw or "").split(",") if name.strip()]

    async def _trigger_prefixes(self) -> dict[str, str]:
        """Map lower-cased event names to the id prefix the device uses."""
        prefixes: dict[str, str] = {}
        for trigger in await self._trigger_list():
            if not isinstance(trigger, dict):
                continue
            raw_id = str(trigger.get("id", "") or "")
            if "-" not in raw_id:
                continue
            prefix = raw_id.rsplit("-", 1)[0]
            raw_type = trigger.get("eventType")
            if isinstance(raw_type, list):
                raw_type = raw_type[0] if raw_type else None
            if isinstance(raw_type, dict):
                raw_type = raw_type.get("#text")
            if raw_type:
                prefixes[str(raw_type).lower()] = prefix
                kind = self._kind(str(raw_type))
                if kind is not None:
                    prefixes.setdefault(kind.key, prefix)
        return prefixes

    async def async_refresh_event_states(self) -> None:
        """Read the enabled flag of every known detection."""
        specs = [spec for camera in self.event_cameras for spec in camera.events.values()]
        if not specs:
            return
        semaphore = asyncio.Semaphore(MAX_PARALLEL)

        async def read(spec: EventChannel) -> tuple[tuple[int, str], bool] | None:
            async with semaphore:
                try:
                    data = await self.client.get(spec.url)
                except IsapiError:
                    return None
            return (spec.channel, spec.signal_key), self._enabled_from(data)

        for result in await asyncio.gather(*(read(spec) for spec in specs)):
            if result is not None:
                self.event_states[result[0]] = result[1]

    @staticmethod
    def _enabled_from(data: dict) -> bool:
        root = next(iter(data.values()), None) if isinstance(data, dict) else None
        if isinstance(root, dict) and "enabled" in root:
            return as_bool(root.get("enabled"), True)
        return True

    async def async_set_event_state(self, spec: EventChannel, enabled: bool) -> None:
        """Flip the enabled flag of one detection type."""
        document = await self.client.get_text(spec.url)
        element = parse(document)
        if not set_text(element, "enabled", "true" if enabled else "false"):
            raise IsapiError(f"{spec.url} has no enabled flag to change")
        await self.client.put(spec.url, serialize(element))
        self.event_states[(spec.channel, spec.signal_key)] = enabled

    def leftover_entities(self, entry: ConfigEntry) -> dict[int, list[str]]:
        """Entities the registry still holds for a channel the device does not have.

        Nothing removes them: a device that answers notSupport for a channel for a
        moment would otherwise take a real camera's name, area and history with it.
        Naming them lets the user delete them in one go.
        """
        if not self.absent_cameras:
            return {}
        registry = er.async_get(self.client.hass)
        existing = er.async_entries_for_config_entry(registry, entry.entry_id)
        found: dict[int, list[str]] = {}
        for camera in self.absent_cameras:
            prefix = f"{camera.serial}_"
            found[camera.channel] = sorted(item.entity_id for item in existing if item.unique_id.startswith(prefix))
        return {channel: ids for channel, ids in found.items() if ids}

    # ------------------------------------------------------------------- storage

    async def async_load_storage(self) -> None:
        """Read the recording volumes of a recorder."""
        try:
            data = await self.client.get("ContentMgmt/Storage")
        except IsapiError:
            self.storage = []
            return

        volumes: list[StorageVolume] = []
        # The document root is lower case on the devices seen so far; accept both.
        storage = dig(data, "storage") or dig(data, "Storage") or {}
        if not isinstance(storage, dict):
            storage = {}
        for kind, group, name_key in (("hdd", "hddList", "hddName"), ("nas", "nasList", "path")):
            for item in _flatten(dig(storage, f"{group}.{kind}", []), kind):
                index = item.get("id") or item.get("@id") or len(volumes) + 1
                volumes.append(
                    StorageVolume(
                        id=f"{kind}{index}",
                        name=str(item.get(name_key) or item.get("nasName") or f"{kind.upper()} {index}"),
                        kind=kind.upper(),
                        status=str(item.get("status", "") or "unknown"),
                        capacity_mb=as_int(item.get("capacity")),
                        free_mb=as_int(item.get("freeSpace")),
                        address=str(item.get("ipAddress", "") or ""),
                    )
                )
        self.storage = volumes

    # ------------------------------------------------------------------- outputs

    async def async_load_outputs(self) -> None:
        """Read the relay outputs of a recorder."""
        outputs = await self._listed_outputs()
        if not outputs:
            # Firmware that will not list its outputs still counts them in its
            # capabilities, and answers for each port one at a time.
            outputs = [
                IoOutput(port=port, name=f"Output {port}", state="off")
                for port in range(1, self.io_ports["outputs"] + 1)
            ]
            for output in outputs:
                state = await self._output_state(output.port)
                if state:
                    output.state = state
        self.outputs = outputs

    async def _listed_outputs(self) -> list[IoOutput]:
        try:
            data = await self.client.get("System/IO/outputs")
        except IsapiError:
            return []

        outputs = []
        for item in as_list(dig(data, "IOOutputPortList.IOOutputPort", [])):
            if not isinstance(item, dict):
                continue
            port = as_int(item.get("id"))
            if not port:
                continue
            outputs.append(
                IoOutput(
                    port=port,
                    name=str(item.get("name") or f"Output {port}"),
                    state=str(item.get("IOState", "") or "off").lower(),
                )
            )
        return outputs

    async def _output_state(self, port: int) -> str:
        try:
            data = await self.client.get(f"System/IO/outputs/{port}/status")
        except IsapiError:
            return ""
        state = str(dig(data, "IOPortData.outputState", "") or "").lower()
        if state in {"high", "active", "on", "true"}:
            return "on"
        if state in {"low", "inactive", "off", "false"}:
            return "off"
        return ""

    async def async_set_output(self, port: int, turn_on: bool) -> None:
        """Pulse a relay output on or off."""
        state = "high" if turn_on else "low"
        body = f'<IOPortData version="2.0" xmlns="{ISAPI_NS}"><outputState>{state}</outputState></IOPortData>'
        await self.client.put(f"System/IO/outputs/{port}/trigger", body)
        for output in self.outputs:
            if output.port == port:
                output.state = "on" if turn_on else "off"

    # ------------------------------------------------------------------- holiday

    async def async_load_holiday(self) -> None:
        """Read the holiday schedule flag."""
        try:
            data = await self.client.get("System/Holidays")
        except IsapiError:
            return
        holiday = dig(data, "Holiday", {})
        if isinstance(holiday, dict) and "enabled" in holiday:
            self.holiday_enabled = as_bool(holiday.get("enabled"))

    async def async_set_holiday(self, enabled: bool) -> None:
        """Enable or disable the recorder holiday schedule."""
        document = await self.client.get_text("System/Holidays")
        element = parse(document)
        if not set_text(element, "enabled", "true" if enabled else "false"):
            raise IsapiError("System/Holidays has no enabled flag to change")
        await self.client.put("System/Holidays", serialize(element))
        self.holiday_enabled = enabled

    # --------------------------------------------------------------- alarm server

    async def async_load_alert_host(self) -> bool:
        """Whether the device currently keeps this instance among its alert hosts."""
        if not self.alert_callback:
            self.alert_host_registered = False
            return False

        try:
            data = await self.client.get("Event/notification/httpHosts")
        except IsapiError:
            return self.alert_host_registered

        hosts = [host for host in as_list(dig(data, "HttpHostNotificationList.HttpHostNotification", []))]
        self.alarm_hosts = [
            {
                "address": str(host.get("ipAddress") or host.get("hostName") or ""),
                "port_no": str(host.get("portNo") or ""),
                "path": str(host.get("url") or ""),
            }
            for host in hosts
            if isinstance(host, dict)
        ]
        fields = alarm_host_fields(self.alert_callback)
        for host in hosts:
            if isinstance(host, dict) and _is_alert_host(host, self.alert_callback, fields):
                self._remember_alarm_host(host)
                self.alert_host_registered = True
                return True

        self.alarm_host = {}
        self.alert_host_registered = False
        return False

    async def async_configure_alarm_server(self, callback_url: str) -> bool:
        """Register this Home Assistant instance as an alert host."""
        self.alert_callback = callback_url
        self.alert_slot_taken_by = None
        try:
            data = await self.client.get("Event/notification/httpHosts")
        except IsapiError as err:
            _LOGGER.debug("Device %s did not report its alert hosts: %s", self.client.host, err)
            return False

        hosts = as_list(dig(data, "HttpHostNotificationList.HttpHostNotification", []))
        hosts = [host for host in hosts if isinstance(host, dict)]
        fields = alarm_host_fields(callback_url)

        for host in hosts:
            if _is_alert_host(host, callback_url, fields):
                self._remember_alarm_host(host)
                self.alert_host_registered = True
                _LOGGER.debug("Device %s already posts its alerts to %s", self.client.host, callback_url)
                return True

        stale = self._stale_alert_host(hosts, fields)
        if stale is not None:
            position, corrected = stale
            replaced = [*hosts[:position], corrected, *hosts[position + 1 :]]
            await self.client.put("Event/notification/httpHosts", self._hosts_document(replaced))
            self._remember_alarm_host(corrected)
            self.alert_host_registered = True
            _LOGGER.debug(
                "Device %s held this entry on another port; rewritten for %s",
                self.client.host,
                callback_url,
            )
            return True

        kept = hosts[:-1] if len(hosts) >= MAX_ALARM_HOSTS else hosts
        candidate = {
            "id": str(max((as_int(host.get("id")) for host in kept), default=0) + 1),
            **fields,
        }
        try:
            await self.client.put("Event/notification/httpHosts", self._hosts_document([*kept, candidate]))
        except IsapiError as err:
            # A refusal of the account is not a full slot and must keep failing loudly.
            if not hosts or not err.refused:
                raise
            _LOGGER.debug(
                "Device %s refused an extra alert host (%s), looking for a slot to take",
                self.client.host,
                err,
            )
            replaced = self._replace_alert_host(hosts, fields)
            if replaced is None:
                self.alert_slot_taken_by = _describe_host(hosts[0])
                _LOGGER.debug(
                    "Device %s keeps one alert host and it belongs to %s%s, leaving it alone",
                    self.client.host,
                    self.alert_slot_taken_by["address"],
                    self.alert_slot_taken_by["path"],
                )
                return False
            await self.client.put("Event/notification/httpHosts", self._hosts_document(replaced))
            candidate = next(host for host in replaced if _is_alert_host(host, callback_url, fields))
            _LOGGER.debug("Device %s accepted %s in place of the entry it held", self.client.host, callback_url)

        self._remember_alarm_host(candidate)
        self.alert_host_registered = True
        return True

    @staticmethod
    def _stale_alert_host(hosts: list[dict], fields: dict[str, str]) -> tuple[int, dict] | None:
        """Our own entry, still holding a port this instance no longer serves.

        The entry is rewritten where it stands, keeping its id and its notification
        settings: adding a second one would leave a dead address behind and spend a slot.
        """
        for position, host in enumerate(hosts):
            if not _is_our_entry(host, fields):
                continue
            port = str(host.get("portNo") or "")
            if not port or port == fields["portNo"]:
                continue
            base = {key: value for key, value in host.items() if key not in ("ipAddress", "hostName")}
            return position, {**base, **fields, "id": str(host.get("id") or position + 1)}
        return None

    @staticmethod
    def _replace_alert_host(hosts: list[dict], fields: dict[str, str]) -> list[dict] | None:
        """Put this instance where an existing entry is, keeping that entry's id.

        Only an entry that posts nowhere, or one that already carries our path, is
        taken over. A live entry belonging to another tool is left alone: on a device
        with a single slot, that is someone else's working setup.
        """
        index = next((position for position, host in enumerate(hosts) if _is_placeholder(host)), None)
        if index is None:
            index = next((position for position, host in enumerate(hosts) if _shares_our_path(host, fields)), None)
        if index is None:
            return None
        # Only the id is kept: the address of the entry being taken over must not
        # survive next to the one this instance registers.
        replacement = {"id": str(hosts[index].get("id") or index + 1), **fields}
        return [*hosts[:index], replacement, *hosts[index + 1 :]]

    async def async_take_over_alert_host(self, callback_url: str) -> bool:
        """Take the only slot, replacing whatever entry holds it.

        Only called after the user agreed to it from the repair.
        """
        self.alert_callback = callback_url
        try:
            data = await self.client.get("Event/notification/httpHosts")
        except IsapiError as err:
            _LOGGER.debug("Device %s did not report its alert hosts: %s", self.client.host, err)
            return False

        hosts = as_list(dig(data, "HttpHostNotificationList.HttpHostNotification", []))
        hosts = [host for host in hosts if isinstance(host, dict)]
        fields = alarm_host_fields(callback_url)
        if not hosts:
            return False

        index = next(
            (position for position, host in enumerate(hosts) if not _is_alert_host(host, callback_url, fields)),
            len(hosts) - 1,
        )
        replacement = {"id": str(hosts[index].get("id") or index + 1), **fields}
        replaced = [*hosts[:index], replacement, *hosts[index + 1 :]]
        await self.client.put("Event/notification/httpHosts", self._hosts_document(replaced))

        self._remember_alarm_host(replacement)
        self.alert_host_registered = True
        self.alert_slot_taken_by = None
        _LOGGER.debug("Device %s now posts its alerts to %s", self.client.host, callback_url)
        return True

    async def async_remove_alarm_host(self, callback_url: str) -> bool:
        """Take this Home Assistant instance back out of the device's alert hosts.

        Called when the entry is unloaded, so a device never keeps posting to an
        address that no longer listens.
        """
        try:
            data = await self.client.get("Event/notification/httpHosts")
        except IsapiError as err:
            _LOGGER.debug("Device %s did not report its alert hosts: %s", self.client.host, err)
            return False

        hosts = as_list(dig(data, "HttpHostNotificationList.HttpHostNotification", []))
        hosts = [host for host in hosts if isinstance(host, dict)]
        fields = alarm_host_fields(callback_url)
        self.alert_callback = callback_url
        remaining = [host for host in hosts if not _is_our_entry(host, fields)]
        self.alarm_host = {}
        if len(remaining) == len(hosts):
            _LOGGER.debug("Device %s does not post its alerts to %s", self.client.host, callback_url)
            self.alert_host_registered = False
            return False

        try:
            # An empty list is what most firmware expects here, but a device that
            # refuses it keeps the host rather than ending up with a broken list.
            await self.client.put("Event/notification/httpHosts", self._hosts_document(remaining))
        except IsapiError as err:
            if remaining:
                _LOGGER.debug("Device %s refused an alert host list without this instance: %s", self.client.host, err)
                return False
            if not await self._async_leave_placeholder(hosts, callback_url, fields, err):
                return False
        else:
            if not remaining and not await self._async_host_is_gone(callback_url, fields):
                # Some firmware answers an empty list with statusCode 1 and keeps the
                # entry, so the write alone says nothing.
                _LOGGER.debug(
                    "Device %s accepted an empty alert host list but kept the entry, leaving a placeholder",
                    self.client.host,
                )
                if not await self._async_leave_placeholder(hosts, callback_url, fields, None):
                    return False

        _LOGGER.debug("Device %s no longer posts its alerts to %s", self.client.host, callback_url)
        self.alert_host_registered = False
        return True

    async def _async_host_is_gone(self, callback_url: str, fields: dict[str, str]) -> bool:
        """Read the alert hosts back and say whether this instance is still among them."""
        try:
            data = await self.client.get("Event/notification/httpHosts")
        except IsapiError as err:
            _LOGGER.debug("Could not read the alert hosts of %s back: %s", self.client.host, err)
            return True
        hosts = as_list(dig(data, "HttpHostNotificationList.HttpHostNotification", []))
        return not any(isinstance(host, dict) and _is_alert_host(host, callback_url, fields) for host in hosts)

    async def _async_leave_placeholder(
        self,
        hosts: list[dict],
        callback_url: str,
        fields: dict[str, str],
        error: IsapiError | None,
    ) -> bool:
        """Replace the last host with one that posts nowhere, for devices that keep one."""
        removed = next((host for host in hosts if _is_alert_host(host, callback_url, fields)), {})
        placeholder = {"id": str(removed.get("id") or 1), **PLACEHOLDER_ALERT_HOST}
        _LOGGER.debug(
            "Device %s will not drop this instance (%s), leaving a placeholder instead",
            self.client.host,
            error or "it accepted the list and kept the entry",
        )
        try:
            await self.client.put("Event/notification/httpHosts", self._hosts_document([placeholder]))
        except IsapiError as err:
            _LOGGER.debug("Device %s refused the placeholder alert host: %s", self.client.host, err)
            return False
        return True

    def _remember_alarm_host(self, host: dict) -> None:
        """Keep the registered alarm host so it can be shown as diagnostic state."""
        self.alarm_host = {
            "protocol_type": str(host.get("protocolType", "")),
            "address": str(host.get("ipAddress") or host.get("hostName") or ""),
            "port_no": str(host.get("portNo", "")),
            "path": str(host.get("url", "")),
        }

    @staticmethod
    def _hosts_document(hosts: list[dict]) -> str:
        entries = []
        for host in hosts:
            fields = "".join(
                f"<{key}>{host[key]}</{key}>"
                for key in (
                    "id",
                    "url",
                    "protocolType",
                    "parameterFormatType",
                    "addressingFormatType",
                    "ipAddress",
                    "hostName",
                    "portNo",
                    "httpAuthenticationMethod",
                )
                if host.get(key) not in (None, "")
            )
            entries.append(f"<HttpHostNotification>{fields}</HttpHostNotification>")
        return (
            f'<HttpHostNotificationList version="2.0" xmlns="{ISAPI_NS}">{"".join(entries)}</HttpHostNotificationList>'
        )

    # ------------------------------------------------------------------- actions

    async def async_reboot(self) -> None:
        """Reboot the device."""
        await self.client.put("System/reboot", f'<Reboot version="2.0" xmlns="{ISAPI_NS}"><mode>full</mode></Reboot>')

    async def async_move_ptz(self, channel: int, pan: int, tilt: int, zoom: int, duration_ms: int = 500) -> None:
        """Move a PTZ camera.

        A duration of zero switches to continuous movement, which runs until a
        stop command arrives.
        """
        speeds = f"<pan>{pan}</pan><tilt>{tilt}</tilt><zoom>{zoom}</zoom>"
        if duration_ms <= 0:
            await self.client.put(
                f"PTZCtrl/channels/{channel}/continuous",
                f'<PTZData version="2.0" xmlns="{ISAPI_NS}">{speeds}</PTZData>',
            )
            return
        await self.client.put(
            f"PTZCtrl/channels/{channel}/momentary",
            f'<PTZData version="2.0" xmlns="{ISAPI_NS}">{speeds}'
            f"<Momentary><duration>{duration_ms}</duration></Momentary></PTZData>",
        )

    async def async_load_ptz_position(self, channel: int) -> None:
        """Read where a camera points.

        Only asked for when something is watching, because it costs a request per
        camera per poll and several models answer with zeros forever.
        """
        camera = self.cameras.get(channel)
        if camera is None:
            return

        try:
            data = await self.client.get(f"PTZCtrl/channels/{channel}/status")
        except IsapiError:
            camera.pan_position = camera.tilt_position = camera.zoom_position = None
            return

        high = dig(data, "PTZStatus.AbsoluteHigh", {})
        camera.pan_position = as_float(dig(high, "azimuth", None), None)
        camera.tilt_position = as_float(dig(high, "elevation", None), None)
        camera.zoom_position = as_float(dig(high, "absoluteZoom", None), None)

    async def async_goto_preset(self, channel: int, preset: int) -> None:
        """Send the head to a position the device already knows."""
        await self.client.put(
            f"PTZCtrl/channels/{channel}/presets/{preset}/goto",
            f'<PTZPreset version="2.0" xmlns="{ISAPI_NS}"><id>{preset}</id></PTZPreset>',
        )

    async def async_presets(self, channel: int) -> dict[int, str]:
        """Read the presets stored on the device, by number."""
        try:
            data = await self.client.get(f"PTZCtrl/channels/{channel}/presets")
        except IsapiError:
            return {}

        presets: dict[int, str] = {}
        for item in as_list(dig(data, "PTZPresetList.PTZPreset", [])):
            number = as_int(item.get("id"))
            if number:
                presets[number] = str(item.get("presetName", "") or "")
        return presets

    async def async_ptz_stop(self, channel: int) -> None:
        """Stop a camera that is moving continuously."""
        await self.async_move_ptz(channel, 0, 0, 0, 0)

    async def async_snapshot(self, stream: Stream, width: int | None = None, height: int | None = None) -> bytes:
        """Fetch a JPEG still image for a stream.

        The frontend asks for the size it will display, and a device produces a small JPEG
        far faster than a full one. Asking for the stream's own resolution on every card is
        what makes a dashboard with a dozen cameras time out on the slowest of them.
        """
        sizes: list[tuple[int, int] | None] = []
        if width and height:
            sizes.append((min(width, stream.width or width), min(height, stream.height or height)))
        if stream.width and stream.height:
            sizes.append((stream.width, stream.height))
        if not sizes:
            sizes.append(None)

        paths = (
            f"Streaming/channels/{stream.id}/picture",
            f"ContentMgmt/StreamingProxy/channels/{stream.id}/picture",
        )
        started = time.monotonic()
        reason = "nothing asked"
        # A device serves a handful of connections; a dashboard asks for every camera at
        # once, and the requests that lose the race come back empty.
        async with self._snapshot_gate:
            for size in sizes:
                params = (
                    {
                        "videoResolutionWidth": str(size[0]),
                        "videoResolutionHeight": str(size[1]),
                    }
                    if size
                    else {}
                )
                for path in paths:
                    try:
                        data = await self.client.get_bytes(path, **params)
                    except IsapiError as err:
                        reason = str(err)
                        continue
                    if data and not data.startswith(b"<?xml"):
                        self.snapshot_health[stream.id] = {
                            "ok": True,
                            "at": dt_util.utcnow().isoformat(),
                            "ms": round((time.monotonic() - started) * 1000),
                            "bytes": len(data),
                            "asked": list(size) if size else None,
                        }
                        return data
                    reason = _refusal(data)
        self.snapshot_health[stream.id] = {
            "ok": False,
            "at": dt_util.utcnow().isoformat(),
            "ms": round((time.monotonic() - started) * 1000),
            "asked": list(sizes[0]) if sizes[0] else None,
            "error": reason,
        }
        raise IsapiError(f"No snapshot available for stream {stream.id}")

    def stream_source(self, stream: Stream) -> str:
        """Build the RTSP URL Home Assistant hands to the stream worker."""
        host = self.client.host.split("://", 1)[-1].split("/", 1)[0]
        host = host.split(":", 1)[0]
        user = quote(self.client.username, safe="")
        password = quote(self.client.password, safe="")
        return f"rtsp://{user}:{password}@{host}:{self.rtsp_port}/Streaming/channels/{stream.id}"

    # --------------------------------------------------------------------- alerts

    @property
    def serials(self) -> set[str]:
        """Every serial this device answers to: its own and those of its channels."""
        serials = {camera.serial.lower() for camera in self.cameras.values() if camera.serial}
        if self.identity and self.identity.serial:
            serials.add(self.identity.serial.lower())
        return serials

    def resolve_alert(self, alert: Alert) -> tuple[Camera | None, str | None, int]:
        """Find the camera and the detection an incoming alert belongs to.

        The detection is returned even when no entity exists for it, so the bus
        event still reaches automations built on a detection type this device
        was not configured to report.
        """
        kind = self._kind(alert.event_type)
        if kind is None:
            return None, None, 0

        if kind.family == FAMILY_IO:
            camera = self.device_camera
        else:
            camera = self.cameras.get(alert.channel)
            if camera is None:
                camera = next((item for item in self.cameras.values() if item.serial == alert.serial), None)
            if camera is None and len(self.cameras) == 1:
                camera = next(iter(self.cameras.values()))
        if camera is None:
            return None, None, 0

        port = alert.io_port or 0 if kind.family == FAMILY_IO else 0
        return camera, kind.key, port
