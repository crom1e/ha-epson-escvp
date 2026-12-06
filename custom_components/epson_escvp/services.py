"""Integration services."""

from __future__ import annotations

import voluptuous as vol
from homeassistant.const import ATTR_DEVICE_ID
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.service import async_register_admin_service

from .const import DOMAIN, SLOT_COUNT
from .coordinator import EpsonCoordinator

_TARGET = {vol.Required(ATTR_DEVICE_ID): vol.All(cv.ensure_list, [cv.string])}

RECALL_SCHEMA = vol.Schema(
    {
        **_TARGET,
        vol.Exclusive("slot", "which"): vol.All(int, vol.Range(min=1, max=SLOT_COUNT)),
        vol.Exclusive("alias", "which"): cv.string,
    }
)
SAVE_SCHEMA = vol.Schema(
    {**_TARGET, vol.Required("slot"): vol.All(int, vol.Range(min=1, max=SLOT_COUNT)), vol.Required("confirm"): bool}
)
LEARN_SCHEMA = vol.Schema(_TARGET)
RAW_SCHEMA = vol.Schema(
    {
        **_TARGET,
        vol.Required("command"): cv.string,
        vol.Optional("timeout", default=10): vol.All(vol.Coerce(float), vol.Range(min=1, max=120)),
    }
)


def _coordinators(hass: HomeAssistant, call: ServiceCall) -> list[EpsonCoordinator]:
    registry = dr.async_get(hass)
    out: list[EpsonCoordinator] = []
    for dev_id in call.data[ATTR_DEVICE_ID]:
        device = registry.async_get(dev_id)
        entry = None
        if device:
            for entry_id in device.config_entries:
                e = hass.config_entries.async_get_entry(entry_id)
                if e and e.domain == DOMAIN and getattr(e, "runtime_data", None):
                    entry = e
        if entry is None:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="device_not_found")
        out.append(entry.runtime_data)
    return out


def async_setup_services(hass: HomeAssistant) -> None:
    async def recall(call: ServiceCall) -> None:
        for coord in _coordinators(hass, call):
            if "alias" in call.data:
                slot = coord.slot_for_alias(call.data["alias"])
                if slot is None:
                    raise ServiceValidationError(translation_domain=DOMAIN, translation_key="unknown_alias")
            elif "slot" in call.data:
                slot = call.data["slot"]
            else:
                raise ServiceValidationError(translation_domain=DOMAIN, translation_key="slot_or_alias")
            await coord.async_recall(slot)

    async def save(call: ServiceCall) -> None:
        if not call.data["confirm"]:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="confirm_required")
        for coord in _coordinators(hass, call):
            await coord.async_save_slot(call.data["slot"])

    async def learn(call: ServiceCall) -> None:
        for coord in _coordinators(hass, call):
            await coord.async_learn_all()

    async def raw(call: ServiceCall) -> ServiceResponse:
        coord = _coordinators(hass, call)[0]
        return {"reply": await coord.async_raw(call.data["command"], call.data["timeout"])}

    hass.services.async_register(DOMAIN, "recall_lens_memory", recall, schema=RECALL_SCHEMA)
    hass.services.async_register(DOMAIN, "save_lens_memory", save, schema=SAVE_SCHEMA)
    hass.services.async_register(DOMAIN, "learn_lens_positions", learn, schema=LEARN_SCHEMA)
    async_register_admin_service(
        hass, DOMAIN, "send_command", raw, schema=RAW_SCHEMA, supports_response=SupportsResponse.OPTIONAL
    )
