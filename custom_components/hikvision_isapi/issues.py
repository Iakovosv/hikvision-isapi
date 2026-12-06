"""Repairs raised when the device cannot be wired up to the alert server."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers.issue_registry import IssueSeverity, async_create_issue, async_delete_issue

from .const import DOMAIN

ISSUE_NO_ALERT_URL = "no_alert_url"
ISSUE_ALARM_SERVER_REFUSED = "alarm_server_refused"
ISSUE_UNUSABLE_ALERT_URL = "unusable_alert_url"
ISSUE_ALERT_SLOT_TAKEN = "alert_slot_taken"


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


def async_raise_unusable_alert_url(hass: HomeAssistant, entry_id: str, url: str) -> None:
    """Tell the user the address Home Assistant announces cannot be reached."""
    async_create_issue(
        hass,
        DOMAIN,
        _issue_id(entry_id, ISSUE_UNUSABLE_ALERT_URL),
        is_fixable=False,
        severity=IssueSeverity.WARNING,
        translation_key=ISSUE_UNUSABLE_ALERT_URL,
        translation_placeholders={"url": url},
    )


def async_raise_alert_slot_taken(
    hass: HomeAssistant,
    entry_id: str,
    host: str,
    taken_by: dict[str, str],
) -> None:
    """Ask whether the only alert slot may be taken from another tool."""
    async_create_issue(
        hass,
        DOMAIN,
        _issue_id(entry_id, ISSUE_ALERT_SLOT_TAKEN),
        is_fixable=True,
        severity=IssueSeverity.WARNING,
        translation_key=ISSUE_ALERT_SLOT_TAKEN,
        translation_placeholders={
            "host": host,
            "address": taken_by.get("address", ""),
            "path": taken_by.get("path", "/"),
        },
        data={"entry_id": entry_id},
    )


def async_clear_alarm_issues(hass: HomeAssistant, entry_id: str) -> None:
    """Remove the alert issues once the device accepts alerts again."""
    for key in (
        ISSUE_NO_ALERT_URL,
        ISSUE_ALARM_SERVER_REFUSED,
        ISSUE_UNUSABLE_ALERT_URL,
        ISSUE_ALERT_SLOT_TAKEN,
    ):
        async_delete_issue(hass, DOMAIN, _issue_id(entry_id, key))
