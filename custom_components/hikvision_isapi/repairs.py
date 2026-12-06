"""Fix flows for the repairs this integration raises."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components.repairs import ConfirmRepairFlow, RepairsFlow
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import issue_registry as ir

from .alerts import alert_callback_url
from .api import IsapiError
from .const import DOMAIN
from .issues import ISSUE_ALERT_SLOT_TAKEN
from .runtime import HikvisionRuntime


async def async_create_fix_flow(
    hass: HomeAssistant,
    issue_id: str,
    data: dict[str, str | int | float | None] | None,
) -> RepairsFlow:
    """Return the flow that belongs to an issue."""
    if issue_id.startswith(ISSUE_ALERT_SLOT_TAKEN):
        flow = AlertSlotFlow()
        flow.data = data
        return flow
    return ConfirmRepairFlow()


class AlertSlotFlow(RepairsFlow):
    """Ask before taking the only alert slot away from another tool."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Show what would be replaced, and take it only when told to."""
        entry_id = str((self.data or {}).get("entry_id") or "")
        entry = self.hass.config_entries.async_get_entry(entry_id)
        runtime: HikvisionRuntime | None = getattr(entry, "runtime_data", None) if entry else None
        callback = alert_callback_url(self.hass, entry) if entry else None
        if runtime is None or callback is None:
            return self.async_abort(reason="slot_taken_unavailable")

        if user_input is not None:
            try:
                taken = await runtime.hub.async_take_over_alert_host(callback)
            except IsapiError:
                taken = False
            if not taken:
                return self.async_show_form(
                    step_id="init",
                    data_schema=vol.Schema({}),
                    errors={"base": "slot_taken_failed"},
                )
            await self.hass.config_entries.async_reload(entry.entry_id)
            return self.async_create_entry(data={})

        issue = ir.async_get(self.hass).async_get_issue(DOMAIN, self.issue_id)
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({}),
            description_placeholders=dict(issue.translation_placeholders or {}) if issue else None,
        )
