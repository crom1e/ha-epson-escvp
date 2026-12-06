"""Button platform."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .coordinator import EpsonConfigEntry, EpsonCoordinator
from .entity import EpsonEntity

LENS_BUTTONS: dict[str, str] = {
    f"{axis}_{direction}": f"{cmd} {'INC' if direction == 'plus' else 'DEC'}"
    for axis, cmd in (("zoom", "ZOOM"), ("focus", "FOCUS"), ("shift_v", "LENS"), ("shift_h", "HLENS"))
    for direction in ("plus", "minus")
}


async def async_setup_entry(
    hass: HomeAssistant, entry: EpsonConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coord = entry.runtime_data
    entities: list[ButtonEntity] = [RediscoverButton(coord)]
    entities += [LensMemoryButton(coord, slot, alias) for slot, alias in coord.aliases.items()]
    entities += [LensMoveButton(coord, key, cmd) for key, cmd in LENS_BUTTONS.items()]
    async_add_entities(entities)


class LensMemoryButton(EpsonEntity, ButtonEntity):
    """Recall one named lens slot (disabled by default; the lens memory select covers it)."""

    _attr_entity_registry_enabled_default = False

    def __init__(self, coordinator: EpsonCoordinator, slot: int, alias: str) -> None:
        super().__init__(coordinator, "lens_memory_slot", f"lens_memory_{slot}")
        self._slot = slot
        self._attr_translation_placeholders = {"alias": alias}

    async def async_press(self) -> None:
        await self.coordinator.async_recall(self._slot)


class LensMoveButton(EpsonEntity, ButtonEntity):
    """Lens nudge (INC/DEC)."""

    _attr_entity_registry_enabled_default = False

    def __init__(self, coordinator: EpsonCoordinator, key: str, cmd: str) -> None:
        super().__init__(coordinator, f"lens_{key}")
        self._cmd = cmd

    async def async_press(self) -> None:
        if not await self.coordinator.async_set(self._cmd):
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="command_rejected")
        await self.coordinator.async_request_refresh()


class RediscoverButton(EpsonEntity, ButtonEntity):
    """Re-run capability discovery."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: EpsonCoordinator) -> None:
        super().__init__(coordinator, "rediscover")

    async def async_press(self) -> None:
        await self.coordinator.async_discover()
