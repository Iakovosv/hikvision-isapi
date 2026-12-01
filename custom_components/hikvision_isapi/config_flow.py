"""Config and options flow for the Hikvision ISAPI integration."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME, CONF_VERIFY_SSL
from homeassistant.core import callback

from .api import IsapiAuthError, IsapiClient, IsapiError
from .const import CONF_ALARM_SERVER, CONF_ALERT_URL, CONF_RTSP_PORT, DEFAULT_RTSP_PORT, DOMAIN
from .models import Identity
from .xmlutil import dig

DEFAULT_USERNAME = "admin"


def _schema(defaults: dict[str, Any] | None = None) -> vol.Schema:
    defaults = defaults or {}
    return vol.Schema(
        {
            vol.Required(CONF_HOST, default=defaults.get(CONF_HOST, "")): str,
            vol.Required(CONF_USERNAME, default=defaults.get(CONF_USERNAME, DEFAULT_USERNAME)): str,
            vol.Required(CONF_PASSWORD, default=defaults.get(CONF_PASSWORD, "")): str,
            vol.Optional(CONF_VERIFY_SSL, default=defaults.get(CONF_VERIFY_SSL, True)): bool,
            vol.Optional(CONF_RTSP_PORT, default=defaults.get(CONF_RTSP_PORT, DEFAULT_RTSP_PORT)): int,
            vol.Optional(CONF_ALARM_SERVER, default=defaults.get(CONF_ALARM_SERVER, True)): bool,
            vol.Optional(CONF_ALERT_URL, default=defaults.get(CONF_ALERT_URL, "")): str,
        }
    )


class IsapiConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the setup of a device."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the connection details."""
        errors: dict[str, str] = {}

        if user_input is not None:
            try:
                identity = await self._async_probe(user_input)
            except IsapiAuthError:
                errors["base"] = "invalid_auth"
            except IsapiError:
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001 - surfaced to the user as "unknown"
                errors["base"] = "unknown"
            else:
                await self.async_set_unique_id(identity.serial)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=identity.name, data=user_input)

        return self.async_show_form(step_id="user", data_schema=_schema(user_input), errors=errors)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Change the address or the account of an existing entry."""
        entry: ConfigEntry | None = self.hass.config_entries.async_get_entry(self.context["entry_id"])
        if entry is None:
            return self.async_abort(reason="entry_not_found")

        errors: dict[str, str] = {}
        if user_input is not None:
            data = {**entry.data, **user_input}
            try:
                identity = await self._async_probe(data)
            except IsapiAuthError:
                errors["base"] = "invalid_auth"
            except IsapiError:
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001 - surfaced to the user as "unknown"
                errors["base"] = "unknown"
            else:
                await self.async_set_unique_id(identity.serial)
                self._abort_if_unique_id_mismatch()
                self.hass.config_entries.async_update_entry(entry, title=identity.name, data=data)
                return self.async_abort(reason="reconfigure_successful")

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_HOST, default=entry.data[CONF_HOST]): str,
                    vol.Required(CONF_USERNAME, default=entry.data[CONF_USERNAME]): str,
                    vol.Required(CONF_PASSWORD): str,
                    vol.Optional(CONF_VERIFY_SSL, default=entry.data.get(CONF_VERIFY_SSL, True)): bool,
                }
            ),
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> ConfigFlowResult:
        """Start the reauthentication flow."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for a working password."""
        entry: ConfigEntry | None = self.hass.config_entries.async_get_entry(self.context["entry_id"])
        if entry is None:
            return self.async_abort(reason="reauth_failed")

        errors: dict[str, str] = {}
        if user_input is not None:
            data = {**entry.data, CONF_PASSWORD: user_input[CONF_PASSWORD]}
            try:
                await self._async_probe(data)
            except IsapiAuthError:
                errors["base"] = "invalid_auth"
            except IsapiError:
                errors["base"] = "cannot_connect"
            else:
                self.hass.config_entries.async_update_entry(entry, data=data)
                return self.async_abort(reason="reauth_successful")

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): str}),
            description_placeholders={"host": entry.data[CONF_HOST]},
            errors=errors,
        )

    async def _async_probe(self, data: dict[str, Any]) -> Identity:
        """Check that the details work and read the device identity."""
        client = IsapiClient(
            self.hass,
            data[CONF_HOST],
            data[CONF_USERNAME],
            data[CONF_PASSWORD],
            verify_ssl=data.get(CONF_VERIFY_SSL, True),
        )
        try:
            info = dig(await client.probe(), "DeviceInfo", {})
            if not isinstance(info, dict) or not dig(info, "serialNumber"):
                raise IsapiError("Device did not report a serial number")
            return Identity(
                serial=str(dig(info, "serialNumber")),
                name=str(dig(info, "deviceName") or "Hikvision"),
                model=str(dig(info, "model", "")),
                firmware=str(dig(info, "firmwareVersion", "")),
                mac=str(dig(info, "macAddress", "")).upper(),
                device_type=str(dig(info, "deviceType", "")),
                is_recorder=False,
            )
        finally:
            await client.close()

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return HikvisionOptionsFlow()


class HikvisionOptionsFlow(OptionsFlow):
    """Change the connection options without re-adding the device."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show the options."""
        entry = self.config_entry
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_RTSP_PORT,
                        default=entry.options.get(CONF_RTSP_PORT, entry.data.get(CONF_RTSP_PORT, DEFAULT_RTSP_PORT)),
                    ): int,
                    vol.Optional(
                        CONF_ALARM_SERVER,
                        default=entry.options.get(CONF_ALARM_SERVER, entry.data.get(CONF_ALARM_SERVER, True)),
                    ): bool,
                    vol.Optional(
                        CONF_ALERT_URL,
                        default=entry.options.get(CONF_ALERT_URL, entry.data.get(CONF_ALERT_URL, "")),
                    ): str,
                }
            ),
        )
