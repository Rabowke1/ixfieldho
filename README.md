# iXfield Pool für Home Assistant

Schlanke Home-Assistant-Integration für Poolsteuerungen, die über die
[iXfield-/iXsolve-Cloud](https://www.ixfield.com) laufen. Sie fragt die Cloud alle
60 Sekunden ab und braucht keine zusätzlichen Python-Pakete.

Inoffiziell: iXfield dokumentiert die Schnittstelle nicht öffentlich. Die Integration
nutzt dieselbe API wie die Web-App und kann nach Änderungen dort ausfallen.

## Entitäten

| Art | Entität | Schreibbar |
|---|---|---|
| Klima | Poolheizung: Ist-/Soll-Wassertemperatur, Modus (Heizen, Kühlen, Auto, Aus), Leistungsstufe (Silent, Normal, Boost) | ja |
| Schalter | Umwälzpumpe, Gegenstrom | ja |
| Licht | Beleuchtung (ein/aus) | ja |
| Zahl | Kühltemperatur | ja |
| Sensor | Wasser-, Rücklauf-, Außen-, Raumtemperatur | nein |
| Sensor | pH, pH-Sollwert, Redox, Redox-Sollwert, Salinität, Elektrolyse, Restmenge pH-Minus | nein |
| Sensor | Wärmepumpenleistung, Heizstatus, aktiver Zeitplan, Signalpegel, Internetverbindung | nein |
| Binärsensor | Verbindung, Störung (Meldungen als Attribut) | nein |

Entitäten erscheinen nur, wenn die Poolsteuerung den jeweiligen Wert liefert.

## Sicherheit

Die Integration kann ausschließlich diese sieben Steuerungen verändern:
Soll-Wassertemperatur, Heizmodus, Leistungsstufe, Kühltemperatur, Umwälzpumpe,
Gegenstrom und Beleuchtung. Die Liste steht als `WRITABLE_CONTROLS` in
`custom_components/ixfield_pool/api.py`; jeder andere Schreibversuch wird abgelehnt,
bevor eine Anfrage das Haus verlässt.

Nicht veränderbar sind damit insbesondere pH- und Redox-Sollwert, Dosierung,
Chlorausgabe, Elektroden-Offsets, Service-Abläufe (Kalibrierung, Boost, Rückspülung)
und der Expertenmodus. Die Sollwerte der Wasserchemie gibt es nur als Sensoren.

## Installation

1. Im Home Assistant Marketplace (HACS) dieses Repository als benutzerdefiniertes
   Repository vom Typ „Integration“ hinzufügen: `https://github.com/Rabowke1/ixfieldho`
2. „iXfield Pool“ herunterladen und Home Assistant neu starten.
3. **Einstellungen → Geräte & Dienste → Integration hinzufügen → iXfield Pool** und
   mit dem iXfield-Konto anmelden.

Der Pool wird automatisch gefunden. Falls nicht, im Feld „Geräte-URL“ die Adresse der
Geräteseite aus der Web-App eintragen (`https://www.ixfield.com/app/device/...`).

Konten mit Zwei-Faktor-Anmeldung werden nicht unterstützt.

## Entwicklung

```
pip install pytest-homeassistant-custom-component
pytest
```

`tools/probe.py` liest die Rohdaten eines Geräts aus und speichert sie in
`probe_output.json` (von Git ausgeschlossen). Damit lässt sich prüfen, welche Werte eine
andere Poolsteuerung liefert.
