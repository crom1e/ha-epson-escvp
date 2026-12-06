"""Sensor platform."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import ERROR_CODES, POWER_STATE_OPTIONS, POWER_STATES
from .coordinator import EpsonConfigEntry, EpsonCoordinator, EpsonData
from .entity import EpsonEntity


@dataclass(frozen=True, kw_only=True)
class EpsonSensorDescription(SensorEntityDescription):
    value_fn: Callable[[EpsonData], str | int | None]
    requires_on: bool = True
    requires_key: str | None = None


def _lens(axis: str) -> Callable[[EpsonData], int | None]:
    return lambda d: d.lens.get(axis)


SENSORS: tuple[EpsonSensorDescription, ...] = (
    EpsonSensorDescription(
        key="power_state",
        translation_key="power_state",
        device_class=SensorDeviceClass.ENUM,
        options=POWER_STATE_OPTIONS,
        value_fn=lambda d: POWER_STATES.get(d.power or "", None),
        requires_on=False,
    ),
    EpsonSensorDescription(
        key="lamp_hours",
        translation_key="lamp_hours",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.HOURS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.lamp,
        requires_on=False,
    ),
    *(
        EpsonSensorDescription(
            key=key,
            translation_key=key,
            entity_category=EntityCategory.DIAGNOSTIC,
            state_class=SensorStateClass.MEASUREMENT,
            value_fn=_lens(axis),
        )
        for key, axis in (
            ("lens_zoom", "ZOOM"),
            ("lens_focus", "FOCUS"),
            ("lens_shift_v", "LENS"),
            ("lens_shift_h", "HLENS"),
        )
    ),
    EpsonSensorDescription(
        key="signal",
        translation_key="signal",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.values.get("SIGNAL"),
        requires_key="SIGNAL",
    ),
    EpsonSensorDescription(
        key="error",
        translation_key="error",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: (
            None if d.values.get("ERR") is None else ERROR_CODES.get(d.values["ERR"], f"Code {d.values['ERR']}")
        ),
        requires_key="ERR",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: EpsonConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    coord = entry.runtime_data
    async_add_entities(
        EpsonSensor(coord, d) for d in SENSORS if d.requires_key is None or d.requires_key in coord.supported
    )


class EpsonSensor(EpsonEntity, SensorEntity):
    entity_description: EpsonSensorDescription

    def __init__(self, coordinator: EpsonCoordinator, description: EpsonSensorDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._requires_on = description.requires_on

    @property
    def native_value(self) -> str | int | None:
        return self.entity_description.value_fn(self.coordinator.data)
