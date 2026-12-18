"""Shared fixtures: a canned ISAPI device that needs no network."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.hikvision_isapi.const import DOMAIN

from .documents import (
    ANALOG_CHANNELS,
    CHANNEL_CAPABILITIES,
    DEVICE_INFO,
    EVENT_TRIGGERS,
    FIELD_DETECTION,
    HOLIDAYS,
    HTTP_HOSTS,
    IO_INPUTS,
    IO_OUTPUTS,
    LINE_DETECTION,
    MOTION_DETECTION,
    PROXY_CHANNELS,
    PTZ_CHANNELS,
    STORAGE,
    STREAMS,
)

pytest_plugins = "pytest_homeassistant_custom_component"

ENTRY_DATA = {
    CONF_HOST: "192.168.1.100",
    CONF_USERNAME: "admin",
    CONF_PASSWORD: "secret",
    "verify_ssl": True,
    "rtsp_port": 554,
    "alarm_server": True,
}


class FakeClient:
    """Stands in for IsapiClient with canned documents."""

    def __init__(self, *args, **kwargs) -> None:
        """Accept the real constructor signature."""
        self.hass = args[0] if args else kwargs.get("hass")
        self.host = args[1] if len(args) > 1 else kwargs.get("host", "http://192.168.1.100")
        self.username = "admin"
        self.password = "secret"
        self.locked = False
        self.bytes_requests: list[tuple[str, dict[str, str]]] = []
        self.fail_next_bytes = 0
        self.reject_hosts = False
        self.forbid_hosts = False
        self.refuse_extra_hosts = False
        self.ignore_empty_list = False
        self.host_limit: int | None = None
        self.unsupported: set[str] = set()
        self.writes: list[tuple[str, str]] = []
        self.documents: dict[str, str] = {
            "System/deviceInfo": DEVICE_INFO,
            "ContentMgmt/InputProxy/channels": PROXY_CHANNELS,
            "System/Video/inputs/channels": ANALOG_CHANNELS,
            "Streaming/channels": STREAMS,
            "PTZCtrl/channels": PTZ_CHANNELS,
            "Event/triggers": EVENT_TRIGGERS,
            "Event/channels/capabilities": CHANNEL_CAPABILITIES,
            "Event/triggers/FieldDetection-1": FIELD_DETECTION,
            "Event/triggers/LineDetection-1": LINE_DETECTION,
            "ContentMgmt/InputProxy/channels/1/video/motionDetection": MOTION_DETECTION,
            "ContentMgmt/InputProxy/channels/2/video/motionDetection": MOTION_DETECTION,
            "Smart/FieldDetection/1": FIELD_DETECTION,
            "Smart/LineDetection/1": LINE_DETECTION,
            "ContentMgmt/Storage": STORAGE,
            "System/IO/outputs": IO_OUTPUTS,
            "System/IO/inputs/1": IO_INPUTS,
            "System/Holidays": HOLIDAYS,
            "Event/notification/httpHosts": HTTP_HOSTS,
        }

    async def get(self, path: str, **params: str) -> dict:
        from custom_components.hikvision_isapi.api import IsapiError
        from custom_components.hikvision_isapi.xmlutil import load

        if path in self.unsupported:
            raise IsapiError(f"Device refused {path} (notSupport)", status=403, sub_status="notSupport")

        document = self.documents.get(path)
        if document is None:
            lowered = {key.lower(): value for key, value in self.documents.items()}
            document = lowered.get(path.lower())
        if document is None:
            raise IsapiError(f"no canned response for {path}")
        return load(document)

    async def get_text(self, path: str) -> str:
        lowered = {key.lower(): value for key, value in self.documents.items()}
        return lowered[path.lower()]

    async def get_bytes(self, path: str, **params: str) -> bytes:
        from custom_components.hikvision_isapi.api import IsapiError

        self.bytes_requests.append((path, dict(params)))
        if self.fail_next_bytes:
            self.fail_next_bytes -= 1
            raise IsapiError("device is busy", status=503)
        return b"\xff\xd8\xff\xe0jpeg"

    async def put(self, path: str, data: str) -> dict:
        from custom_components.hikvision_isapi.api import IsapiError

        self.writes.append((path, data))
        if path.lower() == "event/notification/httphosts":
            if self.forbid_hosts:
                from custom_components.hikvision_isapi.api import IsapiForbiddenError

                raise IsapiForbiddenError("no permission", status=403, sub_status="noPermission")
            if self.reject_hosts:
                raise IsapiError("device refused the change", refused=True)
            if self.refuse_extra_hosts and data.count("<HttpHostNotification>") > 1:
                from custom_components.hikvision_isapi.api import IsapiForbiddenError

                raise IsapiForbiddenError(
                    "Tag 9 is invalid (two root tags)",
                    status=403,
                    sub_status="invalidOperation",
                    refused=True,
                )
            if self.host_limit is not None:
                count = data.count("<HttpHostNotification>")
                if count == 0 or count > self.host_limit:
                    raise IsapiError("device refused the host list", sub_status="invalidOperation", refused=True)
            if self.ignore_empty_list and data.count("<HttpHostNotification>") == 0:
                return {}
        self.documents[path] = data
        return {}

    def path_url(self, path: str) -> str:
        return f"{self.host}/ISAPI/{path.lstrip('/')}"

    async def request(self, method: str, path: str, payload: str | None = None) -> str:
        cleaned = path.strip().lstrip("/")
        if cleaned.lower().startswith("isapi/"):
            cleaned = cleaned[6:]
        if method.upper() == "GET":
            return await self.get_text(cleaned)
        self.writes.append((cleaned, payload or ""))
        return "<ResponseStatus><statusCode>1</statusCode></ResponseStatus>"

    async def probe(self) -> dict:
        return await self.get("System/deviceInfo")

    async def close(self) -> None:
        return None


@pytest.fixture
def fake_client() -> FakeClient:
    """Return a fake device."""
    return FakeClient(None, "http://192.168.1.100")


@pytest.fixture
def custom_integrations(enable_custom_integrations):
    """Enable the local integration directory."""
    return enable_custom_integrations


@pytest.fixture
async def entry(hass, custom_integrations):
    """A configured NVR."""
    hass.config.external_url = "http://192.168.1.10:8123"
    entry = MockConfigEntry(
        domain=DOMAIN,
        data=ENTRY_DATA,
        unique_id="DS-7608NXI0120260101",
        title="Test NVR",
    )
    entry.add_to_hass(hass)

    client = FakeClient(hass, "http://192.168.1.100", "admin", "secret")
    with patch("custom_components.hikvision_isapi.IsapiClient", lambda *args, **kwargs: client):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry
