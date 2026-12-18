"""Einrichtung über die Oberfläche."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import IxfieldAuthError, IxfieldClient, IxfieldError, parse_device_id
from .const import CONF_DEVICE_ID, DOMAIN

_LOGGER = logging.getLogger(__name__)

CONF_DEVICE = "device"

_PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_EMAIL): TextSelector(
            TextSelectorConfig(type=TextSelectorType.EMAIL)
        ),
        vol.Required(CONF_PASSWORD): _PASSWORD,
        vol.Optional(CONF_DEVICE): TextSelector(),
    }
)


def _device_name(device: Mapping[str, Any]) -> str:
    return device.get("customName") or device.get("name") or "Pool"


class IxfieldConfigFlow(ConfigFlow, domain=DOMAIN):
    """Fragt die Zugangsdaten ab und wählt den Pool aus."""

    VERSION = 1

    def __init__(self) -> None:
        self._credentials: dict[str, str] = {}
        self._devices: dict[str, str] = {}  # ID -> Name

    def _client(self, email: str, password: str) -> IxfieldClient:
        return IxfieldClient(async_get_clientsession(self.hass), email, password)

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            email = user_input[CONF_EMAIL].strip()
            self._credentials = {
                CONF_EMAIL: email,
                CONF_PASSWORD: user_input[CONF_PASSWORD],
            }
            client = self._client(email, user_input[CONF_PASSWORD])
            try:
                await client.login()
                if user_input.get(CONF_DEVICE):
                    # Gerät ausdrücklich angegeben (URL aus der Web-App oder ID)
                    device_id = parse_device_id(user_input[CONF_DEVICE])
                    data = await client.get_device(device_id)
                    return await self._create(device_id, _device_name(data.info))
                self._devices = {
                    device["id"]: _device_name(device)
                    for device in await client.get_devices()
                }
            except IxfieldAuthError:
                errors["base"] = "invalid_auth"
            except IxfieldError as err:
                _LOGGER.warning("iXfield-Einrichtung fehlgeschlagen: %s", err)
                errors["base"] = (
                    "device_not_found" if user_input.get(CONF_DEVICE) else "cannot_connect"
                )
            else:
                if len(self._devices) == 1:
                    device_id, name = next(iter(self._devices.items()))
                    return await self._create(device_id, name)
                if self._devices:
                    return await self.async_step_device()
                errors["base"] = "no_devices"

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(USER_SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_device(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            device_id = user_input[CONF_DEVICE]
            return await self._create(device_id, self._devices[device_id])
        options = [
            {"value": device_id, "label": name}
            for device_id, name in self._devices.items()
        ]
        return self.async_show_form(
            step_id="device",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_DEVICE): SelectSelector(
                        SelectSelectorConfig(options=options)
                    )
                }
            ),
        )

    async def _create(self, device_id: str, name: str) -> ConfigFlowResult:
        await self.async_set_unique_id(device_id)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=name, data={**self._credentials, CONF_DEVICE_ID: device_id}
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                await self._client(
                    entry.data[CONF_EMAIL], user_input[CONF_PASSWORD]
                ).login()
            except IxfieldAuthError:
                errors["base"] = "invalid_auth"
            except IxfieldError:
                errors["base"] = "cannot_connect"
            else:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_PASSWORD: user_input[CONF_PASSWORD]}
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): _PASSWORD}),
            description_placeholders={"email": entry.data[CONF_EMAIL]},
            errors=errors,
        )
