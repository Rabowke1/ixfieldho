"""Regelmäßige Abfrage der Pooldaten."""

from __future__ import annotations

import logging
import time

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import IxfieldAuthError, IxfieldClient, IxfieldError, PoolData
from .const import CONF_DEVICE_ID, DOMAIN, SCAN_INTERVAL, WRITE_HOLD_SECONDS

_LOGGER = logging.getLogger(__name__)

type IxfieldConfigEntry = ConfigEntry[IxfieldCoordinator]


class IxfieldCoordinator(DataUpdateCoordinator[PoolData]):
    """Hält die aktuellen Pooldaten und sendet Schaltbefehle."""

    config_entry: IxfieldConfigEntry

    def __init__(self, hass: HomeAssistant, entry: IxfieldConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
        )
        self.device_id: str = entry.data[CONF_DEVICE_ID]
        self.client = IxfieldClient(
            async_get_clientsession(hass),
            entry.data[CONF_EMAIL],
            entry.data[CONF_PASSWORD],
            hass.config.language,
        )
        # Zuletzt gesendete Werte: Schlüssel -> (Feld, Wert, gültig bis)
        self._pending: dict[str, tuple[str, str, float]] = {}

    async def _async_update_data(self) -> PoolData:
        try:
            data = await self.client.get_device(self.device_id)
        except IxfieldAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except IxfieldError as err:
            raise UpdateFailed(str(err)) from err
        self._apply_pending(data)
        return data

    def _apply_pending(self, data: PoolData) -> None:
        now = time.monotonic()
        for key, (field_name, value, until) in list(self._pending.items()):
            control = data.controls.get(key)
            if now >= until or control is None or control.get(field_name) == value:
                del self._pending[key]
            else:
                control[field_name] = value

    async def async_set(
        self,
        key: str,
        value: str,
        field_name: str = "value",
        shown: str | None = None,
    ) -> None:
        """Sendet einen Wert an eine freigegebene Steuerung.

        ``shown`` ist der Wert, den die Cloud danach im Feld ``field_name`` meldet,
        falls er sich vom gesendeten unterscheidet (Schalter: ON -> "true").
        """
        control = self.data.controls.get(key)
        if control is None:
            raise HomeAssistantError(f"Steuerung '{key}' ist nicht verfügbar")
        try:
            await self.client.set_control(self.device_id, control["name"], value)
        except IxfieldError as err:
            raise HomeAssistantError(str(err)) from err
        shown = value if shown is None else shown
        self._pending[key] = (field_name, shown, time.monotonic() + WRITE_HOLD_SECONDS)
        control[field_name] = shown
        self.async_set_updated_data(self.data)

    async def async_set_toggle(self, key: str, on: bool) -> None:
        """Schaltet einen Ausgang ein oder aus."""
        await self.async_set(key, "ON" if on else "OFF", shown="true" if on else "false")
