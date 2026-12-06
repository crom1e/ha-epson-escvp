"""Remote platform."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from homeassistant.components.remote import RemoteEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN, PWR_ON, REMOTE_KEYS
from .coordinator import EpsonConfigEntry, EpsonCoordinator
from .entity import EpsonEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: EpsonConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([EpsonRemote(entry.runtime_data)])


class EpsonRemote(EpsonEntity, RemoteEntity):
    """Remote key emulation."""

    _requires_on = False

    def __init__(self, coordinator: EpsonCoordinator) -> None:
        super().__init__(coordinator, "remote")

    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.data) and self.coordinator.data.power == PWR_ON

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_power(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_power(False)

    async def async_send_command(self, command: Iterable[str], **kwargs: Any) -> None:
        for cmd in command:
            code = REMOTE_KEYS.get(cmd.lower(), cmd)
            if not await self.coordinator.async_set(f"KEY {code}"):
                raise HomeAssistantError(translation_domain=DOMAIN, translation_key="command_rejected")
