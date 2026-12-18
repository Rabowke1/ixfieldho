"""Client für die iXfield-Cloud (api.ixfield.com).

Bewusst ohne Home-Assistant-Importe, damit er eigenständig testbar bleibt.

Sicherheit: Geschrieben wird ausschließlich über ``set_control`` und nur auf die
Steuerungen in ``WRITABLE_CONTROLS``. Wasserchemie (pH-/Redox-Sollwert, Dosierung,
Chlorausgabe, Elektroden-Offsets), Service-Abläufe und der Expertenmodus sind
darüber nicht erreichbar.
"""

from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass, field
import datetime
import hashlib
import hmac
import os
import time
from typing import Any

import aiohttp

COGNITO_URL = "https://cognito-idp.eu-central-1.amazonaws.com/"
COGNITO_CLIENT_ID = "5489vt8bvntn3v95tdt2nngq0r"
COGNITO_POOL_NAME = "jCOzBXuR0"  # User-Pool eu-central-1_jCOzBXuR0
API_URL = "https://api.ixfield.com/"
TIMEOUT = aiohttp.ClientTimeout(total=30)

# Die einzigen Steuerungen, die diese Integration verändern darf.
WRITABLE_CONTROLS = frozenset(
    {
        "poolTempWithSettings",  # Soll-Wassertemperatur
        "targetHeaterMode",  # Heizen / Kühlen / Auto / Aus
        "heaterMaxPowerLevel",  # Silent / Normal / Boost
        "startCoolingTemp",  # Kühltemperatur
        "filtrationState",  # Umwälzpumpe
        "auxCounterflowState",  # Gegenstrom
        "auxRGBLightsState",  # Beleuchtung
    }
)

N_HEX = (
    "FFFFFFFFFFFFFFFFC90FDAA22168C234C4C6628B80DC1CD1"
    "29024E088A67CC74020BBEA63B139B22514A08798E3404DD"
    "EF9519B3CD3A431B302B0A6DF25F14374FE1356D6D51C245"
    "E485B576625E7EC6F44C42E9A637ED6B0BFF5CB6F406B7ED"
    "EE386BFB5A899FA5AE9F24117C4B1FE649286651ECE45B3D"
    "C2007CB8A163BF0598DA48361C55D39A69163FA8FD24CF5F"
    "83655D23DCA3AD961C62F356208552BB9ED529077096966D"
    "670C354E4ABC9804F1746C08CA18217C32905E462E36CE3B"
    "E39E772C180E86039B2783A2EC07A28FB5C55DF06F4C52C9"
    "DE2BCBF6955817183995497CEA956AE515D2261898FA0510"
    "15728E5A8AAAC42DAD33170D04507A33A85521ABDF1CBA64"
    "ECFB850458DBEF0A8AEA71575D060C7DB3970F85A6E1E4C7"
    "ABF5AE8CDB0933D71E8C94E04A25619DCEE3D2261AD2EE6B"
    "F12FFA06D98A0864D87602733EC86A64521F2B18177B200C"
    "BBE117577A615D6C770988C0BAD946E208E24FA074E5AB31"
    "43DB5BFCE0FD108E4B82D120A93AD2CAFFFFFFFFFFFFFFFF"
)
N = int(N_HEX, 16)
G = 2

_CONTROL_FIELDS = "type name value desiredValue options settable"

# Drei getrennte Wurzelfelder: Scheitert ein Nebenfeld serverseitig, bleiben die
# Live-Daten trotzdem erhalten (GraphQL verwirft sonst das ganze Gerät).
DEVICE_QUERY = f"""
query ($id: ID!, $lang: String!) {{
  live: device(deviceId: $id) {{
    liveDeviceData {{
      operatingValues(lang: $lang) {{ {_CONTROL_FIELDS} }}
      controls(lang: $lang) {{ {_CONTROL_FIELDS} }}
    }}
  }}
  info: device(deviceId: $id) {{
    name
    customName
    controller
    connectionStatus
    thingType {{ businessName }}
    eventDetectionPoints {{
      name(lang: $lang)
      eventCodes {{ name level description(lang: $lang) timestamp }}
    }}
  }}
  schedule: device(deviceId: $id) {{
    activeTimeSchedule {{ name }}
  }}
}}
"""

DEVICES_QUERY = "query { userDevices { id name customName controller } }"

CONTROL_MUTATION = (
    "mutation ($data: ControlDeviceInput!) { deviceControl(input: $data) { success } }"
)


class IxfieldError(Exception):
    """Fehler bei der Kommunikation mit der iXfield-Cloud."""


class IxfieldAuthError(IxfieldError):
    """E-Mail oder Passwort werden nicht akzeptiert."""


class IxfieldWriteNotAllowed(IxfieldError):
    """Schreibzugriff auf eine nicht freigegebene Steuerung."""


def control_key(name: str) -> str:
    """Stabiler Schlüssel einer Steuerung.

    Zubehör heißt z. B. ``auxRGBLightsState|aux12Output``; der Teil hinter dem
    Strich hängt nur von der Verdrahtung ab.
    """
    return name.split("|", 1)[0]


@dataclass
class PoolData:
    """Ein Abfrageergebnis."""

    controls: dict[str, dict[str, Any]] = field(default_factory=dict)
    info: dict[str, Any] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)
    schedule: str | None = None

    @property
    def online(self) -> bool:
        """Ist die Poolsteuerung mit der Cloud verbunden (unbekannt zählt als ja)."""
        return self.info.get("connectionStatus", "ONLINE") == "ONLINE"

    def text(self, key: str, field_name: str = "value") -> str | None:
        """Rohwert einer Steuerung."""
        value = self.controls.get(key, {}).get(field_name)
        return None if value is None else str(value)

    def number(self, key: str, field_name: str = "value") -> float | None:
        """Zahlenwert einer Steuerung."""
        try:
            return float(self.text(key, field_name))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return None

    def option(self, key: str, option: str) -> Any:
        """Eintrag aus den Optionen einer Steuerung (min, max, step, values)."""
        return (self.controls.get(key, {}).get("options") or {}).get(option)


def parse_device(data: dict[str, Any]) -> PoolData:
    """Wandelt die Antwort auf DEVICE_QUERY in PoolData um."""
    live = ((data.get("live") or {}).get("liveDeviceData")) or {}
    controls: dict[str, dict[str, Any]] = {}
    for section in ("operatingValues", "controls"):
        for control in live.get(section) or []:
            if control and control.get("name"):
                controls[control_key(control["name"])] = control

    info = data.get("info") or {}
    events = [
        {
            "source": point.get("name"),
            "name": code.get("name"),
            "level": code.get("level") or 0,
            "description": code.get("description"),
            "timestamp": code.get("timestamp"),
        }
        for point in info.get("eventDetectionPoints") or []
        for code in point.get("eventCodes") or []
    ]
    schedule = ((data.get("schedule") or {}).get("activeTimeSchedule") or {}).get("name")
    return PoolData(controls=controls, info=info, events=events, schedule=schedule)


def parse_device_id(text: str) -> str:
    """Nimmt eine Geräte-ID oder die Geräte-URL der Web-App entgegen."""
    return text.strip().split("?", 1)[0].rstrip("/").rsplit("/", 1)[-1]


# --- Cognito-SRP ---------------------------------------------------------------


def _pad_hex(value: int | str) -> str:
    text = value if isinstance(value, str) else f"{value:x}"
    if len(text) % 2:
        return "0" + text
    if text[0] in "89ABCDEFabcdef":
        return "00" + text
    return text


def _hex_hash(hex_string: str) -> str:
    return hashlib.sha256(bytes.fromhex(hex_string)).hexdigest()


K = int(_hex_hash("00" + N_HEX + "02"), 16)


def srp_start() -> tuple[int, int]:
    """Erzeugt das geheime a und das öffentliche A."""
    small_a = int.from_bytes(os.urandom(128), "big") % N
    return small_a, pow(G, small_a, N)


def srp_session_key(
    small_a: int, big_a: int, big_b: int, salt_hex: str, user_id: str, password: str
) -> bytes:
    """Berechnet den Sitzungsschlüssel für die Passwort-Signatur."""
    if big_b % N == 0:
        raise IxfieldError("Ungültige Server-Antwort bei der Anmeldung")
    u = int(_hex_hash(_pad_hex(big_a) + _pad_hex(big_b)), 16)
    user_hash = hashlib.sha256(
        f"{COGNITO_POOL_NAME}{user_id}:{password}".encode()
    ).hexdigest()
    x = int(_hex_hash(_pad_hex(salt_hex) + user_hash), 16)
    s = pow(big_b - K * pow(G, x, N), small_a + u * x, N)
    prk = hmac.new(
        bytes.fromhex(_pad_hex(u)), bytes.fromhex(_pad_hex(s)), hashlib.sha256
    ).digest()
    return hmac.new(prk, b"Caldera Derived Key\x01", hashlib.sha256).digest()[:16]


def _cognito_timestamp(now: datetime.datetime) -> str:
    days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    months = [
        "Jan", "Feb", "Mar", "Apr", "May", "Jun",
        "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
    ]  # fmt: skip
    return (
        f"{days[now.weekday()]} {months[now.month - 1]} {now.day} "
        f"{now:%H:%M:%S} UTC {now.year}"
    )


def _challenge_response(
    params: dict[str, str], small_a: int, big_a: int, email: str, password: str
) -> dict[str, str]:
    user_id = params["USER_ID_FOR_SRP"]
    key = srp_session_key(
        small_a, big_a, int(params["SRP_B"], 16), params["SALT"], user_id, password
    )
    timestamp = _cognito_timestamp(datetime.datetime.now(datetime.UTC))
    message = (
        COGNITO_POOL_NAME.encode()
        + user_id.encode()
        + base64.b64decode(params["SECRET_BLOCK"])
        + timestamp.encode()
    )
    signature = base64.b64encode(hmac.new(key, message, hashlib.sha256).digest())
    return {
        "USERNAME": params.get("USERNAME", email),
        "TIMESTAMP": timestamp,
        "PASSWORD_CLAIM_SECRET_BLOCK": params["SECRET_BLOCK"],
        "PASSWORD_CLAIM_SIGNATURE": signature.decode(),
    }


# --- Client --------------------------------------------------------------------


class IxfieldClient:
    """Angemeldeter Zugriff auf die iXfield-Cloud."""

    def __init__(
        self, session: aiohttp.ClientSession, email: str, password: str, lang: str = "de"
    ) -> None:
        self._session = session
        self._email = email
        self._password = password
        self._lang = lang
        self._token: str | None = None
        self._token_expires = 0.0
        self._login_lock = asyncio.Lock()

    async def _cognito(self, target: str, body: dict[str, Any]) -> dict[str, Any]:
        headers = {
            "Content-Type": "application/x-amz-json-1.1",
            "X-Amz-Target": f"AWSCognitoIdentityProviderService.{target}",
        }
        try:
            async with self._session.post(
                COGNITO_URL, json=body, headers=headers, timeout=TIMEOUT
            ) as resp:
                data = await resp.json(content_type=None)
                status = resp.status
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise IxfieldError(f"Anmeldeserver nicht erreichbar: {err}") from err
        if status != 200:
            kind = str(data.get("__type", "")).rsplit("#", 1)[-1]
            message = data.get("message", "")
            if kind in ("NotAuthorizedException", "UserNotFoundException"):
                raise IxfieldAuthError(message or kind)
            raise IxfieldError(f"Anmeldung fehlgeschlagen: {kind} {message}".strip())
        return data

    async def login(self) -> None:
        """Meldet sich neu an und merkt sich das Zugriffstoken."""
        loop = asyncio.get_running_loop()
        small_a, big_a = await loop.run_in_executor(None, srp_start)
        challenge = await self._cognito(
            "InitiateAuth",
            {
                "AuthFlow": "USER_SRP_AUTH",
                "ClientId": COGNITO_CLIENT_ID,
                "AuthParameters": {"USERNAME": self._email, "SRP_A": f"{big_a:x}"},
            },
        )
        if challenge.get("ChallengeName") != "PASSWORD_VERIFIER":
            raise IxfieldError(
                f"Nicht unterstützte Anmeldestufe: {challenge.get('ChallengeName')}"
            )
        responses = await loop.run_in_executor(
            None,
            _challenge_response,
            challenge["ChallengeParameters"],
            small_a,
            big_a,
            self._email,
            self._password,
        )
        result = await self._cognito(
            "RespondToAuthChallenge",
            {
                "ChallengeName": "PASSWORD_VERIFIER",
                "ClientId": COGNITO_CLIENT_ID,
                "ChallengeResponses": responses,
            },
        )
        auth = result.get("AuthenticationResult")
        if not auth:
            # z. B. Zwei-Faktor-Anmeldung oder erzwungener Passwortwechsel
            raise IxfieldAuthError(
                f"Nicht unterstützte Anmeldestufe: {result.get('ChallengeName')}"
            )
        self._token = auth["AccessToken"]
        self._token_expires = time.monotonic() + int(auth.get("ExpiresIn", 3600)) - 120

    async def _ensure_token(self, force: bool = False) -> str:
        async with self._login_lock:
            if force or not self._token or time.monotonic() >= self._token_expires:
                await self.login()
            assert self._token
            return self._token

    async def _post(self, query: str, variables: dict[str, Any], token: str) -> dict:
        try:
            async with self._session.post(
                API_URL,
                json={"query": query, "variables": variables},
                headers={"Authorization": f"Bearer {token}"},
                timeout=TIMEOUT,
            ) as resp:
                if resp.status == 401:
                    return {"errors": [{"message": "UNAUTHORIZED"}]}
                if resp.status != 200:
                    raise IxfieldError(f"iXfield-API antwortet mit HTTP {resp.status}")
                return await resp.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise IxfieldError(f"iXfield-API nicht erreichbar: {err}") from err

    async def _graphql(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        """Führt eine Abfrage aus; liefert data und errors der Antwort."""
        result = await self._post(query, variables, await self._ensure_token())
        if _is_unauthorized(result) and not _has_data(result):
            # Token serverseitig verfallen: einmal neu anmelden.
            result = await self._post(
                query, variables, await self._ensure_token(force=True)
            )
        return result

    async def get_devices(self) -> list[dict[str, Any]]:
        """Geräte, auf die das Konto direkten Zugriff hat."""
        result = await self._graphql(DEVICES_QUERY, {})
        devices = (result.get("data") or {}).get("userDevices")
        if devices is None:
            raise IxfieldError(f"Geräteliste nicht lesbar: {_error_text(result)}")
        return [device for device in devices if device]

    async def get_device(self, device_id: str) -> PoolData:
        """Aktuelle Daten eines Geräts."""
        result = await self._graphql(
            DEVICE_QUERY, {"id": device_id, "lang": self._lang}
        )
        data = result.get("data") or {}
        if not data.get("live"):
            raise IxfieldError(f"Gerätedaten nicht lesbar: {_error_text(result)}")
        return parse_device(data)

    async def set_control(self, device_id: str, name: str, value: str) -> None:
        """Setzt eine freigegebene Steuerung. Alles andere wird abgelehnt."""
        if control_key(name) not in WRITABLE_CONTROLS:
            raise IxfieldWriteNotAllowed(
                f"Schreibzugriff auf '{name}' ist in dieser Integration gesperrt"
            )
        result = await self._graphql(
            CONTROL_MUTATION,
            {"data": {"deviceId": device_id, "name": name, "value": value}},
        )
        if not ((result.get("data") or {}).get("deviceControl") or {}).get("success"):
            raise IxfieldError(
                f"Befehl '{name}' wurde abgelehnt: {_error_text(result)}"
            )


def _has_data(result: dict[str, Any]) -> bool:
    return any(value is not None for value in (result.get("data") or {}).values())


def _is_unauthorized(result: dict[str, Any]) -> bool:
    return any(
        "UNAUTHORIZED" in str(error.get("message", "")).upper()
        for error in result.get("errors") or []
    )


def _error_text(result: dict[str, Any]) -> str:
    messages = [str(error.get("message")) for error in result.get("errors") or []]
    return "; ".join(messages) or "keine Daten"
