"""Receive the event notifications a device pushes over HTTP."""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urlsplit

from aiohttp import web
from homeassistant.components.http import HomeAssistantView
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from .const import ALERT_CLEAR_SECONDS, ALERT_PATH, CONF_ALARM_SERVER, CONF_ALERT_URL, DOMAIN, EVENT_FIRED
from .models import Alert
from .xmlutil import as_int, dig, load

_LOGGER = logging.getLogger(__name__)


def _host_address(host: str | None) -> str:
    """The bare address of a device, without scheme, port or path."""
    if not host:
        return ""
    parts = urlsplit(host if "//" in host else f"//{host}")
    return parts.hostname or ""


def alert_url_from_options(entry: ConfigEntry) -> str | None:
    """The address the user typed, which overrides anything Home Assistant guesses."""
    return entry.options.get(CONF_ALERT_URL) or entry.data.get(CONF_ALERT_URL) or None


def alert_callback_url(hass: HomeAssistant, entry: ConfigEntry) -> str | None:
    """Build the URL a device should post alerts to, if there is a usable base."""
    base_url = alert_url_from_options(entry) or hass.config.external_url or hass.config.internal_url
    if not base_url:
        return None

    base_url = base_url.strip()
    if "://" not in base_url:
        # Without a scheme there is no host and no port to split, and the device falls back
        # to port 80, which is where a Home Assistant on 8123 is not listening.
        base_url = f"http://{base_url}"

    callback = base_url.rstrip("/")
    if not callback.endswith(ALERT_PATH):
        callback = f"{callback}{ALERT_PATH}"
    return callback


def unusable_alert_url(url: str, *, explicit: bool = False) -> str | None:
    """Say why a device should not be pointed at this address, if it should not.

    A Hikvision device posts alerts with a plain HTTP request to a literal address.
    The loopback address can never work, so it is refused either way. A local name is
    refused only when it came from Home Assistant's own URL: a user who typed one has
    said it resolves on their network, and their choice is theirs to make.
    """
    host = urlsplit(url).hostname or ""
    if host in ("localhost", "127.0.0.1", "::1"):
        return "loopback"
    if host.endswith(".local") and not explicit:
        return "local_name"
    return None


async def async_set_alert_server(hass: HomeAssistant, entry: ConfigEntry, enabled: bool) -> None:
    """Ask for this instance to be an alert host, or to be released from it.

    The choice is kept in the options, so the reload that follows applies it and a
    restart keeps it.
    """
    if enabled:
        callback = alert_callback_url(hass, entry)
        if callback is None:
            raise HomeAssistantError(
                "Home Assistant has no address the device can reach. Set the Home Assistant URL in "
                "Settings > System > Network, or fill in the alert URL in the options of this integration."
            )
        if unusable_alert_url(callback, explicit=alert_url_from_options(entry) is not None) is not None:
            raise HomeAssistantError(
                f"Home Assistant announces {callback}, which a Hikvision device usually cannot reach. "
                "Set the address in Settings > System > Network to the IP address of this Home Assistant, "
                "or fill in the alert URL in the options of this integration."
            )

    options = {**entry.options, CONF_ALARM_SERVER: enabled}
    if options == entry.options:
        # Home Assistant fires no listener for an unchanged options dict, so writing
        # the same value would do nothing. Reload instead: that re-runs the
        # registration against the device, which is what the user is asking for.
        await hass.config_entries.async_reload(entry.entry_id)
        return
    hass.config_entries.async_update_entry(entry, options=options)


def alert_signal(entry_id: str, channel: int, key: str, port: int = 0) -> str:
    """Dispatcher signal carrying one detection state change."""
    return f"{DOMAIN}_alert_{entry_id}_{channel}_{key}_{port}"


def decode_alert(document: str) -> Alert | None:
    """Turn an EventNotificationAlert document into an Alert."""
    try:
        data = load(document)
    except Exception:  # noqa: BLE001 - a malformed body is simply not an alert
        return None
    root = dig(data, "EventNotificationAlert", {})
    if not isinstance(root, dict):
        return None

    event_type = dig(root, "eventType")
    if not event_type or event_type == "duration":
        event_type = dig(root, "DurationList.Duration.relationEvent")
    if not event_type:
        return None

    state = str(dig(root, "eventState", "active") or "active").lower()
    serial = dig(root, "Extensions.serialNumber") or dig(root, "serialNumber") or ""
    mac = str(dig(root, "macAddress", "") or "").upper()
    target = dig(root, "DetectionRegionList.DetectionRegionEntry.detectionTarget") or dig(root, "targetType") or ""

    return Alert(
        event_type=str(event_type),
        state=state,
        channel=as_int(root.get("channelID")) or as_int(root.get("dynChannelID")),
        io_port=as_int(root.get("inputIOPortID")) or as_int(root.get("dynInputIOPortID")),
        serial=str(serial),
        mac=mac,
        target=str(target),
        raw=root,
    )


async def _request_document(request: web.Request) -> str:
    """Read the XML payload, whether it arrives raw or in a multipart part."""
    if request.content_type.startswith("multipart/"):
        form = await request.post()
        for value in form.values():
            if isinstance(value, str):
                return value
        return ""
    return await request.text()


class AlertView(HomeAssistantView):
    """Endpoint the device posts its notifications to."""

    requires_auth = False
    url = ALERT_PATH
    name = f"api:{DOMAIN}:alert"

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialise the view."""
        self.hass = hass
        self._pending: dict[str, CALLBACK_TYPE] = {}

    async def post(self, request: web.Request) -> web.Response:
        """Handle one notification."""
        try:
            alert = decode_alert(await _request_document(request))
        except Exception as err:  # noqa: BLE001 - a bad body must not break the endpoint
            _LOGGER.debug("Ignoring unreadable event notification from %s: %s", request.remote, err)
            return web.Response(status=200)

        if alert is None:
            return web.Response(status=200)

        self._dispatch(alert, request.remote)
        return web.Response(status=200)

    @staticmethod
    def _owner(alert: Alert, entries: dict[str, Any], source: str | None = None) -> str | None:
        """The entry whose device posted this alert, when the alert names a device we know.

        Matching by channel alone lights up the wrong camera: two devices on one network both
        report channel 1, and a single camera entry will claim anything. The serial the alert
        carries decides, and the address it came from decides when the serial names nothing we
        know — the peer of the request is the device that posted. An alert that matches neither
        keeps the old behaviour rather than being dropped, because some firmware sends nothing
        else.
        """
        serial = (alert.serial or "").strip().lower()
        if serial:
            for entry_id, runtime in entries.items():
                if serial in runtime.hub.serials:
                    return entry_id
        if source:
            for entry_id, runtime in entries.items():
                if _host_address(runtime.hub.client.host) == source:
                    return entry_id
        return None

    @callback
    def _dispatch(self, alert: Alert, source: str | None) -> None:
        """Fan the alert out to the entry that owns the device that posted it."""
        entries = self.hass.data.get(DOMAIN, {})
        owner = self._owner(alert, entries, source)
        for entry_id, runtime in entries.items():
            if owner is not None and entry_id != owner:
                continue
            camera, key, port = runtime.hub.resolve_alert(alert)
            # Recorded before the match is judged, so diagnostics can tell a device that
            # never posted from one whose alert arrived and matched nothing.
            runtime.hub.last_alert = {
                "received": dt_util.utcnow().isoformat(),
                "source": source,
                "event_type": alert.event_type,
                "channel": alert.channel,
                "state": alert.state,
                "matched": camera is not None and key is not None,
            }
            if camera is None or key is None:
                _LOGGER.debug(
                    "Alert %s from %s matched no camera on %s",
                    alert.event_type,
                    source,
                    runtime.hub.client.host,
                )
                continue

            active = alert.state != "inactive"
            signal = alert_signal(entry_id, camera.channel, key, port)
            async_dispatcher_send(self.hass, signal, active, alert)

            self.hass.bus.async_fire(
                EVENT_FIRED,
                {
                    "entry_id": entry_id,
                    "camera": camera.name,
                    "channel": camera.channel,
                    "event": key,
                    "device_event": alert.event_type,
                    "state": alert.state,
                    "target": alert.target,
                    "port": port,
                    "source": source,
                },
            )

            if active:
                self._schedule_clear(signal)
            else:
                self._cancel_clear(signal)

    def _schedule_clear(self, signal: str) -> None:
        """Fall back to inactive in case the device never reports it."""
        self._cancel_clear(signal)

        @callback
        def clear(_now: Any) -> None:
            self._pending.pop(signal, None)
            async_dispatcher_send(self.hass, signal, False, None)

        self._pending[signal] = async_call_later(self.hass, ALERT_CLEAR_SECONDS, clear)

    def _cancel_clear(self, signal: str) -> None:
        if cancel := self._pending.pop(signal, None):
            cancel()
