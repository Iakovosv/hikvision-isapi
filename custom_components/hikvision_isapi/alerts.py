"""Receive the event notifications a device pushes over HTTP."""

from __future__ import annotations

import logging
from typing import Any

from aiohttp import web
from homeassistant.components.http import HomeAssistantView
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_call_later

from .const import ALERT_CLEAR_SECONDS, ALERT_PATH, DOMAIN, EVENT_FIRED
from .models import Alert
from .xmlutil import as_int, dig, load

_LOGGER = logging.getLogger(__name__)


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

    @callback
    def _dispatch(self, alert: Alert, source: str | None) -> None:
        """Fan the alert out to the entries that know this camera."""
        for entry_id, runtime in self.hass.data.get(DOMAIN, {}).items():
            camera, key, port = runtime.hub.resolve_alert(alert)
            if camera is None or key is None:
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
