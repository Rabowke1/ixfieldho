"""Gemeinsame Test-Vorbereitung."""

import copy
import json
import sys
from pathlib import Path

import pytest

FIXTURE = json.loads(
    (Path(__file__).parent / "fixtures" / "device.json").read_text(encoding="utf-8")
)


@pytest.fixture
def device_response() -> dict:
    """Antwort der Cloud auf die Geräteabfrage (bereinigte echte Daten)."""
    return copy.deepcopy(FIXTURE)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Erlaubt Home Assistant, die Integration aus diesem Repository zu laden."""


if sys.platform == "win32":
    # Unter Windows braucht die Ereignisschleife ein lokales Socket-Paar, das die
    # Netzwerksperre der Testbibliothek sonst verbietet. Die Cloud ist in allen
    # Tests ohnehin nachgebildet.
    import pytest_socket

    pytest_socket.disable_socket = lambda *args, **kwargs: None
