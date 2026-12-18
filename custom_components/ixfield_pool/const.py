"""Konstanten der iXfield-Pool-Integration."""

from datetime import timedelta

DOMAIN = "ixfield_pool"

CONF_DEVICE_ID = "device_id"

SCAN_INTERVAL = timedelta(seconds=60)

# Nach einem Schaltbefehl meldet die Cloud den alten Zustand noch einige Sekunden.
# So lange gilt der gesendete Wert, damit die Anzeige nicht zurückspringt.
WRITE_HOLD_SECONDS = 20
