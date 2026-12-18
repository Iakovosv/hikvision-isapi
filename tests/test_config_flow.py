"""Config flow tests."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo

from custom_components.hikvision_isapi.api import IsapiAuthError
from custom_components.hikvision_isapi.const import DOMAIN

from .conftest import FakeClient

USER_INPUT = {
    CONF_HOST: "192.168.1.100",
    CONF_USERNAME: "admin",
    CONF_PASSWORD: "secret",
    "verify_ssl": True,
    "rtsp_port": 554,
    "alarm_server": True,
}


class RejectingClient(FakeClient):
    """A device that refuses the password."""

    async def probe(self) -> dict:
        raise IsapiAuthError("bad password")


@pytest.fixture
def custom_integrations(enable_custom_integrations):
    """Enable the local integration directory."""
    return enable_custom_integrations


async def test_user_flow_creates_entry(hass, custom_integrations):
    with patch("custom_components.hikvision_isapi.config_flow.IsapiClient", FakeClient):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "user"

        result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Test NVR"
    assert result["result"].unique_id == "DS-7608NXI0120260101"
    assert result["data"][CONF_HOST] == "192.168.1.100"


async def test_user_flow_reports_invalid_auth(hass, custom_integrations):
    with patch("custom_components.hikvision_isapi.config_flow.IsapiClient", RejectingClient):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
        result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_second_entry_is_rejected(hass, custom_integrations):
    with patch("custom_components.hikvision_isapi.config_flow.IsapiClient", FakeClient):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
        await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
        await hass.async_block_till_done()

        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
        result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_dhcp_discovery_offers_the_found_address(hass, custom_integrations):
    with patch("custom_components.hikvision_isapi.config_flow.IsapiClient", FakeClient):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": config_entries.SOURCE_DHCP},
            data=DhcpServiceInfo(ip="192.168.1.64", hostname="hikvision", macaddress="4419b6aabbcc"),
        )
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "discovered"
        assert result["description_placeholders"] == {"host": "192.168.1.64"}

        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {**USER_INPUT, CONF_HOST: "192.168.1.64"}
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_HOST] == "192.168.1.64"


async def test_dhcp_discovery_can_be_ignored(hass, custom_integrations):
    """A discovery carries a unique id, so a camera the user does not want can be ignored."""
    with patch("custom_components.hikvision_isapi.config_flow.IsapiClient", FakeClient):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": config_entries.SOURCE_DHCP},
            data=DhcpServiceInfo(ip="192.168.1.64", hostname="hikvision", macaddress="4419b6aabbcc"),
        )
        assert result["type"] is FlowResultType.FORM

        flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
        # Without a unique id Home Assistant offers no way to ignore a discovery.
        assert flows[0]["context"]["unique_id"] == "44:19:b6:aa:bb:cc"


async def test_dhcp_discovery_ignores_an_address_stored_with_a_scheme(hass, custom_integrations):
    """An entry saved as http://192.168.1.100 is the camera the lease for 192.168.1.100 names."""
    with patch("custom_components.hikvision_isapi.config_flow.IsapiClient", FakeClient):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {**USER_INPUT, CONF_HOST: "http://192.168.1.100"}
        )
        await hass.async_block_till_done()

        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert result["data"][CONF_HOST] == "http://192.168.1.100"

        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": config_entries.SOURCE_DHCP},
            data=DhcpServiceInfo(ip="192.168.1.100", hostname="hikvision", macaddress="4419b6aabbcc"),
        )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_dhcp_discovery_ignores_a_known_address(hass, custom_integrations):
    with patch("custom_components.hikvision_isapi.config_flow.IsapiClient", FakeClient):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
        await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
        await hass.async_block_till_done()

        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": config_entries.SOURCE_DHCP},
            data=DhcpServiceInfo(ip=USER_INPUT[CONF_HOST], hostname="hikvision", macaddress="4419b6aabbcc"),
        )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
