"""Sensoren: Messwerte und (nur lesend) die Sollwerte der Wasserchemie."""

from __future__ import annotations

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
    UnitOfElectricPotential,
    UnitOfTemperature,
    UnitOfVolume,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import IxfieldConfigEntry, IxfieldCoordinator
from .entity import IxfieldEntity


@dataclass(frozen=True, kw_only=True)
class IxfieldSensorDescription(SensorEntityDescription):
    """Beschreibt einen Sensor; ``key`` ist zugleich der Übersetzungsschlüssel."""

    control: str
    field: str = "value"


def _temperature(key: str, control: str) -> IxfieldSensorDescription:
    return IxfieldSensorDescription(
        key=key,
        control=control,
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
    )


def _percent(key: str, control: str, **kwargs) -> IxfieldSensorDescription:
    return IxfieldSensorDescription(
        key=key,
        control=control,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        **kwargs,
    )


def _enum(key: str, control: str, options: list[str], **kwargs) -> IxfieldSensorDescription:
    return IxfieldSensorDescription(
        key=key,
        control=control,
        device_class=SensorDeviceClass.ENUM,
        options=options,
        **kwargs,
    )


SENSORS: tuple[IxfieldSensorDescription, ...] = (
    _temperature("water_temperature", "poolTempWithSettings"),
    _temperature("return_temperature", "returnWaterTemperature"),
    _temperature("outside_temperature", "outsideTemperature"),
    _temperature("ambient_temperature", "ambientTemperature"),
    IxfieldSensorDescription(
        key="ph",
        control="targetpH",
        device_class=SensorDeviceClass.PH,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
    ),
    IxfieldSensorDescription(
        key="ph_setpoint",
        control="targetpH",
        field="desiredValue",
        device_class=SensorDeviceClass.PH,
        suggested_display_precision=2,
    ),
    IxfieldSensorDescription(
        key="orp",
        control="targetORP",
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.MILLIVOLT,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
    ),
    IxfieldSensorDescription(
        key="orp_setpoint",
        control="targetORP",
        field="desiredValue",
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.MILLIVOLT,
        suggested_display_precision=0,
    ),
    _percent("salinity", "salinity", suggested_display_precision=2),
    _percent("chlorinator_output", "chlorinatorOutputClPercent"),
    _percent("heater_power", "heaterStatePercent"),
    IxfieldSensorDescription(
        key="agent_a_remaining",
        control="remainingAgentA",
        device_class=SensorDeviceClass.VOLUME_STORAGE,
        native_unit_of_measurement=UnitOfVolume.LITERS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
    ),
    _enum("heater_state", "heaterMode", ["heating", "cooling", "standby"]),
    _percent("signal", "signal", entity_category=EntityCategory.DIAGNOSTIC),
    _enum(
        "connection_type",
        "connectionType",
        ["wifi", "ethernet", "mobile"],
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IxfieldConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = [
        IxfieldSensor(coordinator, description)
        for description in SENSORS
        if description.control in coordinator.data.controls
    ]
    entities.append(IxfieldScheduleSensor(coordinator, "active_schedule"))
    async_add_entities(entities)


class IxfieldSensor(IxfieldEntity, SensorEntity):
    """Ein Messwert des Pools."""

    entity_description: IxfieldSensorDescription

    def __init__(
        self, coordinator: IxfieldCoordinator, description: IxfieldSensorDescription
    ) -> None:
        super().__init__(coordinator, description.key, description.control)
        self.entity_description = description

    @property
    def native_value(self) -> float | str | None:
        description = self.entity_description
        data = self.coordinator.data
        if description.device_class == SensorDeviceClass.ENUM:
            value = (data.text(description.control, description.field) or "").lower()
            return value if value in (description.options or []) else None
        return data.number(description.control, description.field)


class IxfieldScheduleSensor(IxfieldEntity, SensorEntity):
    """Name des aktiven Zeitplans."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self) -> str | None:
        return self.coordinator.data.schedule
