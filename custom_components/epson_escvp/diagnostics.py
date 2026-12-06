"""Diagnostics."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .const import CONF_PASSWORD
from .coordinator import EpsonConfigEntry

REDACT = {CONF_PASSWORD, "host", "unique_id"}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: EpsonConfigEntry) -> dict[str, Any]:
    coord = entry.runtime_data
    return {
        "entry": async_redact_data(dict(entry.data), REDACT),
        "options": dict(entry.options),
        "supported_commands": sorted(coord.supported),
        "last_poll": asdict(coord.data) if coord.data else None,
        "learned_positions": {str(k): v for k, v in coord.learned.items()},
    }
