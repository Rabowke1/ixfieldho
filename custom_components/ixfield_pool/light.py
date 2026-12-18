"""Poolbeleuchtung (nur ein/aus; die Farbe bietet die Cloud nicht an)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import ColorMode, LightEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import IxfieldConfigEntry
from .entity import IxfieldEntity

CONTROL = "auxRGBLightsState"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IxfieldConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    if CONTROL in coordinator.data.controls:
        async_add_entities([IxfieldLight(coordinator, "lights", CONTROL)])


class IxfieldLight(IxfieldEntity, LightEntity):
    """Die Poolbeleuchtung."""

    _attr_color_mode = ColorMode.ONOFF
    _attr_supported_color_modes = {ColorMode.ONOFF}

    @property
    def is_on(self) -> bool | None:
        value = self.coordinator.data.text(self.control)
        return None if value is None else value == "true"

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_toggle(self.control, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_toggle(self.control, False)
