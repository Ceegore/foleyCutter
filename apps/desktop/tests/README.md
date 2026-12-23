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
| `language.e2e.mjs` | Sprache: ohne Vorgabe folgt der erste Start dem Betriebssystem, die Wahl in den Einstellungen gilt sofort und bleibt nach einem Neustart, `FOLEY_LANG` geht beidem vor. Die Einstellungen zeigen das benutzte FFmpeg; im Checkout ist es nicht änderbar. |
| `scale.e2e.mjs` | 100/500 Quellen; nur mit `FOLEY_LOAD_ID` und vorbereitetem Testprojekt, sonst übersprungen. |
| `installed.e2e.mjs` | Die mit dem Setup installierte Anwendung; nur mit `FOLEY_E2E_EXE`, sonst übersprungen. Erster Start trägt FFmpeg von selbst ein, der zweite liest kein Werkzeug erneut, der Installationsordner bleibt unverändert; ohne FFmpeg erscheint der Hinweis in beiden Sprachen, **Beenden** hinterlässt nichts. Einstellungen: benutztes FFmpeg, **Ändern …** mit falschem Ordner, abgebrochener Auswahl und einem anderen FFmpeg, das nach dem Neustart gilt. |

`e2e_harness.mjs` enthält Start, Schrittprotokoll, Fixtures und WAV-Leser für die beiden ersten Skripte.

**Sprache.** Der Nutzerweg läuft zweimal, auf Englisch und auf Deutsch, und schaltet unterwegs einmal um; `FOLEY_E2E_LANG=de` oder `=en` beschränkt ihn auf eine Sprache. Die übrigen Skripte starten die App fest auf Deutsch (`FOLEY_LANG=de`), weil sie Elemente über deutsche Texte finden.

**Priorität.** Mit niedriger Prozesspriorität auf einem ausgelasteten Rechner brauchen Engine-Prozesse Minuten. Dann mit normaler Priorität starten: `cmd /c start "" /NORMAL /B /WAIT node --test …`. Werkzeuge wie Process Lasso (ProBalance) stufen rechnende Prozesse von sich aus herab; ist der Rechner dann voll ausgelastet, bekommt die Engine kaum Rechenzeit, und die App-Tests laufen in ihre Fristen. Das ist dann kein Befund über die App.

**Ton.** Die Tests starten Electron mit `--disable-audio-output`: Die Wiedergabe läuft echt durch das Medienelement, aber gegen eine Uhr statt gegen das Standardgerät. Ein ausgeschaltetes Funk-Headset nimmt sonst keine Daten ab und hält jede Wiedergabe an. `FOLEY_E2E_AUDIO=1` benutzt in `journey` und `product` das echte Gerät.

### Gegen die installierte Anwendung (Setup-.exe)

`FOLEY_E2E_EXE` nennt die installierte `Foley Sound Studio.exe`. Dann startet der Nutzerweg diese Anwendung statt des Checkouts: mit ihrem eigenen Python und dem FFmpeg, das sie selbst findet. Die Werkzeuge zum Nachmessen (ffprobe) kommen weiter aus dem Checkout.

```powershell
$env:FOLEY_E2E_EXE = 'D:\Pfad\zur\Installation\Foley Sound Studio.exe'
node --test apps/desktop/tests/installed.e2e.mjs
node --test apps/desktop/tests/journey.e2e.mjs
```

Der Hinweis „FFmpeg wird benötigt“ ist ein Dialog des Betriebssystems und liegt außerhalb der Seitenautomatisierung; `installed.e2e.mjs` liest und bedient ihn über die Windows-Bedienungshilfen (UI Automation, per PowerShell). Der Ablauf dahinter (Suchen, Ordner wählen, abgelehnte Dateien, geändertes FFmpeg) ist in `tools_setup.test.mjs` mit nachgestellten Dialogen geprüft; die Ordnerauswahl selbst bedient kein Test.

Nach **Beenden** prüft der Test zweierlei getrennt: Der Dialog verschwindet und kein Fenster folgt (innerhalb von 60 s), und der Windows-Prozess endet mit Code 0 (innerhalb von 240 s). Die zweite Frist ist lang, weil Electron für seinen Abbau auf einem ausgelasteten Rechner bis zu einer Minute brauchte, ohne Fenster und ohne offene Handles; eine Electron-Anwendung ganz ohne Code dieses Projekts verhielt sich im Kontrollversuch genauso.

### Gegen ein portables Paket (älterer Packager)

`FOLEY_E2E_INSTALLED` ist der Payload-Root eines mit `scripts/package.py` gebauten Pakets (der Ordner mit `apps/desktop/main/index.mjs` und `node_modules/electron/dist/electron.exe`). Gilt für `journey`, `product` und `scale`.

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
