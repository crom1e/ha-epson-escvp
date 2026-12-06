"""Switch platform."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN, PWR_COOLDOWN, PWR_ON, PWR_WARMUP
from .coordinator import EpsonConfigEntry, EpsonCoordinator
from .entity import EpsonEntity

# translation_key -> (query key, ON value, OFF value)
VALUE_SWITCHES: dict[str, tuple[str, str, str]] = {
    "av_mute": ("MUTE", "ON", "OFF"),
    "freeze": ("FREEZE", "ON", "OFF"),
    "four_k_enhancement": ("4KENHANCE", "01", "00"),
}


async def async_setup_entry(
    hass: HomeAssistant, entry: EpsonConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coord = entry.runtime_data
    entities: list[SwitchEntity] = [PowerSwitch(coord)]
    entities += [ValueSwitch(coord, key, *spec) for key, spec in VALUE_SWITCHES.items() if spec[0] in coord.supported]
    async_add_entities(entities)


class PowerSwitch(EpsonEntity, SwitchEntity):
    """Main power switch."""

    _attr_name = None
    _requires_on = False

    def __init__(self, coordinator: EpsonCoordinator) -> None:
        super().__init__(coordinator, "power")
        self._attr_translation_key = None

    @property
    def is_on(self) -> bool | None:
        if not self.coordinator.data or self.coordinator.data.power is None:
            return None
        return self.coordinator.data.power in (PWR_ON, PWR_WARMUP)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_power(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        if self.coordinator.data and self.coordinator.data.power == PWR_COOLDOWN:
            return
        await self.coordinator.async_power(False)


class ValueSwitch(EpsonEntity, SwitchEntity):
    """Switch backed by a discovered ON/OFF command."""

    def __init__(self, coordinator: EpsonCoordinator, key: str, cmd: str, on: str, off: str) -> None:
        super().__init__(coordinator, key)
        self._cmd, self._on, self._off = cmd, on, off

    @property
    def is_on(self) -> bool | None:
        val = self.coordinator.value(self._cmd)
        if val is None:
            return None
        return val.upper() in (self._on, "ON", "01")

    async def _set(self, value: str) -> None:
        if not await self.coordinator.async_set(f"{self._cmd} {value}"):
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="command_rejected")
        await self.coordinator.async_request_refresh()

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set(self._on)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set(self._off)
