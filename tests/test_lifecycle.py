"""Lifecycle behaviour: alert host cleanup, repairs, reconfigure, events, triggers."""

from __future__ import annotations

import json
import pathlib
from datetime import timedelta
from unittest.mock import patch

import pytest
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME, CONF_VERIFY_SSL
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.hikvision_isapi.const import (
    ALERT_CLEAR_SECONDS,
    CONF_ALERT_URL,
    DOMAIN,
    EVENT_KINDS,
    FAMILY_IO,
)
from custom_components.hikvision_isapi.device_trigger import async_get_triggers

from .conftest import FakeClient
from .documents import ALERT_DOCUMENT, DEVICE_INFO

ENTRY_DATA = {
    CONF_HOST: "192.168.1.100",
    CONF_USERNAME: "admin",
    CONF_PASSWORD: "secret",
    CONF_VERIFY_SSL: True,
    "rtsp_port": 554,
    "alarm_server": True,
}

ALERT_URL = "http://192.168.1.10:8123/api/hikvision_isapi/alert"
ALERT_PATH = "/api/hikvision_isapi/alert"

STALE_HOSTS = (
    '<HttpHostNotificationList version="2.0" '
    'xmlns="http://www.hikvision.com/ver20/XMLSchema">'
    "<HttpHostNotification><id>3</id><url>/api/hikvision_isapi/alert</url>"
    "<protocolType>HTTP</protocolType><parameterFormatType>XML</parameterFormatType>"
    "<addressingFormatType>ipaddress</addressingFormatType>"
    "<ipAddress>192.168.1.10</ipAddress><portNo>80</portNo>"
    "<httpAuthenticationMethod>none</httpAuthenticationMethod></HttpHostNotification>"
    "</HttpHostNotificationList>"
)

EMPTY_HOSTS = (
    '<HttpHostNotificationList version="2.0" '
    'xmlns="http://www.hikvision.com/ver20/XMLSchema"></HttpHostNotificationList>'
)


@pytest.fixture
def custom_integrations(enable_custom_integrations):
    """Enable the local integration directory."""
    return enable_custom_integrations


async def _setup(hass, *, base_url: str | None = "http://192.168.1.10:8123", client: FakeClient | None = None):
    """Add the entry and set it up against a fake device."""
    hass.config.external_url = base_url
    hass.config.internal_url = base_url
    entry = MockConfigEntry(
        domain=DOMAIN,
        data=dict(ENTRY_DATA),
        unique_id="DS-7608NXI0120260101",
        title="Test NVR",
    )
    entry.add_to_hass(hass)

    device = client or FakeClient(hass, "http://192.168.1.100", "admin", "secret")
    with patch("custom_components.hikvision_isapi.IsapiClient", lambda *args, **kwargs: device):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry, device


def _host_puts(client: FakeClient) -> list[str]:
    return [document for path, document in client.writes if path == "Event/notification/httpHosts"]


async def test_unload_removes_only_our_alarm_host(hass, custom_integrations):
    entry, client = await _setup(hass)
    assert ALERT_PATH in _host_puts(client)[-1]

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    puts = _host_puts(client)
    assert len(puts) == 2, "setup registers the host, unload removes it"
    assert ALERT_PATH not in puts[-1]
    assert "/old/hook" in puts[-1], "the host the device already had is left alone"


async def test_unload_does_not_write_when_nothing_to_remove(hass, custom_integrations):
    entry, client = await _setup(hass)
    client.documents["Event/notification/httpHosts"] = client.documents["Event/notification/httpHosts"].replace(
        ALERT_PATH, "/someone/else"
    )
    before = len(_host_puts(client))

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    assert len(_host_puts(client)) == before


async def test_unload_survives_an_unreachable_device(hass, custom_integrations):
    entry, client = await _setup(hass)

    async def refuse(path, data):
        raise OSError("device is gone")

    client.put = refuse

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_missing_url_raises_a_repair(hass, custom_integrations):
    entry, _ = await _setup(hass, base_url=None)

    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"no_alert_url_{entry.entry_id}")
    assert issue is not None
    assert issue.severity == ir.IssueSeverity.WARNING
    assert issue.translation_key == "no_alert_url"


async def test_an_entry_on_the_wrong_port_is_rewritten_in_place(hass, custom_integrations):
    client = FakeClient(hass, "http://192.168.1.100", "admin", "secret")
    client.documents["Event/notification/httpHosts"] = STALE_HOSTS
    entry, _ = await _setup(hass, client=client)

    document = _host_puts(client)[-1]
    assert "<portNo>8123</portNo>" in document
    assert "<portNo>80</portNo>" not in document
    assert document.count("<HttpHostNotification>") == 1
    assert "<id>3</id>" in document

    diagnostics = await hass.config_entries.async_get_entry(entry.entry_id).runtime_data.hub.async_load_alert_host()
    assert diagnostics is True


async def test_an_address_without_a_scheme_keeps_its_port(hass, custom_integrations):
    hass.config.external_url = None
    hass.config.internal_url = None
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={**ENTRY_DATA, CONF_ALERT_URL: "192.168.1.10:8123"},
        unique_id="DS-7608NXI0120260101",
        title="Test NVR",
    )
    entry.add_to_hass(hass)

    client = FakeClient(hass, "http://192.168.1.100", "admin", "secret")
    with patch("custom_components.hikvision_isapi.IsapiClient", lambda *args, **kwargs: client):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    document = _host_puts(client)[-1]
    assert "<ipAddress>192.168.1.10</ipAddress>" in document
    assert "<portNo>8123</portNo>" in document


async def test_a_detection_sensor_says_it_does_not_know_without_alerts(hass, custom_integrations):
    await _setup(hass, base_url=None)

    state = hass.states.get("binary_sensor.front_door_motion")
    assert state.state == "unavailable"


async def test_a_detection_sensor_is_available_when_alerts_are_registered(hass, custom_integrations):
    await _setup(hass)

    state = hass.states.get("binary_sensor.front_door_motion")
    assert state.state == "off"


async def test_refused_alarm_host_raises_a_repair(hass, custom_integrations):
    client = FakeClient(hass, "http://192.168.1.100", "admin", "secret")
    client.reject_hosts = True
    client.documents["Event/notification/httpHosts"] = EMPTY_HOSTS
    entry, _ = await _setup(hass, client=client)

    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"alarm_server_refused_{entry.entry_id}")
    assert issue is not None
    assert issue.translation_key == "alarm_server_refused"
    assert issue.translation_placeholders == {"host": "http://192.168.1.100"}


async def test_repair_is_cleared_when_the_device_accepts(hass, custom_integrations):
    client = FakeClient(hass, "http://192.168.1.100", "admin", "secret")
    client.reject_hosts = True
    client.documents["Event/notification/httpHosts"] = EMPTY_HOSTS
    entry, _ = await _setup(hass, client=client)
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"alarm_server_refused_{entry.entry_id}") is not None

    client.reject_hosts = False
    with patch("custom_components.hikvision_isapi.IsapiClient", lambda *args, **kwargs: client):
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()

    assert ir.async_get(hass).async_get_issue(DOMAIN, f"alarm_server_refused_{entry.entry_id}") is None


async def test_unload_clears_its_repairs(hass, custom_integrations):
    entry, _ = await _setup(hass, base_url=None)
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"no_alert_url_{entry.entry_id}") is not None

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    assert ir.async_get(hass).async_get_issue(DOMAIN, f"no_alert_url_{entry.entry_id}") is None


async def test_reconfigure_updates_the_entry(hass, custom_integrations):
    entry, client = await _setup(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "reconfigure", "entry_id": entry.entry_id}
    )
    assert result["type"] == "form"
    assert result["step_id"] == "reconfigure"

    with patch("custom_components.hikvision_isapi.config_flow.IsapiClient", lambda *args, **kwargs: client):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_HOST: "192.168.1.200", CONF_USERNAME: "installer", CONF_PASSWORD: "fresh", CONF_VERIFY_SSL: True},
        )
    await hass.async_block_till_done()

    assert result["type"] == "abort"
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_HOST] == "192.168.1.200"
    assert entry.data[CONF_USERNAME] == "installer"
    assert entry.data[CONF_PASSWORD] == "fresh"


async def test_reconfigure_refuses_a_different_device(hass, custom_integrations):
    entry, client = await _setup(hass)
    client.documents["System/deviceInfo"] = DEVICE_INFO.replace("DS-7608NXI0120260101", "DS-7608NXI0199999999")

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "reconfigure", "entry_id": entry.entry_id}
    )
    with patch("custom_components.hikvision_isapi.config_flow.IsapiClient", lambda *args, **kwargs: client):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_HOST: "192.168.1.200", CONF_USERNAME: "admin", CONF_PASSWORD: "secret", CONF_VERIFY_SSL: True},
        )
    await hass.async_block_till_done()

    assert result["type"] == "abort"
    assert result["reason"] == "unique_id_mismatch"
    assert entry.data[CONF_HOST] == "192.168.1.100"


async def test_device_triggers_are_listed_for_a_camera(hass, custom_integrations):
    await _setup(hass)
    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, "DS-2CD2146G2-ISU20200101")})

    triggers = await async_get_triggers(hass, device.id)
    by_type = {trigger["type"]: trigger for trigger in triggers}

    assert "motion_detected" in by_type
    assert "intrusion_detected" in by_type
    assert by_type["motion_detected"]["entity_id"] == "binary_sensor.front_door_motion"
    assert by_type["motion_detected"]["domain"] == DOMAIN


async def test_event_entity_is_disabled_by_default(hass, custom_integrations):
    await _setup(hass)
    registry = er.async_get(hass)
    entry = registry.async_get("event.front_door_motion_event")

    assert entry is not None
    assert entry.disabled_by == er.RegistryEntryDisabler.INTEGRATION


async def test_event_entity_fires_on_an_alert(hass, custom_integrations, hass_client):
    entry, _ = await _setup(hass)
    registry = er.async_get(hass)
    registry.async_update_entity("event.front_door_motion_event", disabled_by=None)
    await hass.async_block_till_done()

    client_device = entry.runtime_data.hub.client
    with patch("custom_components.hikvision_isapi.IsapiClient", lambda *args, **kwargs: client_device):
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()

    client = await hass_client()
    await client.post(
        "/api/hikvision_isapi/alert",
        data=ALERT_DOCUMENT,
        headers={"Content-Type": "application/xml"},
    )
    await hass.async_block_till_done()

    state = hass.states.get("event.front_door_motion_event")
    assert state is not None
    assert state.attributes["event_type"] == "detected"
    assert state.attributes["device_event"] == "VMD"

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=ALERT_CLEAR_SECONDS + 1))
    await hass.async_block_till_done()
    assert hass.states.get("event.front_door_motion_event").attributes["event_type"] == "cleared"


def test_translations_cover_every_generated_name():
    base = pathlib.Path("custom_components/hikvision_isapi")
    strings = json.loads((base / "strings.json").read_text())
    entity = strings["entity"]

    for kind in EVENT_KINDS:
        assert kind.key in entity["binary_sensor"], kind.key
        assert kind.key in entity["switch"], kind.key
        assert kind.key in entity["event"], kind.key

    for index in (2, 3, 4):
        assert f"stream_{index}" in entity["camera"]
    for index in (1, 2, 3, 4):
        assert f"codec_{index}" in entity["sensor"]
    for key in ("alarm_protocol", "alarm_address", "alarm_port", "alarm_path"):
        assert key in entity["sensor"]
    assert entity["switch"]["holiday_mode"]["name"]
    assert entity["button"]["reboot"]["name"]
    for direction in ("up", "down", "left", "right", "zoom_in", "zoom_out", "stop"):
        assert direction in entity["button"]

    for kind in EVENT_KINDS:
        if kind.family == FAMILY_IO:
            assert f"{kind.key}_detected" not in strings["device_automation"]["trigger_type"]
            continue
        assert f"{kind.key}_detected" in strings["device_automation"]["trigger_type"]


def test_greek_translation_matches_the_english_structure():
    base = pathlib.Path("custom_components/hikvision_isapi")
    english = json.loads((base / "translations" / "en.json").read_text())
    greek = json.loads((base / "translations" / "el.json").read_text())

    def shape(node):
        if isinstance(node, dict):
            return {key: shape(value) for key, value in node.items()}
        return None

    assert shape(english) == shape(greek)
    assert greek["config"]["step"]["user"]["title"] != english["config"]["step"]["user"]["title"]
    assert greek["entity"]["binary_sensor"]["motion"]["name"] == "Κίνηση{suffix}"


async def test_a_local_name_is_not_written_to_the_device(hass, custom_integrations):
    """homeassistant.local is a name most Hikvision devices cannot resolve."""
    entry, client = await _setup(hass, base_url="http://homeassistant.local:8123")

    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"unusable_alert_url_{entry.entry_id}")
    assert issue is not None
    assert issue.translation_placeholders == {"url": "http://homeassistant.local:8123/api/hikvision_isapi/alert"}
    assert _host_puts(client) == [], "nothing is written to the device"


async def test_a_slot_held_by_another_tool_raises_a_repair(hass, custom_integrations):
    """The user is asked before an entry that may still work is replaced."""
    client = FakeClient(hass, "http://192.168.1.100", "admin", "secret")
    client.refuse_extra_hosts = True
    entry, _ = await _setup(hass, client=client)

    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"alert_slot_taken_{entry.entry_id}")
    assert issue is not None
    assert issue.translation_placeholders == {
        "host": "http://192.168.1.100",
        "address": "192.168.1.2",
        "path": "/old/hook",
    }
    assert issue.data == {"entry_id": entry.entry_id}
    assert "/old/hook" in client.documents["Event/notification/httpHosts"], "the other entry is left alone"


async def test_the_repair_button_takes_the_slot(hass, custom_integrations):
    """The button on the repair does what it says, and only when pressed."""
    from homeassistant.components.repairs import ConfirmRepairFlow
    from homeassistant.data_entry_flow import FlowResultType

    from custom_components.hikvision_isapi.repairs import async_create_fix_flow

    client = FakeClient(hass, "http://192.168.1.100", "admin", "secret")
    client.refuse_extra_hosts = True
    entry, _ = await _setup(hass, client=client)
    issue_id = f"alert_slot_taken_{entry.entry_id}"

    assert isinstance(await async_create_fix_flow(hass, f"other_{entry.entry_id}", {}), ConfirmRepairFlow)

    flow = await async_create_fix_flow(hass, issue_id, {"entry_id": entry.entry_id})
    flow.hass = hass
    flow.handler = DOMAIN
    flow.issue_id = issue_id
    flow.flow_id = "slot"
    flow.context = {"source": "repair", "issue_id": issue_id}

    result = await flow.async_step_init()
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"
    assert "confirm" in result["data_schema"].schema
    assert "/old/hook" in client.documents["Event/notification/httpHosts"]

    result = await flow.async_step_init(user_input={"confirm": False})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "slot_taken_not_confirmed"}
    assert "/old/hook" in client.documents["Event/notification/httpHosts"]

    writes_before = len(client.writes)
    result = await flow.async_step_init(user_input={"confirm": True})
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert "/old/hook" not in client.documents["Event/notification/httpHosts"]
    assert ALERT_PATH in client.documents["Event/notification/httpHosts"]
    assert len(client.writes) == writes_before + 1


async def test_a_local_name_the_user_typed_is_used(hass, custom_integrations):
    """Someone who typed the address has said it resolves on their network."""
    hass.config.external_url = "http://192.168.1.10:8123"
    hass.config.internal_url = "http://192.168.1.10:8123"
    entry = MockConfigEntry(
        domain=DOMAIN,
        data=dict(ENTRY_DATA),
        options={CONF_ALERT_URL: "http://homeassistant.local:8123"},
        unique_id="DS-7608NXI0120260101",
        title="Test NVR",
    )
    entry.add_to_hass(hass)
    client = FakeClient(hass, "http://192.168.1.100", "admin", "secret")

    with patch("custom_components.hikvision_isapi.IsapiClient", lambda *args, **kwargs: client):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert ir.async_get(hass).async_get_issue(DOMAIN, f"unusable_alert_url_{entry.entry_id}") is None
    assert "<hostName>homeassistant.local</hostName>" in client.documents["Event/notification/httpHosts"]
