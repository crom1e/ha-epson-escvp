"""Number platform (picture settings, disabled by default)."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .coordinator import EpsonConfigEntry, EpsonCoordinator
from .entity import EpsonEntity

NUMBERS: dict[str, str] = {
    "brightness": "BRIGHT",
    "contrast": "CONTRAST",
    "sharpness": "SHARP",
    "color_saturation": "DENSITY",
    "tint": "TINT",
    "color_temperature": "CTEMP",
}


async def async_setup_entry(
    hass: HomeAssistant, entry: EpsonConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coord = entry.runtime_data
    async_add_entities(EpsonNumber(coord, key, cmd) for key, cmd in NUMBERS.items() if cmd in coord.supported)


class EpsonNumber(EpsonEntity, NumberEntity):
    """0-255 wire-scale setting."""

    _attr_entity_registry_enabled_default = False
    _attr_native_min_value = 0
    _attr_native_max_value = 255
    _attr_native_step = 1
    _attr_mode = NumberMode.BOX

    def __init__(self, coordinator: EpsonCoordinator, key: str, cmd: str) -> None:
        super().__init__(coordinator, key)
        self._cmd = cmd

    @property
    def native_value(self) -> float | None:
        try:
            val = self.coordinator.value(self._cmd)
            return None if val is None else float(int(val))
        except ValueError:
            return None

    async def async_set_native_value(self, value: float) -> None:
        if not await self.coordinator.async_set(f"{self._cmd} {int(value)}"):
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="command_rejected")
        await self.coordinator.async_request_refresh()
