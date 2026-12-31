# Allen & Heath SQ für Home Assistant – v0.1.0

Eine lokale Custom Integration für SQ-5, entwickelt für die TCP/MIDI-Schnittstelle
der SQ-Firmware 1.6. Kein MQTT, kein externer Rechner, kein Add-on und keine
Anpassung von `configuration.yaml` nötig.

## Installation über Marketplace / HACS

[![Open in Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=szamola&repository=allen-heath-sq-ha&category=integration)

1. In Home Assistant den Marketplace (ab 2026.11) öffnen, ggf. GitHub verbinden.
   Bei älteren Versionen HACS öffnen.
2. **Add from link** / Custom repositories wählen und
   `https://github.com/szamola/allen-heath-sq-ha` als **Integration** hinzufügen.
3. **Allen & Heath SQ** installieren, ggf. Home Assistant neu starten.
4. Einstellungen → Geräte & Dienste → Integration hinzufügen → Allen & Heath SQ.

Neue veröffentlichte GitHub-Releases sind über die Update-Funktion des
Marketplace/HACS verfügbar. Bei Updates Home Assistant auf Aufforderung neu starten.

## Alternative: manuelle Installation (Home Assistant OS)

1. Erstelle ein aktuelles HA-Backup.
2. ZIP auf deinem Rechner entpacken.
3. Den Ordner `custom_components/allen_heath_sq` in den Konfigurationsordner
   von Home Assistant kopieren, in dem sich `configuration.yaml` befindet.
   Falls `custom_components` noch nicht existiert, diesen Ordner anlegen.
   Zum Kopieren eignet sich zum Beispiel die Samba-Share-App. Alternativ die
   Dateien über Studio Code Server oder einen anderen Dateimanager übertragen.
4. Überprüfe, dass `/config/custom_components/allen_heath_sq/manifest.json`
   existiert (in manchen Terminal-Apps heißt der Konfigurationsordner
   `/homeassistant` statt `/config`).
5. Home Assistant **neu starten**, nicht nur YAML neu laden.
6. Einstellungen → Geräte & Dienste → Integration hinzufügen → **Allen & Heath SQ**.
   Wenn der Eintrag nicht angezeigt wird, Browser aktualisieren und die
   Home-Assistant-Protokolle auf Ladefehler prüfen.

Unter HA-Safe-Mode werden Custom Integrations nicht geladen.

## Einrichtung

| Feld | Vorbelegung | Bedeutung |
|---|---|---|
| IP | selbst eingeben | Erreichbare Netzwerkadresse des SQ |
| Port | 51325 | SQ TCP MIDI |
| MIDI-Kanal | 1 | Mixer-MIDI-Kanal, nicht DAW-Kanal |
| NRPN Fader Law | linear | Muss exakt zur Einstellung am Pult passen |
| Inputs | 1, 2, 3, 4, 5, 6 | Eingangs-Kanalnummern (1–48) |
| Aux-Master | 1, 2 | Tatsächlich verwendete Aux-Nummern (1–12) |
| Matrix-Master | 1, 2 | Tatsächlich verwendete Matrix-Nummern (1–6, abhängig von Firmware und Mono-/Stereo-Konfiguration) |
| LR-Master | aktiviert | Hauptausgang |

**Aux 1/2 und Matrix 1/2 sind Platzhalter/Beispielwerte!** Bitte prüfe sie am
Pult. Eine physische Ausgangsbuchse oder eine Faderposition ist nicht dasselbe
wie die Aux- bzw. Matrix-Nummer. Normale Mixe werden hier als Aux-Master
interpretiert; falls es Gruppen sind, bitte nicht als Aux auswählen.

Kommagetrennte Listen dürfen geändert und Kategorien durch leere Listen
abgewählt werden. Die Auswahl ist über das Menü des Integrationseintrags
(Reconfigure/Neu konfigurieren) änderbar. Früher angelegte, danach abgewählte
Entitäten können als nicht mehr bereitgestellte Entitäten in der HA-Registry
verbleiben und dort entfernt werden.

Am SQ unter Utility → General → MIDI:

- MIDI Channel prüfen (Standard ist Kanal 1).
- NRPN Fader Law auf den dort eingestellten Wert abgleichen.
  Linear Taper wird empfohlen. Audio Taper wird ebenfalls unterstützt, aber die dB-Werte
  sind wegen der gröberen Kennlinie nur näherungsweise einstellbar.

Die erstmalige Verbindungsprüfung ist ein GET des Mute-Zustands von Input 1.
Beim Laden, Aktualisieren, Verbindungsabbruch und Wiederverbinden werden
**keine** vorhandenen Mute- oder Faderwerte überschrieben.

## Entitäten und Dashboard

Pro gewähltem Kanal entstehen zwei Entitäten:
* `switch`: Mute. **EIN = stumm**, AUS = offen. Home Assistant sendet den
  jeweiligen absoluten Wert und keinen blinden Toggle.
* `number`: Fader. Slider in dB von −90 bis +10 dB. **−90 steht hier für
  −∞ (Fader ganz unten)**. Das ist ein UI-Ersatzwert; das SQ erhält raw 0.
  Mute und Fader sind unabhängig voneinander.

Mit den Vorbelegungen entstehen 22 Entitäten (6 Inputs + LR + 2 Aux + 2 Matrix).
Alle gehören zum Gerät SQ-5. Die HA-Entitäts-IDs werden bei der Einrichtung
vergeben; sie lassen sich anschließend umbenennen. Die Entitäten kannst du
über eine normale Entitätenkarte direkt ins Dashboard aufnehmen, z.B. einzeln
nach den Namen „Input 1 Mute“ und „Input 1 Fader“ suchen.

Fader steuern für Inputs den Kanalpegel im LR-Mix und für LR/Aux/Matrix den
jeweiligen Ausgangsmaster, **keine Eingangsvorverstärkung, keine Sends vom LR
zur Matrix, kein Routing**. Mute steuert das SQ-Kanalmute (nicht nur den
LR-Send). Ausgänge können unabhängig voneinander bedient werden.

Die Integration verarbeitet MIDI-Feedback und liest zusätzlich die ausgewählten
Werte etwa alle fünf Sekunden nach (zzgl. Abfragezeit). Antworten auf echte
MIDI-Schreibbefehle werden zurückgelesen; die Entität benutzt die empfangenen
Daten und keine angenommenen Werte. Nicht bestätigte Parameter sind nicht
verfügbar; bei Verbindungsausfall werden alle betroffenen Zustände ungültig.
Verbindungen werden automatisch neu aufgebaut, ohne alte Aktionen zu
wiederholen.

## Erste Inbetriebnahme und Grenzen

* Die konkrete Live-Konfiguration der Matrix- und Aux-Busse ist hier nicht
  bekannt. Bitte zuerst ohne Veranstaltung testen und die Ausgangszuordnung
  mit ausgeschalteter oder leise eingestellter Anlage kontrollieren.
* Fader Law während des Betriebs nicht ändern, ohne auch die Integration
  entsprechend umzustellen. Die Schnittstelle hat hierfür keine verlässliche
  automatische Erkennung. Faderwerte sind aus der dokumentierten Kennlinie
  umgerechnet, nicht direkt dB-Werte des Geräts. Linear Taper verwendet die
  dokumentierten Referenzwerte; bei Audio Taper sind Abweichungen möglich.
* Das SQ-MIDI-TCP-Protokoll hat keine Authentifizierung: nur im vertrauenswürdigen
  lokalen Techniknetz betreiben, Port 51325 nicht ins Internet weiterleiten.
* Dies ist eine erste Testversion, keine offizielle Allen-&-Heath- oder HA-
  Integration und nicht im offiziellen Marketplace-Katalog gelistet; als Custom Repository installierbar. Mit Python 3.12
  kompiliert und mit sieben automatisierten Tests (u.a. simuliertes TCP-SQ,
  Kanaladressen, Fragmentierung, Lesen, Schreiben, Rückmeldung und Reconnect)
  geprüft. **Nicht gegen eine echte SQ-5-Hardware oder eine laufende HA-Core-
  Instanz getestet.**
* Szenen, EQ, Gains und Send-Steuerung sind in dieser Version bewusst nicht
  enthalten.

## Debugging / Rückbau

Wenn „Keine gültige Antwort“ erscheint, kontrolliere IP, Netzwerk, Port und
Mixer-MIDI-Kanal. Aus dem HA-Terminal lässt sich zusätzlich der Input-Fader abfragen (nur GET).
192.0.2.10 ist dabei lediglich ein Platzhalter für die IP des eigenen SQ:

```sh
(printf '\\xB0\\x63\\x40\\xB0\\x62\\x00\\xB0\\x60\\x7F'; sleep 2) | nc 192.0.2.10 51325 | xxd
```

Der Befehl gilt für MIDI-Kanal 1. Mit Strg+C beenden, falls nc offen bleibt.

Bei einem nicht verfügbaren einzelnen Aux/Matrix-Kanal: Nummer und Konfiguration
am Pult prüfen. Zur Fehlersuche kann in HA über das Menü des Integrationseintrags
die Debug-Protokollierung aktiviert werden.

Zum Rückbau zuerst die Integration unter Geräte & Dienste entfernen, dann den
Ordner `custom_components/allen_heath_sq` löschen und HA neu starten. Die
Mixer-Konfiguration wird dabei nicht verändert.

## Quellen

- Allen & Heath, SQ MIDI Protocol Firmware V1.6:
  https://support.allen-heath.com/hc/en-gb/articles/47793519540497-SQ-MIDI-Protocol-Firmware-V1-6
  (Referenztabellen: Mute Parameter Numbers, Level Parameter Numbers – Mix
  Sends, Example Linear Taper Level Values, Approximate Audio Taper Level Values).
- Home Assistant, Custom Integration Installation:
  https://contributors.home-assistant.io/marketplace/guides/integrations/
- Home Assistant, Number Entity:
  https://contributors.home-assistant.io/core/entities/number/

## Tests lokal ausführen

Im entpackten Projektordner: `python -m unittest discover -s tests -v`.
Die Tests benötigen keine weiteren Pakete und bilden nur das dokumentierte
MIDI-Protokoll und das TCP-Verhalten nach.
