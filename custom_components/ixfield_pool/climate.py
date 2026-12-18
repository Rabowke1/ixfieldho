"""Klima: Wassertemperatur, Heiz-/Kühlmodus und Leistungsstufe der Wärmepumpe."""

from __future__ import annotations

from typing import Any

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import IxfieldConfigEntry
from .entity import IxfieldEntity

TEMPERATURE = "poolTempWithSettings"
MODE = "targetHeaterMode"
STATE = "heaterMode"
POWER = "heaterMaxPowerLevel"

MODES = {
    "HEATING": HVACMode.HEAT,
    "COOLING": HVACMode.COOL,
    "AUTO": HVACMode.HEAT_COOL,
    "DISABLED": HVACMode.OFF,
}
ACTIONS = {
    "HEATING": HVACAction.HEATING,
    "COOLING": HVACAction.COOLING,
    "STANDBY": HVACAction.IDLE,
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IxfieldConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    if TEMPERATURE in coordinator.data.controls:
        async_add_entities([IxfieldClimate(coordinator, "heating", TEMPERATURE)])


class IxfieldClimate(IxfieldEntity, ClimateEntity):
    """Die Poolheizung."""

    _attr_name = None  # trägt den Namen des Geräts
    _attr_temperature_unit = UnitOfTemperature.CELSIUS

    def _options(self, control: str) -> list[str]:
        values = self.coordinator.data.option(control, "values") or []
        return [item["value"] for item in values if item.get("value")]

    def _current(self, control: str) -> str | None:
        data = self.coordinator.data
        return data.text(control, "desiredValue") or data.text(control)

    @property
    def supported_features(self) -> ClimateEntityFeature:
        features = ClimateEntityFeature.TARGET_TEMPERATURE
        modes = self.hvac_modes
        if HVACMode.OFF in modes and len(modes) > 1:
            features |= ClimateEntityFeature.TURN_OFF | ClimateEntityFeature.TURN_ON
        if self.preset_modes:
            features |= ClimateEntityFeature.PRESET_MODE
        return features

    @property
    def min_temp(self) -> float:
        return float(self.coordinator.data.option(TEMPERATURE, "min") or 0)

    @property
    def max_temp(self) -> float:
        return float(self.coordinator.data.option(TEMPERATURE, "max") or 40)

    @property
    def target_temperature_step(self) -> float:
        return float(self.coordinator.data.option(TEMPERATURE, "step") or 0.5)

    @property
    def current_temperature(self) -> float | None:
        return self.coordinator.data.number(TEMPERATURE)

    @property
    def target_temperature(self) -> float | None:
        return self.coordinator.data.number(TEMPERATURE, "desiredValue")

    @property
    def hvac_modes(self) -> list[HVACMode]:
        modes = [MODES[value] for value in self._options(MODE) if value in MODES]
        # Ohne Modus-Steuerung bleibt nur die Temperaturvorgabe.
        return modes or [HVACMode.HEAT]

    @property
    def hvac_mode(self) -> HVACMode | None:
        if MODE not in self.coordinator.data.controls:
            return HVACMode.HEAT
        return MODES.get(self._current(MODE) or "")

    @property
    def hvac_action(self) -> HVACAction | None:
        if self.hvac_mode == HVACMode.OFF:
            return HVACAction.OFF
        return ACTIONS.get(self.coordinator.data.text(STATE) or "")

    @property
    def preset_modes(self) -> list[str] | None:
        return [value.lower() for value in self._options(POWER)] or None

    @property
    def preset_mode(self) -> str | None:
        value = self._current(POWER)
        return value.lower() if value else None

    async def async_set_temperature(self, **kwargs: Any) -> None:
        temperature = kwargs[ATTR_TEMPERATURE]
        await self.coordinator.async_set(TEMPERATURE, f"{temperature:g}", "desiredValue")

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        value = next(key for key, mode in MODES.items() if mode == hvac_mode)
        await self.coordinator.async_set(MODE, value, "desiredValue")

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        await self.coordinator.async_set(POWER, preset_mode.upper(), "desiredValue")
