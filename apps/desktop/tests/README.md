# Desktop-Tests

Kurze Anleitung für die Desktop-Teststufen des Foley Sound Studio. Alle Befehle laufen aus dem Repository-Wurzelverzeichnis (`r:`).

## Voraussetzungen

- Node.js und `npm` im `PATH`; Abhängigkeiten sind installiert (`node_modules/electron`, `playwright-core`).
- Gepinnte Werkzeuge laut `.local/tools.json` (mindestens `ffmpeg`). Der E2E-Test erzeugt seine Fixture selbst über dieses ffmpeg.
- Engine-Umgebung `.venv/Scripts/python.exe` für die Python-Suiten.
- Für den E2E-Lauf muss `apps/desktop/main/index.mjs` und `node_modules/electron/dist/electron.exe` vorhanden sein (im Quellmodus im Repo, im Installationsmodus unter dem Payload-Root).

## Bridge-Tests (ohne Renderer)

Prüft die Desktop-Bridge real in Node gegen einen Fake-Client, eine Fake-Registry bzw. die echte Medien-Registry, einen Fake-Dialog und ein Schema-Gate. Abgedeckt sind Methoden-Gating, Schema-Prüfung, Token-Wiederverwendung/-Widerruf und die Medien-URL-Regeln.

```powershell
node --test apps/desktop/tests/bridge.test.mjs
```

## Renderer-Typecheck und -Build (Teil der Desktop-Suite)

```powershell
npm run renderer:typecheck
npm run renderer:build
```

## End-to-End-Verifikation im Quellmodus

Startet die echte Electron-App mit echtem Renderer und echtem Controller, importiert eine synthetische Noise-Foley-MKV, rendert, spielt ab und exportiert. Dialoge werden ausschließlich im Testmain ersetzt; keine Produktmodifikation.

```powershell
node apps/desktop/tests/product.e2e.mjs
```

## End-to-End-Verifikation gegen eine installierte App

Wenn `FOLEY_E2E_INSTALLED` gesetzt ist, werden die installierte Electron-Instanz, das installierte `.local/tools.json` und der installierte Arbeitsordner als `cwd` verwendet. Der Wert ist der Payload-Root der installierten App (der Ordner, der `apps/desktop/main/index.mjs` und `node_modules/electron/dist/electron.exe` enthält).

```powershell
$env:FOLEY_E2E_INSTALLED = 'C:\Pfad\zu\FoleySoundStudio-Dev'
node apps/desktop/tests/product.e2e.mjs
```

Die Testartefakte bleiben in beiden Modi immer unter `REPO/.local`.

## Suiten über das Skript

```powershell
powershell -File scripts/test.ps1 -Suite desktop
powershell -File scripts/test.ps1 -Suite e2e
powershell -File scripts/test.ps1 -Suite all
```

`-Suite desktop` führt Typecheck, Build und Bridge-Tests aus; `-Suite e2e` den Produkt-E2E; `-Suite all` zusätzlich Engine-Tests und Toolchain-Prüfung.

## Isolation

Jeder E2E-Lauf erzeugt einen eindeutigen Arbeitsordner `REPO/.local/e2e-<stamp>-<uuid>` und startet Electron mit eigenem `--user-data-dir` unter diesem Ordner, dazu `--disable-gpu`. Zusätzlich gesetzte Umgebungsvariablen: `FOLEY_E2E=1`, `FOLEY_E2E_RUN_DIR=<runRoot>`, `FOLEY_E2E_NO_TELEMETRY=1`. Es werden keine Netzwerkdienste verwendet; Telemetrie ist abgeschaltet.

## Ausgaben und Artefakte

Unter dem jeweiligen `runRoot` entstehen:

- `shots/` – Screenshots je Schritt sowie `99-failure.png` bei Fehlschlag.
- `logs/steps.json` – Protokoll der absolvierten Schritte.
- `logs/pageerrors.json` – gesammelte Renderer-Fehler (`pageerror`/`console.error`).
- `logs/failure-body.txt` – gekürzter Seitentext bei Fehlschlag.

Der Test schreibt Fortschritt und Artefaktpfade nach `stderr`. Die Laufzeit hängt vom gepinnten ffmpeg und der Maschine ab; konkrete Ergebnisse werden hier bewusst nicht dokumentiert – maßgeblich ist der jeweilige Lauf.
