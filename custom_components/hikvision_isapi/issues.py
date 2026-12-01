"""Repairs raised when the device cannot be wired up to the alert server."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers.issue_registry import IssueSeverity, async_create_issue, async_delete_issue

from .const import DOMAIN

ISSUE_NO_ALERT_URL = "no_alert_url"
ISSUE_ALARM_SERVER_REFUSED = "alarm_server_refused"


def _issue_id(entry_id: str, key: str) -> str:
    return f"{key}_{entry_id}"


def async_raise_no_alert_url(hass: HomeAssistant, entry_id: str) -> None:
    """Tell the user there is no address a device could post alerts to."""
    async_create_issue(
        hass,
        DOMAIN,
        _issue_id(entry_id, ISSUE_NO_ALERT_URL),
        is_fixable=False,
        severity=IssueSeverity.WARNING,
        translation_key=ISSUE_NO_ALERT_URL,
    )


def async_raise_alarm_server_refused(hass: HomeAssistant, entry_id: str, host: str) -> None:
    """Tell the user the device did not accept the alert server settings."""
    async_create_issue(
        hass,
        DOMAIN,
        _issue_id(entry_id, ISSUE_ALARM_SERVER_REFUSED),
        is_fixable=False,
        severity=IssueSeverity.WARNING,
        translation_key=ISSUE_ALARM_SERVER_REFUSED,
        translation_placeholders={"host": host},
    )


def async_clear_alarm_issues(hass: HomeAssistant, entry_id: str) -> None:
    """Remove both issues once the device accepts alerts again."""
    for key in (ISSUE_NO_ALERT_URL, ISSUE_ALARM_SERVER_REFUSED):
        async_delete_issue(hass, DOMAIN, _issue_id(entry_id, key))
