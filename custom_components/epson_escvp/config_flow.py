"""Config, reconfigure and options flow."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.selector import NumberSelector, NumberSelectorConfig
from homeassistant.util import slugify

from .client import EpsonAuthError, EpsonClient, EpsonError, parse_value
from .const import (
    CONF_PASSWORD,
    CONF_PROBE,
    CONF_SCAN_INTERVAL,
    CONF_SLOT_PREFIX,
    CONF_TOLERANCE,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_TOLERANCE,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
    SLOT_COUNT,
)
from .coordinator import EpsonConfigEntry


async def _validate(data: dict[str, Any]) -> str:
    """Handshake + PWR?; return serial (or host fallback). Raises EpsonError."""
    client = EpsonClient(data[CONF_HOST], data[CONF_PORT], data.get(CONF_PASSWORD))
    replies = await client.batch([("PWR?", 10), ("SNO?", 10)])
    if parse_value("PWR", replies[0]) is None:
        raise EpsonError("no PWR reply")
    return parse_value("SNO", replies[1]) or data[CONF_HOST]


def _schema(defaults: dict[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_HOST, default=defaults.get(CONF_HOST, vol.UNDEFINED)): str,
            vol.Required(CONF_PORT, default=defaults.get(CONF_PORT, DEFAULT_PORT)): cv.port,
            vol.Optional(CONF_PASSWORD, default=defaults.get(CONF_PASSWORD, "")): str,
        }
    )


class EpsonConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the config flow."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: EpsonConfigEntry) -> OptionsFlow:
        return EpsonOptionsFlow()

    async def _try(self, user_input: dict[str, Any]) -> tuple[str | None, str | None]:
        try:
            return await _validate(user_input), None
        except EpsonAuthError:
            return None, "invalid_auth"
        except EpsonError:
            return None, "cannot_connect"

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            serial, err = await self._try(user_input)
            if serial:
                await self.async_set_unique_id(serial)
                self._abort_if_unique_id_configured(updates=user_input)
                return self.async_create_entry(title=f"Epson {serial}", data=user_input)
            errors["base"] = err or "cannot_connect"
        return self.async_show_form(step_id="user", data_schema=_schema(user_input or {}), errors=errors)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            serial, err = await self._try(user_input)
            if serial:
                await self.async_set_unique_id(serial)
                self._abort_if_unique_id_mismatch()
                return self.async_update_reload_and_abort(entry, data_updates=user_input)
            errors["base"] = err or "cannot_connect"
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_schema(user_input or dict(entry.data)),
            errors=errors,
        )


class EpsonOptionsFlow(OptionsFlow):
    """Options: alias per lens slot, tolerance, scan interval."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        opts = self.config_entry.options
        if user_input is not None:
            names = [user_input.get(f"{CONF_SLOT_PREFIX}{i}", "").strip() for i in range(1, SLOT_COUNT + 1)]
            names = [slugify(n) or n.casefold() for n in names if n]
            if len(names) != len(set(names)):
                errors["base"] = "duplicate_alias"
            else:
                probe = user_input.pop(CONF_PROBE, False)
                clean = {k: (v.strip() if isinstance(v, str) else v) for k, v in user_input.items()}
                if probe:
                    coord = getattr(self.config_entry, "runtime_data", None)
                    if coord is not None:
                        try:
                            probed = await coord.async_probe_slots()
                        except HomeAssistantError:
                            errors["base"] = "probe_failed"
                            probed = []
                        for slot in probed:
                            clean.setdefault(f"{CONF_SLOT_PREFIX}{slot}", "")
                            if not clean[f"{CONF_SLOT_PREFIX}{slot}"]:
                                clean[f"{CONF_SLOT_PREFIX}{slot}"] = f"Memory {slot}"
                if not errors:
                    return self.async_create_entry(data=clean)

        current = user_input or opts
        schema: dict[Any, Any] = {}
        for i in range(1, SLOT_COUNT + 1):
            key = f"{CONF_SLOT_PREFIX}{i}"
            schema[vol.Optional(key, default=current.get(key, ""))] = str
        schema[vol.Required(CONF_TOLERANCE, default=current.get(CONF_TOLERANCE, DEFAULT_TOLERANCE))] = NumberSelector(
            NumberSelectorConfig(min=0, max=100, step=1)
        )
        schema[vol.Required(CONF_SCAN_INTERVAL, default=current.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))] = (
            NumberSelector(NumberSelectorConfig(min=MIN_SCAN_INTERVAL, max=MAX_SCAN_INTERVAL, step=1))
        )
        schema[vol.Optional(CONF_PROBE, default=False)] = bool
        return self.async_show_form(step_id="init", data_schema=vol.Schema(schema), errors=errors)
