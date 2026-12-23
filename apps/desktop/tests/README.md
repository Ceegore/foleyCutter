# Desktop-Tests

Kurze Anleitung für die Desktop-Teststufen des Foley Sound Studio. Alle Befehle laufen aus dem Repository-Wurzelverzeichnis.

## Voraussetzungen

- Node.js und `npm` im `PATH`; Abhängigkeiten sind installiert (`node_modules/electron`, `playwright-core`).
- Gepinnte Werkzeuge laut `.local/tools.json` (mindestens `ffmpeg`). Der E2E-Test erzeugt seine Fixture selbst über dieses ffmpeg.
- Engine-Umgebung `.venv/Scripts/python.exe` für die Python-Suiten.
- Für den E2E-Lauf muss `apps/desktop/main/index.mjs` und `node_modules/electron/dist/electron.exe` vorhanden sein (im Quellmodus im Repo, im Installationsmodus unter dem Payload-Root).

## Node-Tests (ohne Renderer)

Bridge, Preload, Import-Pakete, Medien-Registry, RPC-Client und die reinen Rechenmodule des Renderers.

```powershell
npm run test:node
```

## Renderer-Typecheck und -Build (Teil der Desktop-Suite)

```powershell
npm run renderer:typecheck
npm run renderer:build
```

## App-Tests (echte Electron-App, echte Engine)

Vorher `npm run renderer:build`; die App lädt `apps/desktop/dist`. Ersetzt wird nur der Dateidialog.

```powershell
node --test apps/desktop/tests/journey.e2e.mjs
node --test apps/desktop/tests/product.e2e.mjs
node --test apps/desktop/tests/blackspots.e2e.mjs
node --test apps/desktop/tests/boot.e2e.mjs
node --test apps/desktop/tests/language.e2e.mjs
```

| Skript | Prüft |
|---|---|
| `journey.e2e.mjs` | Ein Nutzerweg mit bekannter Aufnahme: Import, Erkennung, Hören, Entscheiden, Nachschneiden, Umbenennen, Export. Vergleicht die exportierten WAV-Dateien Sample für Sample mit der Quelle, startet die App neu und spielt eine lange Stereoquelle. |
| `product.e2e.mjs` | Was der Nutzerweg nicht berührt: Video mit 44,1 kHz Stereo, mehrere Tonspuren, Hineinziehen, FLAC und native Rate, Warnungen, Vorschläge, Loops, Sammelaktionen, Aufträge und Präfix, ZIP-, Delta- und verwalteter Export, Wiederherstellung. |
| `blackspots.e2e.mjs` | Neustart, Referenzimport, Sperre bei zwei Instanzen, defekte Projekte, CSP, IPC-Grenzen, Bedienbarkeit der Dialoge. |
| `boot.e2e.mjs` | Fehler beim Start. |
| `language.e2e.mjs` | Sprache: ohne Vorgabe folgt der erste Start dem Betriebssystem, die Wahl in den Einstellungen gilt sofort und bleibt nach einem Neustart, `FOLEY_LANG` geht beidem vor. |
| `scale.e2e.mjs` | 100/500 Quellen; nur mit `FOLEY_LOAD_ID` und vorbereitetem Testprojekt, sonst übersprungen. |

`e2e_harness.mjs` enthält Start, Schrittprotokoll, Fixtures und WAV-Leser für die beiden ersten Skripte.

**Sprache.** Der Nutzerweg läuft zweimal, auf Englisch und auf Deutsch, und schaltet unterwegs einmal um; `FOLEY_E2E_LANG=de` oder `=en` beschränkt ihn auf eine Sprache. Die übrigen Skripte starten die App fest auf Deutsch (`FOLEY_LANG=de`), weil sie Elemente über deutsche Texte finden.

**Priorität.** Mit niedriger Prozesspriorität auf einem ausgelasteten Rechner brauchen Engine-Prozesse Minuten. Dann mit normaler Priorität starten: `cmd /c start "" /NORMAL /B /WAIT node --test …`. Werkzeuge wie Process Lasso (ProBalance) stufen rechnende Prozesse von sich aus herab; ist der Rechner dann voll ausgelastet, bekommt die Engine kaum Rechenzeit, und die App-Tests laufen in ihre Fristen. Das ist dann kein Befund über die App.

**Ton.** Die Tests starten Electron mit `--disable-audio-output`: Die Wiedergabe läuft echt durch das Medienelement, aber gegen eine Uhr statt gegen das Standardgerät. Ein ausgeschaltetes Funk-Headset nimmt sonst keine Daten ab und hält jede Wiedergabe an. `FOLEY_E2E_AUDIO=1` benutzt in `journey` und `product` das echte Gerät.

### Gegen eine installierte App

`FOLEY_E2E_INSTALLED` ist der Payload-Root der installierten App (der Ordner mit `apps/desktop/main/index.mjs` und `node_modules/electron/dist/electron.exe`). Gilt für `journey`, `product` und `scale`.

```powershell
$env:FOLEY_E2E_INSTALLED = 'C:\Pfad\zu\FoleySoundStudio-Dev'
node --test apps/desktop/tests/product.e2e.mjs
```

## Suiten über das Skript

```powershell
powershell -File scripts/test.ps1 -Suite desktop
powershell -File scripts/test.ps1 -Suite e2e
powershell -File scripts/test.ps1 -Suite all
```

`-Suite desktop` führt Typecheck, Build und die Tests von Bridge und Import aus; `-Suite e2e` den Produkt-E2E; `-Suite all` zusätzlich Engine-Tests und Toolchain-Prüfung.

## Artefakte

Jeder Lauf bekommt einen eigenen Ordner unter `.local/` (`journey-…`, `e2e-…`, `plan2-…`, `boot-…`) mit eigenem `--user-data-dir`. `FOLEY_E2E_RUN_BASE` legt `journey` und `product` auf ein anderes Laufwerk. Darin liegen für diese beiden:

- `shots/NN.png` – Bildschirm nach jedem Schritt, bei einem Fehler `NN-FEHLER.png`.
- `logs/steps.json` – Schritte mit Dauer, Ergebnis und gemessenen Werten.
- `logs/renderer-errors.json` – `pageerror` und `console.error`.
- `logs/failure-body.txt` – Seitentext beim Fehler.
