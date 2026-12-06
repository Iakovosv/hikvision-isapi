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

# A required field, not an empty form: the frontend submits a repair form that has nothing
# to fill in without showing it, and the description is the whole point of asking.
CONFIRM_SCHEMA = vol.Schema({vol.Required("confirm", default=False): bool})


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
            if not user_input.get("confirm"):
                return self.async_show_form(
                    step_id="init",
                    data_schema=CONFIRM_SCHEMA,
                    errors={"base": "slot_taken_not_confirmed"},
                )
            try:
                taken = await runtime.hub.async_take_over_alert_host(callback)
            except IsapiError:
                taken = False
            if not taken:
                return self.async_show_form(
                    step_id="init",
                    data_schema=CONFIRM_SCHEMA,
                    errors={"base": "slot_taken_failed"},
                )
            # The hub already holds the new state; reloading would unload the entry, drop the
            # entry just written and write it again.
            runtime.coordinator.async_update_listeners()
            return self.async_create_entry(data={})

        issue = ir.async_get(self.hass).async_get_issue(DOMAIN, self.issue_id)
        return self.async_show_form(
            step_id="init",
            data_schema=CONFIRM_SCHEMA,
            description_placeholders=dict(issue.translation_placeholders or {}) if issue else None,
        )
