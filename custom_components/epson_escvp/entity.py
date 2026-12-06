"""Base entity."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER, PWR_ON
from .coordinator import EpsonCoordinator


class EpsonEntity(CoordinatorEntity[EpsonCoordinator]):
    """Base class for all entities."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: EpsonCoordinator, key: str, uid_suffix: str | None = None) -> None:
        super().__init__(coordinator)
        self._attr_translation_key = key
        uid = coordinator.serial or coordinator.config_entry.entry_id
        self._attr_unique_id = f"{uid}_{uid_suffix or key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, uid)},
            manufacturer=MANUFACTURER,
            name=coordinator.config_entry.title,
            serial_number=coordinator.serial,
            sw_version=coordinator.firmware,
        )

    @property
    def is_on_state(self) -> bool:
        return bool(self.coordinator.data) and self.coordinator.data.power == PWR_ON

    @property
    def available(self) -> bool:
        """Entities that need the projector on are unavailable otherwise."""
        return super().available and self._requires_on_ok

    _requires_on = True

    @property
    def _requires_on_ok(self) -> bool:
        return not self._requires_on or self.is_on_state
