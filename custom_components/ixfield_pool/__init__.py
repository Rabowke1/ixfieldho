"""iXfield Pool: Poolsteuerung über die iXfield-Cloud."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .coordinator import IxfieldConfigEntry, IxfieldCoordinator

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.CLIMATE,
    Platform.LIGHT,
    Platform.NUMBER,
    Platform.SENSOR,
    Platform.SWITCH,
]


async def async_setup_entry(hass: HomeAssistant, entry: IxfieldConfigEntry) -> bool:
    """Richtet den Pool ein."""
    coordinator = IxfieldCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: IxfieldConfigEntry) -> bool:
    """Entfernt den Pool."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
