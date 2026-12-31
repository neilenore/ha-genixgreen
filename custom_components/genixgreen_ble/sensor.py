"""Battery sensors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import GenixGreenConfigEntry, GenixGreenCoordinator
from .protocol import BatteryData

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class GenixGreenSensorDescription(SensorEntityDescription):
    """Sensor with the function that reads its value."""

    value_fn: Callable[[BatteryData], StateType]
    state_class: SensorStateClass | str | None = SensorStateClass.MEASUREMENT


SENSORS: tuple[GenixGreenSensorDescription, ...] = (
    GenixGreenSensorDescription(
        key="soc",
        device_class=SensorDeviceClass.BATTERY,
        native_unit_of_measurement=PERCENTAGE,
        value_fn=lambda d: d.soc,
    ),
    GenixGreenSensorDescription(
        key="voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        suggested_display_precision=2,
        value_fn=lambda d: d.voltage,
    ),
    GenixGreenSensorDescription(
        key="current",
        device_class=SensorDeviceClass.CURRENT,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        suggested_display_precision=1,
        value_fn=lambda d: d.current,
    ),
    GenixGreenSensorDescription(
        key="power",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        suggested_display_precision=0,
        value_fn=lambda d: d.power,
    ),
    GenixGreenSensorDescription(
        key="remaining_ah",
        translation_key="remaining_ah",
        native_unit_of_measurement="Ah",
        suggested_display_precision=1,
        value_fn=lambda d: d.remaining_ah,
    ),
    GenixGreenSensorDescription(
        key="runtime",
        translation_key="runtime",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.HOURS,
        suggested_display_precision=1,
        value_fn=lambda d: d.runtime,
    ),
    GenixGreenSensorDescription(
        key="full_ah",
        translation_key="full_ah",
        native_unit_of_measurement="Ah",
        suggested_display_precision=1,
        value_fn=lambda d: d.full_ah,
    ),
    GenixGreenSensorDescription(
        key="charged_kwh",
        translation_key="charged_kwh",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=1,
        value_fn=lambda d: d.charged_kwh,
    ),
    GenixGreenSensorDescription(
        key="discharged_kwh",
        translation_key="discharged_kwh",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=1,
        value_fn=lambda d: d.discharged_kwh,
    ),
    GenixGreenSensorDescription(
        key="pack",
        translation_key="pack",
        state_class=None,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.pack,
    ),
    GenixGreenSensorDescription(
        key="cell_difference",
        translation_key="cell_difference",
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.MILLIVOLT,
        value_fn=lambda d: d.cell_difference,
    ),
    GenixGreenSensorDescription(
        key="cell_min",
        translation_key="cell_min",
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        suggested_display_precision=3,
        value_fn=lambda d: d.cell_min,
    ),
    GenixGreenSensorDescription(
        key="cell_max",
        translation_key="cell_max",
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        suggested_display_precision=3,
        value_fn=lambda d: d.cell_max,
    ),
    GenixGreenSensorDescription(
        key="soh",
        translation_key="soh",
        native_unit_of_measurement=PERCENTAGE,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.soh,
    ),
    GenixGreenSensorDescription(
        key="cycles",
        translation_key="cycles",
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.cycles,
    ),
)


def _item(values: tuple, index: int) -> StateType:
    return values[index] if index < len(values) else None


def _cell(index: int) -> GenixGreenSensorDescription:
    return GenixGreenSensorDescription(
        key=f"cell_{index + 1}",
        translation_key="cell",
        translation_placeholders={"number": str(index + 1)},
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        suggested_display_precision=3,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: _item(d.cells, index) or None,
    )


def _temperature(index: int, count: int) -> GenixGreenSensorDescription:
    # The last two sensors are the air inside the case and the circuit board.
    kind = {count - 2: "temp_ambient", count - 1: "temp_board"}.get(index, "temp_cell")
    return GenixGreenSensorDescription(
        key=f"temperature_{index + 1}",
        translation_key=kind,
        translation_placeholders={"number": str(index + 1)} if kind == "temp_cell" else {},
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        value_fn=lambda d: _item(d.temperatures, index),
    )


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GenixGreenConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Create the sensors of one battery."""
    coordinator = entry.runtime_data
    temps = len(coordinator.data.temperatures)
    async_add_entities(
        GenixGreenSensor(coordinator, description)
        for description in (
            *SENSORS,
            *(_cell(i) for i in range(len(coordinator.data.cells))),
            *(_temperature(i, temps) for i in range(temps)),
        )
    )


class GenixGreenSensor(CoordinatorEntity[GenixGreenCoordinator], SensorEntity):
    """One value of one battery."""

    entity_description: GenixGreenSensorDescription
    _attr_has_entity_name = True

    def __init__(
        self, coordinator: GenixGreenCoordinator, description: GenixGreenSensorDescription
    ) -> None:
        """Initialize."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{coordinator.address}_{description.key}"
        self._attr_device_info = DeviceInfo(
            connections={(CONNECTION_BLUETOOTH, coordinator.address)},
            name=coordinator.config_entry.title,
            manufacturer="GenixGreen",
            serial_number=coordinator.config_entry.title,
        )

    @property
    def native_value(self) -> StateType:
        """Return the value."""
        return self.entity_description.value_fn(self.coordinator.data)
