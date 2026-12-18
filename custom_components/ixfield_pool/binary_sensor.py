"""Binärsensoren: Online-Status und Störmeldungen."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import IxfieldConfigEntry
from .entity import IxfieldEntity

# Stufen der Cloud: 0 Status, 1 Info, 2 Warnung, 3 Fehler, 4 kritisch
PROBLEM_LEVEL = 2


async def async_setup_entry(
    hass: HomeAssistant,
    entry: IxfieldConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        [
            IxfieldOnlineSensor(coordinator, "online"),
            IxfieldProblemSensor(coordinator, "problem"),
        ]
    )


class IxfieldOnlineSensor(IxfieldEntity, BinarySensorEntity):
    """Ist die Poolsteuerung mit der Cloud verbunden."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def available(self) -> bool:
        # Muss gerade dann einen Wert liefern, wenn der Pool offline ist.
        return self.coordinator.last_update_success

    @property
    def is_on(self) -> bool:
        return self.coordinator.data.online


class IxfieldProblemSensor(IxfieldEntity, BinarySensorEntity):
    """Liegt eine Warnung oder ein Fehler vor; die Meldungen stehen in den Attributen."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    @property
    def is_on(self) -> bool:
        return any(
            event["level"] >= PROBLEM_LEVEL for event in self.coordinator.data.events
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        events = [e for e in self.coordinator.data.events if e["level"] >= 1]
        return {
            "messages": [e["description"] or e["name"] for e in events],
            "highest_level": max((e["level"] for e in events), default=0),
        }
