"""Tests in einem echten Home-Assistant-Kern mit nachgebildeter Cloud."""

from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er

from custom_components.ixfield_pool import api
from custom_components.ixfield_pool.const import DOMAIN

DEVICE_ID = "RGV2aWNlOjE="
ENTRY_DATA = {"email": "a@b.c", "password": "pw", "device_id": DEVICE_ID}


@pytest.fixture
def cloud(device_response):
    """Ersetzt Anmeldung, Lesen und Schreiben der Cloud."""
    with (
        patch.object(api.IxfieldClient, "login", AsyncMock()) as login,
        patch.object(
            api.IxfieldClient,
            "get_device",
            AsyncMock(side_effect=lambda _id: api.parse_device(device_response)),
        ) as get_device,
        patch.object(
            api.IxfieldClient,
            "get_devices",
            AsyncMock(return_value=[{"id": DEVICE_ID, "name": "Pool", "customName": None}]),
        ) as get_devices,
        patch.object(api.IxfieldClient, "_graphql", AsyncMock()) as graphql,
        # Die echte HTTP-Sitzung wird nie gebraucht (und lässt sich unter Windows
        # in der Testumgebung nicht anlegen).
        patch("custom_components.ixfield_pool.coordinator.async_get_clientsession"),
        patch("custom_components.ixfield_pool.config_flow.async_get_clientsession"),
    ):
        graphql.return_value = {"data": {"deviceControl": {"success": True}}}
        yield type(
            "Cloud",
            (),
            {"login": login, "get_device": get_device, "get_devices": get_devices, "graphql": graphql},
        )


async def _setup(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, data=ENTRY_DATA, unique_id=DEVICE_ID)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _entity(hass: HomeAssistant, platform: str, key: str) -> str:
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{DEVICE_ID}_{key}")
    assert entity_id, f"{platform}.{key} fehlt"
    return entity_id


def _sent(cloud) -> list[dict]:
    return [call.args[1]["data"] for call in cloud.graphql.call_args_list]


async def test_entities_show_pool_values(hass: HomeAssistant, cloud):
    await _setup(hass)

    climate = hass.states.get(_entity(hass, "climate", "heating"))
    assert climate.state == "heat"
    assert climate.attributes["current_temperature"] == 20.6
    assert climate.attributes["temperature"] == 24
    assert climate.attributes["hvac_action"] == "heating"
    assert climate.attributes["preset_mode"] == "normal"
    assert set(climate.attributes["hvac_modes"]) == {"heat", "cool", "heat_cool", "off"}
    assert climate.attributes["max_temp"] == 40

    expected = {
        ("sensor", "water_temperature"): "20.6",
        ("sensor", "return_temperature"): "21.2",
        ("sensor", "ph"): "7.2",
        ("sensor", "ph_setpoint"): "7.2",
        ("sensor", "orp"): "730.0",
        ("sensor", "orp_setpoint"): "700.0",
        ("sensor", "salinity"): "0.56",
        ("sensor", "agent_a_remaining"): "7.41",
        ("sensor", "heater_state"): "heating",
        ("sensor", "connection_type"): "wifi",
        ("sensor", "active_schedule"): "Sommer",
        ("switch", "filtration"): "on",
        ("switch", "counterflow"): "off",
        ("light", "lights"): "off",
        ("number", "cooling_start"): "35.0",
        ("binary_sensor", "online"): "on",
        ("binary_sensor", "problem"): "off",
    }
    for (platform, key), state in expected.items():
        assert hass.states.get(_entity(hass, platform, key)).state == state, key


async def test_chemistry_is_read_only(hass: HomeAssistant, cloud):
    """pH, Redox und Dosiermittel gibt es nur als Sensor, nie als einstellbare Entität."""
    await _setup(hass)

    writable = [
        entry.unique_id.removeprefix(f"{DEVICE_ID}_")
        for entry in er.async_get(hass).entities.values()
        if entry.platform == DOMAIN and entry.domain not in ("sensor", "binary_sensor")
    ]
    assert sorted(writable) == ["cooling_start", "counterflow", "filtration", "heating", "lights"]


async def test_setup_and_polling_never_write(hass: HomeAssistant, cloud):
    await _setup(hass)
    cloud.graphql.assert_not_called()


async def test_switch_and_light_commands(hass: HomeAssistant, cloud):
    await _setup(hass)
    light = _entity(hass, "light", "lights")
    pump = _entity(hass, "switch", "filtration")

    await hass.services.async_call("light", "turn_on", {"entity_id": light}, blocking=True)
    await hass.services.async_call("switch", "turn_off", {"entity_id": pump}, blocking=True)

    assert _sent(cloud) == [
        {"deviceId": DEVICE_ID, "name": "auxRGBLightsState|aux12Output", "value": "ON"},
        {"deviceId": DEVICE_ID, "name": "filtrationState", "value": "OFF"},
    ]
    # Anzeige folgt sofort dem Befehl
    assert hass.states.get(light).state == "on"
    assert hass.states.get(pump).state == "off"


async def test_sent_value_is_held_while_cloud_reports_old_state(hass: HomeAssistant, cloud):
    entry = await _setup(hass)
    light = _entity(hass, "light", "lights")
    await hass.services.async_call("light", "turn_on", {"entity_id": light}, blocking=True)

    await entry.runtime_data.async_refresh()  # Cloud meldet noch "aus"
    await hass.async_block_till_done()

    assert hass.states.get(light).state == "on"


async def test_climate_commands(hass: HomeAssistant, cloud):
    await _setup(hass)
    climate = _entity(hass, "climate", "heating")

    await hass.services.async_call(
        "climate", "set_temperature", {"entity_id": climate, "temperature": 26.5}, blocking=True
    )
    await hass.services.async_call(
        "climate", "set_hvac_mode", {"entity_id": climate, "hvac_mode": "off"}, blocking=True
    )
    await hass.services.async_call(
        "climate", "set_preset_mode", {"entity_id": climate, "preset_mode": "silent"}, blocking=True
    )
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": _entity(hass, "number", "cooling_start"), "value": 30},
        blocking=True,
    )

    assert [(c["name"], c["value"]) for c in _sent(cloud)] == [
        ("poolTempWithSettings", "26.5"),
        ("targetHeaterMode", "DISABLED"),
        ("heaterMaxPowerLevel", "SILENT"),
        ("startCoolingTemp", "30"),
    ]
    state = hass.states.get(climate)
    assert state.state == "off"
    assert state.attributes["temperature"] == 26.5
    assert state.attributes["preset_mode"] == "silent"


async def test_offline_pool_makes_entities_unavailable(hass: HomeAssistant, cloud, device_response):
    device_response["info"]["connectionStatus"] = "OFFLINE"
    await _setup(hass)

    assert hass.states.get(_entity(hass, "switch", "filtration")).state == "unavailable"
    assert hass.states.get(_entity(hass, "binary_sensor", "online")).state == "off"


async def test_problem_sensor(hass: HomeAssistant, cloud, device_response):
    device_response["info"]["eventDetectionPoints"] = [
        {"name": "Durchfluss", "eventCodes": [{"name": "noFlow", "level": 3, "description": "Kein Durchfluss", "timestamp": "t"}]},
        {"name": "Status", "eventCodes": [{"name": "winter", "level": 0, "description": "Wintermodus", "timestamp": "t"}]},
    ]
    await _setup(hass)

    state = hass.states.get(_entity(hass, "binary_sensor", "problem"))
    assert state.state == "on"
    assert state.attributes["messages"] == ["Kein Durchfluss"]
    assert state.attributes["highest_level"] == 3


async def test_config_flow_finds_single_pool(hass: HomeAssistant, cloud):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"email": "a@b.c", "password": "pw"}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Pool"
    assert result["data"] == ENTRY_DATA


async def test_config_flow_accepts_device_url(hass: HomeAssistant, cloud):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"email": "a@b.c", "password": "pw", "device": f"https://www.ixfield.com/app/device/{DEVICE_ID}"},
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"]["device_id"] == DEVICE_ID
    cloud.get_devices.assert_not_called()


async def test_config_flow_wrong_password(hass: HomeAssistant, cloud):
    cloud.login.side_effect = api.IxfieldAuthError("nein")
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"email": "a@b.c", "password": "falsch"}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_wrong_password_later_starts_reauth(hass: HomeAssistant, cloud):
    cloud.get_device.side_effect = api.IxfieldAuthError("nein")
    entry = MockConfigEntry(domain=DOMAIN, data=ENTRY_DATA, unique_id=DEVICE_ID)
    entry.add_to_hass(hass)

    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert any(flow["context"]["source"] == "reauth" for flow in hass.config_entries.flow.async_progress())
