# Foley Sound Studio

Lokales Windows-Werkzeug zur Aufbereitung von Foley-Aufnahmen aus Video- und Audiodateien.
Alles bleibt auf dem Rechner. Es gibt keine Cloud, keine Konten, keinen Netzwerkzugriff und
keine Telemetrie.

![Editor mit Wellenform und gerenderter Variante](docs/screenshots/03-render.png)

## Start

Die Anwendung liegt neben diesem Repo unter `../Foley Sound Studio`.
Zum Starten `../Foley Sound Studio/Start-Foley.cmd` per Doppelklick ausführen.
Die Oberfläche startet ohne Netzwerk und ohne Anmeldung.

## Was das Werkzeug kann

- Projekt anlegen oder öffnen, Dateien und ganze Ordner per Schaltfläche oder Drag-and-Drop importieren.
- Video- und Audiodateien nach PCM umwandeln und daraus Varianten erzeugen.
- Mehrere Quellen als Stapel abarbeiten, pausieren, fortsetzen, abbrechen und wiederholen.
- Varianten anhören, einzeln oder als Sequenz und in Schleife.
- Varianten annehmen, ablehnen oder zurückstellen, einzeln oder gesammelt.
- Ausschnitt im Editor zuschneiden, neu rendern und als neue Variante speichern.
- Loop-Variante mit Crossfade erzeugen.
- Annahmewarnungen einzeln bestätigen.
- Export in einen Ordner als Vorschau zeigen, bestätigen und verifizieren.

## Prüfung zuerst

Vor dem Annehmen zeigt die Liste offene Warnungen. Jede Warnung wird einzeln über ihr
Kästchen bestätigt. Danach ist die Schaltfläche **Annehmen** frei.
Vor dem Schreiben zeigt der Export eine Vorschau mit Dateien und Hash. Erst
**Export bestätigen** schreibt. Ohne gültige Vorschau findet kein Export statt.
Das Anhören allein genügt nicht. Die Annahme ist deine eigene Erklärung.

## Varianten testen

Der Produkt-E2E-Test prüft den Kernpfad mit echter Wiedergabe und Export.
```powershell
node --test apps/desktop/tests/product.e2e.mjs
```
Optional gegen die installierte App:
```powershell
$env:FOLEY_E2E_INSTALLED = "C:\Pfad\zur\Foley Sound Studio"
node --test apps/desktop/tests/product.e2e.mjs
```
Er erzeugt auf dieser Maschine eine synthetische Rauschdatei, die als Probelauf dient.
Sie liegt unter
`.local/e2e-2026-12-15T11-33-46-514Z-48a20cbe/input/Geräusche/Unterordner/foley-noise.mkv`.
Diese Datei ist nur ein Testartefakt dieser Maschine und kein Teil des Pakets.

## Stand

Getestet auf Windows 11 Pro x64 Build 26200 am 2026-12-15, Laufzeit-Commit
`f07c5d388131647984a6935f54d892a72d903959`.
Das Verzeichnis `out/Studio-Windows-x64-r2` ist ein privates Paket. Die Prüfsumme von
`out/Studio-Windows-x64-r2/manifest.json` ist
`ceaa008311d56a531b4edec8ecd77228ff7d2715a6e5ad9d937c0d655ba52549` (SHA-256).
Es gibt keine Verteilung und keine extern freigegebenen Funktionen. Andere Systeme sind nicht getestet.

## Grenzen

- Automatische Erkennung ist ein Vorschlag und keine kalibrierte Qualitätsmessung.
- Keine automatische Freigabe und kein Export ohne Vorschau.
- KI-Quellentrennung ist abgeschaltet, es gibt kein Modell.
- Keine Cloud, keine Zusammenarbeit, keine Telemetrie.

## Weitere Dokumente

- `docs/USER_GUIDE.md` Bedienung von Import bis Export.
- `docs/BUILD.md` Werkzeuge, Offline-Installation, Paketbau.
- `docs/STATUS.md` aktueller Arbeitsstand.
- `docs/decisions.md` Architekturentscheidungen.
- `third_party/inventory.json` Bestandsliste der Drittanbieter, keine Freigabe.
