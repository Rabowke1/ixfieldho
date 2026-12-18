"""Gemeinsame Basis aller Pool-Entitäten."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import IxfieldCoordinator


class IxfieldEntity(CoordinatorEntity[IxfieldCoordinator]):
    """Entität, die an einer Steuerung (``control``) des Pools hängt."""

    _attr_has_entity_name = True
    # Entitäten ohne eigene Steuerung (Online-Status, Meldungen) setzen None.
    control: str | None = None

    def __init__(
        self, coordinator: IxfieldCoordinator, key: str, control: str | None = None
    ) -> None:
        super().__init__(coordinator)
        self.control = control
        self._attr_translation_key = key
        self._attr_unique_id = f"{coordinator.device_id}_{key}"
        info = coordinator.data.info
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.device_id)},
            name=info.get("customName") or info.get("name") or "Pool",
            manufacturer="iXfield",
            model=(info.get("thingType") or {}).get("businessName"),
            serial_number=info.get("controller"),
            configuration_url=f"https://www.ixfield.com/app/device/{coordinator.device_id}",
        )

    @property
    def available(self) -> bool:
        data = self.coordinator.data
        return (
            super().available
            and data.online
            and (self.control is None or self.control in data.controls)
        )
