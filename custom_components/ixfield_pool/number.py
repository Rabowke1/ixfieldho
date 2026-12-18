"""Zahl: Kühltemperatur (ab welcher Wassertemperatur gekühlt wird)."""

from __future__ import annotations

from homeassistant.components.number import NumberDeviceClass, NumberEntity
from homeassistant.const import EntityCategory, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import IxfieldConfigEntry
from .entity import IxfieldEntity

CONTROL = "startCoolingTemp"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IxfieldConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    if CONTROL in coordinator.data.controls:
        async_add_entities([IxfieldCoolingTemperature(coordinator, "cooling_start", CONTROL)])


class IxfieldCoolingTemperature(IxfieldEntity, NumberEntity):
    """Die Kühltemperatur."""

    _attr_device_class = NumberDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_entity_category = EntityCategory.CONFIG

    @property
    def native_min_value(self) -> float:
        return float(self.coordinator.data.option(self.control, "min") or 20)

    @property
    def native_max_value(self) -> float:
        return float(self.coordinator.data.option(self.control, "max") or 36)

    @property
    def native_step(self) -> float:
        return float(self.coordinator.data.option(self.control, "step") or 0.5)

    @property
    def native_value(self) -> float | None:
        return self.coordinator.data.number(self.control)

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_set(self.control, f"{value:g}")
