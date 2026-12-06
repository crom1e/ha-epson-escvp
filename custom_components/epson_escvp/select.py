"""Select platform."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import (
    ASPECT_VALUES,
    CMODE_VALUES,
    DOMAIN,
    DYNRANGE_VALUES,
    FI_VALUES,
    GAMMA_VALUES,
    IMGPRESET_VALUES,
    IRIS_VALUES,
    LUMINANCE_VALUES,
    OVSCAN_VALUES,
)
from .coordinator import EpsonConfigEntry, EpsonCoordinator
from .entity import EpsonEntity

# translation_key -> (command, value table, discovered-only?)
TABLE_SELECTS: dict[str, tuple[str, dict[str, str], bool]] = {
    "aspect": ("ASPECT", ASPECT_VALUES, False),
    "color_mode": ("CMODE", CMODE_VALUES, False),
    "gamma": ("GAMMA", GAMMA_VALUES, True),
    "frame_interpolation": ("FI", FI_VALUES, True),
    "image_preset": ("IMGPRESET", IMGPRESET_VALUES, True),
    "dynamic_range": ("DYNRANGE", DYNRANGE_VALUES, True),
    "overscan": ("OVSCAN", OVSCAN_VALUES, True),
    "light_output": ("LUMINANCE", LUMINANCE_VALUES, True),
    "auto_iris": ("IRIS", IRIS_VALUES, True),
}


async def async_setup_entry(
    hass: HomeAssistant, entry: EpsonConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coord = entry.runtime_data
    entities: list[SelectEntity] = [LensMemorySelect(coord), SourceSelect(coord)]
    for key, (cmd, table, discovered_only) in TABLE_SELECTS.items():
        if not discovered_only or cmd in coord.supported:
            entities.append(TableSelect(coord, key, cmd, table))
    async_add_entities(entities)


class LensMemorySelect(EpsonEntity, SelectEntity):
    """Recall a lens memory by alias."""

    def __init__(self, coordinator: EpsonCoordinator) -> None:
        super().__init__(coordinator, "lens_memory")

    @property
    def options(self) -> list[str]:
        return list(self.coordinator.aliases.values())

    @property
    def current_option(self) -> str | None:
        slot = self.coordinator.data.active_slot if self.coordinator.data else None
        return self.coordinator.aliases.get(slot) if slot else None

    @property
    def extra_state_attributes(self) -> dict:
        c = self.coordinator
        data = c.data
        return {
            "slot": data.active_slot if data else None,
            "moving": c.moving,
            "learned_positions": {c.aliases[s]: pos for s, pos in c.learned.items() if s in c.aliases},
        }

    async def async_select_option(self, option: str) -> None:
        slot = self.coordinator.slot_for_alias(option)
        if slot is None:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="unknown_alias")
        await self.coordinator.async_recall(slot)


class SourceSelect(EpsonEntity, SelectEntity):
    """Input source."""

    def __init__(self, coordinator: EpsonCoordinator) -> None:
        super().__init__(coordinator, "source")

    @property
    def options(self) -> list[str]:
        return list((self.coordinator.data.sources if self.coordinator.data else {}).values())

    @property
    def current_option(self) -> str | None:
        code = self.coordinator.value("SOURCE")
        if code is None:
            return None
        return self.coordinator.data.sources.get(code, f"Code {code}")

    async def async_select_option(self, option: str) -> None:
        for code, name in self.coordinator.data.sources.items():
            if name == option:
                if not await self.coordinator.async_set(f"SOURCE {code}"):
                    raise HomeAssistantError(translation_domain=DOMAIN, translation_key="command_rejected")
                await self.coordinator.async_request_refresh()
                return
        raise HomeAssistantError(translation_domain=DOMAIN, translation_key="command_rejected")


class TableSelect(EpsonEntity, SelectEntity):
    """Select driven by a code->name table."""

    def __init__(self, coordinator: EpsonCoordinator, key: str, cmd: str, table: dict[str, str]) -> None:
        super().__init__(coordinator, key)
        self._cmd = cmd
        self._table = table

    @property
    def options(self) -> list[str]:
        opts = list(self._table.values())
        cur = self.current_option
        if cur and cur not in opts:
            opts.append(cur)
        return opts

    @property
    def current_option(self) -> str | None:
        code = self.coordinator.value(self._cmd)
        if code is None:
            return None
        return self._table.get(code, f"Code {code}")

    async def async_select_option(self, option: str) -> None:
        code = next((c for c, n in self._table.items() if n == option), None)
        if code is None and option.startswith("Code "):
            code = option[5:]
        if code is None or not await self.coordinator.async_set(f"{self._cmd} {code}"):
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="command_rejected")
        await self.coordinator.async_request_refresh()
