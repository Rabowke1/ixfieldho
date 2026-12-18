"""Schalter: Umwälzpumpe und Gegenstrom."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import IxfieldConfigEntry
from .entity import IxfieldEntity

# Übersetzungsschlüssel -> Steuerung
SWITCHES = {
    "filtration": "filtrationState",
    "counterflow": "auxCounterflowState",
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IxfieldConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        IxfieldSwitch(coordinator, key, control)
        for key, control in SWITCHES.items()
        if control in coordinator.data.controls
    )


class IxfieldSwitch(IxfieldEntity, SwitchEntity):
    """Ein schaltbarer Ausgang."""

    @property
    def is_on(self) -> bool | None:
        value = self.coordinator.data.text(self.control)
        return None if value is None else value == "true"

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_toggle(self.control, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_toggle(self.control, False)
