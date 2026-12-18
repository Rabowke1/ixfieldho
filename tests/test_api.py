"""Tests des Cloud-Clients: Anmelde-Rechnung, Auswertung und Schreibsperre."""

import hashlib
import os
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.ixfield_pool import api


def test_srp_matches_server_side():
    """Client und (nachgerechnete) Serverseite kommen auf denselben Schlüssel."""
    password, user_id, salt = "geheim", "user-123", os.urandom(16).hex()
    user_hash = hashlib.sha256(
        f"{api.COGNITO_POOL_NAME}{user_id}:{password}".encode()
    ).hexdigest()
    x = int(api._hex_hash(api._pad_hex(salt) + user_hash), 16)
    verifier = pow(api.G, x, api.N)
    small_a, big_a = api.srp_start()
    small_b = int.from_bytes(os.urandom(128), "big") % api.N
    big_b = (api.K * verifier + pow(api.G, small_b, api.N)) % api.N

    u = int(api._hex_hash(api._pad_hex(big_a) + api._pad_hex(big_b)), 16)
    server_s = pow(big_a * pow(verifier, u, api.N), small_b, api.N)
    import hmac

    prk = hmac.new(
        bytes.fromhex(api._pad_hex(u)),
        bytes.fromhex(api._pad_hex(server_s)),
        hashlib.sha256,
    ).digest()
    server_key = hmac.new(prk, b"Caldera Derived Key\x01", hashlib.sha256).digest()[:16]

    assert api.srp_session_key(small_a, big_a, big_b, salt, user_id, password) == server_key
    assert api.srp_session_key(small_a, big_a, big_b, salt, user_id, "falsch") != server_key


def test_parse_device(device_response):
    data = api.parse_device(device_response)

    assert data.online
    assert data.number("poolTempWithSettings") == 20.6
    assert data.number("poolTempWithSettings", "desiredValue") == 24
    assert data.text("targetHeaterMode") == "HEATING"
    assert data.option("poolTempWithSettings", "max") == 40
    assert data.schedule == "Sommer"
    # Zubehör wird unabhängig vom Ausgang gefunden, der Befehl behält den vollen Namen
    assert data.controls["auxRGBLightsState"]["name"] == "auxRGBLightsState|aux12Output"
    assert data.number("gibtEsNicht") is None


def test_parse_device_survives_missing_side_data(device_response):
    """Fehlen Stammdaten und Zeitplan, bleiben die Live-Daten nutzbar."""
    device_response["info"] = None
    device_response["schedule"] = None

    data = api.parse_device(device_response)

    assert data.online
    assert data.events == []
    assert data.schedule is None
    assert data.number("targetpH") == 7.2


def test_parse_events(device_response):
    device_response["info"]["eventDetectionPoints"] = [
        {
            "name": "Durchfluss",
            "eventCodes": [
                {"name": "noFlow", "level": 3, "description": "Kein Durchfluss", "timestamp": "t"}
            ],
        }
    ]
    assert api.parse_device(device_response).events == [
        {
            "source": "Durchfluss",
            "name": "noFlow",
            "level": 3,
            "description": "Kein Durchfluss",
            "timestamp": "t",
        }
    ]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("RGV2aWNlOjE=", "RGV2aWNlOjE="),
        (" https://www.ixfield.com/app/device/RGV2aWNlOjE= ", "RGV2aWNlOjE="),
        ("https://www.ixfield.com/app/device/RGV2aWNlOjE=/?tab=1", "RGV2aWNlOjE="),
    ],
)
def test_parse_device_id(text, expected):
    assert api.parse_device_id(text) == expected


def _client_with_session(response: dict) -> tuple[api.IxfieldClient, MagicMock]:
    resp = MagicMock(status=200)
    resp.json = AsyncMock(return_value=response)
    context = MagicMock()
    context.__aenter__ = AsyncMock(return_value=resp)
    context.__aexit__ = AsyncMock(return_value=False)
    session = MagicMock()
    session.post = MagicMock(return_value=context)
    client = api.IxfieldClient(session, "a@b.c", "pw")
    client._token = "token"
    client._token_expires = float("inf")
    return client, session


@pytest.mark.parametrize(
    "name",
    [
        "targetpH",
        "targetORP",
        "remainingAgentA",
        "dosingPumpA",
        "chlorinatorMaxOutputCl.2",
        "orpProbeVoltageOffset",
        "dosingPumppHProbeParB",
        "chlorinatorStateOverride",
        "pHStateOverride",
        "activateDisinfectionBoost",
        "filtrationStateOverride",
        "",
    ],
)
async def test_chemistry_and_service_controls_cannot_be_written(name):
    """Wasserchemie, Service-Abläufe und Expertenmodus: kein Befehl verlässt das Haus."""
    client, session = _client_with_session({})

    with pytest.raises(api.IxfieldWriteNotAllowed):
        await client.set_control("dev", name, "1")

    session.post.assert_not_called()


def test_write_list_is_exactly_the_agreed_one():
    assert api.WRITABLE_CONTROLS == {
        "poolTempWithSettings",
        "targetHeaterMode",
        "heaterMaxPowerLevel",
        "startCoolingTemp",
        "filtrationState",
        "auxCounterflowState",
        "auxRGBLightsState",
    }


async def test_allowed_control_is_sent():
    client, session = _client_with_session({"data": {"deviceControl": {"success": True}}})

    await client.set_control("dev", "auxRGBLightsState|aux12Output", "ON")

    sent = session.post.call_args.kwargs["json"]["variables"]["data"]
    assert sent == {"deviceId": "dev", "name": "auxRGBLightsState|aux12Output", "value": "ON"}


async def test_rejected_command_raises():
    client, _ = _client_with_session({"data": {"deviceControl": {"success": False}}})

    with pytest.raises(api.IxfieldError):
        await client.set_control("dev", "filtrationState", "ON")
