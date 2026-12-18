"""Liest die Live-Daten eines iXfield-Geräts aus und speichert sie als JSON.

Nur Standardbibliothek, keine Installation nötig. Aufruf:

    python tools/probe.py <Geräte-ID oder Geräte-URL>

E-Mail und Passwort werden abgefragt (oder aus IXFIELD_EMAIL / IXFIELD_PASSWORD
gelesen) und nirgends gespeichert. Adresse und Kontaktdaten werden nicht abgefragt.
"""

from __future__ import annotations

import base64
import datetime
import getpass
import hashlib
import hmac
import json
import os
import sys
import urllib.error
import urllib.request

COGNITO_URL = "https://cognito-idp.eu-central-1.amazonaws.com/"
CLIENT_ID = "5489vt8bvntn3v95tdt2nngq0r"
POOL_NAME = "jCOzBXuR0"  # User-Pool eu-central-1_jCOzBXuR0
API_URL = "https://api.ixfield.com/"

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


def _pad_hex(value: int | str) -> str:
    h = value if isinstance(value, str) else f"{value:x}"
    if len(h) % 2:
        return "0" + h
    if h[0] in "89ABCDEFabcdef":
        return "00" + h
    return h


def _hex_hash(hex_string: str) -> str:
    return hashlib.sha256(bytes.fromhex(hex_string)).hexdigest()


K = int(_hex_hash("00" + N_HEX + "02"), 16)


def _cognito(target: str, body: dict) -> dict:
    req = urllib.request.Request(
        COGNITO_URL,
        json.dumps(body).encode(),
        {
            "Content-Type": "application/x-amz-json-1.1",
            "X-Amz-Target": f"AWSCognitoIdentityProviderService.{target}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as err:
        detail = json.loads(err.read() or b"{}")
        sys.exit(f"Anmeldung fehlgeschlagen: {detail.get('__type')}: {detail.get('message')}")


def login(email: str, password: str) -> str:
    """Cognito-SRP-Anmeldung, liefert das Access-Token."""
    a = int.from_bytes(os.urandom(128), "big") % N
    big_a = pow(G, a, N)
    challenge = _cognito(
        "InitiateAuth",
        {
            "AuthFlow": "USER_SRP_AUTH",
            "ClientId": CLIENT_ID,
            "AuthParameters": {"USERNAME": email, "SRP_A": f"{big_a:x}"},
        },
    )
    if challenge.get("ChallengeName") != "PASSWORD_VERIFIER":
        sys.exit(f"Unerwartete Anmelde-Rückfrage: {challenge.get('ChallengeName')}")
    params = challenge["ChallengeParameters"]
    user_id = params["USER_ID_FOR_SRP"]
    big_b = int(params["SRP_B"], 16)
    if big_b % N == 0:
        sys.exit("Ungültige Server-Antwort (SRP_B)")

    u = int(_hex_hash(_pad_hex(big_a) + _pad_hex(big_b)), 16)
    user_hash = hashlib.sha256(f"{POOL_NAME}{user_id}:{password}".encode()).hexdigest()
    x = int(_hex_hash(_pad_hex(params["SALT"]) + user_hash), 16)
    s = pow(big_b - K * pow(G, x, N), a + u * x, N)
    prk = hmac.new(bytes.fromhex(_pad_hex(u)), bytes.fromhex(_pad_hex(s)), hashlib.sha256).digest()
    key = hmac.new(prk, b"Caldera Derived Key\x01", hashlib.sha256).digest()[:16]

    now = datetime.datetime.now(datetime.timezone.utc)
    days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    timestamp = f"{days[now.weekday()]} {months[now.month - 1]} {now.day} {now:%H:%M:%S} UTC {now.year}"
    message = (
        POOL_NAME.encode()
        + user_id.encode()
        + base64.b64decode(params["SECRET_BLOCK"])
        + timestamp.encode()
    )
    signature = base64.b64encode(hmac.new(key, message, hashlib.sha256).digest()).decode()

    result = _cognito(
        "RespondToAuthChallenge",
        {
            "ChallengeName": "PASSWORD_VERIFIER",
            "ClientId": CLIENT_ID,
            "ChallengeResponses": {
                "USERNAME": params.get("USERNAME", email),
                "TIMESTAMP": timestamp,
                "PASSWORD_CLAIM_SECRET_BLOCK": params["SECRET_BLOCK"],
                "PASSWORD_CLAIM_SIGNATURE": signature,
            },
        },
    )
    if "AuthenticationResult" not in result:
        sys.exit(f"Zusätzliche Anmelde-Stufe nötig: {result.get('ChallengeName')}")
    return result["AuthenticationResult"]["AccessToken"]


def graphql(token: str, query: str, variables: dict) -> dict:
    req = urllib.request.Request(
        API_URL,
        json.dumps({"query": query, "variables": variables}).encode(),
        {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "ixfield-probe/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as err:
        return {"http_error": err.code, "body": err.read().decode(errors="replace")}


CONTROL = (
    "type name label description icon value desiredValue options statusLabel statusIcon "
    "showDesired settable buttonText buttonIcon validFor forbiddenByUser forbiddenByTechnology "
    "setEligibility"
)
TAB_ITEM = "name label type value unit formattedValue options canSetInTab"

QUERIES = {
    "device": """query ($id: ID!, $lang: String!) { device(deviceId: $id) {
        id name customName type controller operatingMode inOperationSince controlsEnabled
        connectionStatus connectionStatusChangedTime isControlsOverrideEnabled controlOverrideStart
        needPropagateDeviceData isConfigurationJobInProgress dataPropagationFailed
        thingType { name businessName thingTypeFamily { name } }
        eligibilities
        eventDetectionPoints { name(lang: $lang) eventCodes { name level description(lang: $lang) timestamp } }
    } }""",
    "live": f"""query ($id: ID!, $lang: String!) {{ device(deviceId: $id) {{ liveDeviceData {{
        runningServiceSequence {{ name }}
        operatingValues(lang: $lang) {{ {CONTROL} }}
        controls(lang: $lang) {{ {CONTROL} }}
        serviceSequences(lang: $lang) {{ {CONTROL} }}
        tabs(lang: $lang) {{ label type items {{
            ... on Tab {{ label type items {{ ... on TabItem {{ {TAB_ITEM} }} }} }}
            ... on TabItem {{ {TAB_ITEM} }}
        }} }}
    }} }} }}""",
    "expertMode": f"""query ($id: ID!, $lang: String!) {{ device(deviceId: $id) {{ liveDeviceData {{
        expertMode(lang: $lang) {{ {CONTROL} }}
    }} }} }}""",
    "parameters": "query ($id: ID!) { device(deviceId: $id) { liveDeviceData { parameters } } }",
    "operationCounters": """query ($id: ID!) { device(deviceId: $id) { operationCounters(lang: de) {
        equipmentId equipmentType(lang: de) timeCounter startCounter volumeCounter cycleStart dataKey
    } } }""",
    "timeSchedule": """query ($id: ID!) { device(deviceId: $id) {
        activeTimeSchedule { id name } timeScheduleConfig(lang: de)
    } }""",
}


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    device_id = sys.argv[1].strip().rstrip("/").rsplit("/", 1)[-1]
    email = os.environ.get("IXFIELD_EMAIL") or input("iXfield E-Mail: ").strip()
    password = os.environ.get("IXFIELD_PASSWORD") or getpass.getpass("iXfield Passwort: ")

    token = login(email, password)
    print("Anmeldung erfolgreich, lese Gerätedaten ...")

    # Jede Abfrage einzeln, damit eine fehlende Berechtigung nicht alles verhindert.
    out = {
        "fetched_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "device_id": device_id,
    }
    for name, query in QUERIES.items():
        out[name] = graphql(token, query, {"id": device_id, "lang": "de"})
        errors = out[name].get("errors") or out[name].get("http_error")
        print(f"  {name}: {'FEHLER ' + json.dumps(errors)[:200] if errors else 'ok'}")

    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "probe_output.json")
    path = os.path.normpath(path)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2, ensure_ascii=False)
    print(f"Gespeichert: {path}")


if __name__ == "__main__":
    main()
