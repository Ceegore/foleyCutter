# Renderer-Coverage (V8 → Source Maps, 17.12.2026)

## Werkzeuge

- Electron-E2E: `playwright-core` (`page.coverage.startJSCoverage` / `stopJSCoverage`), optional über `FOLEY_E2E_COVERAGE=1`.
- Konvertierung: `v8-to-istanbul` + `istanbul-lib-coverage`, QA-lokal unter `.local/qa/node-lib` installiert (nicht in den Produktabhängigkeiten):
  `npm install --prefix .local/qa/node-lib --no-save --no-package-lock v8-to-istanbul istanbul-lib-coverage istanbul-lib-report istanbul-reports`
- Build: `npx vite build --config apps/desktop/vite.config.ts --sourcemap --minify false`
- Mapping: `node scripts/qa/renderer_coverage.mjs <v8-coverage.json> <outDir> apps/desktop/dist`

## Ablauf

1. Coverage-Build des Renderers herstellen (unminifiziert, mit Sourcemaps).
2. E2E mit `FOLEY_E2E_COVERAGE=1` starten; die erhobene Coverage liegt unter `<run>/logs/v8-coverage.json`.
3. Mapping-Skript ausführen; Ausgabe unter `outDir` (`coverage-final.json`, `summary.txt`).

## Baseline und Umgebungsblocker

- **Standard-E2E blockiert in dieser Umgebung am Wiedergabefortschritt** (15 s Timeout, `currentTime` bleibt 0, `paused=false`, keine Page-Errors). Das tritt mit der aktuellen Quelle und mit dem unveränderten B83-Installationsbuild (`Studio-Test-20261217-063231`) identisch auf. Zusätzlich getestet: `--autoplay-policy=no-user-gesture-required` und `--mute-audio` ändern nichts. Das ist ein Audio-/Umgebungsblocker, kein durch die aktuelle Quelle eingeführter Regressionsbefund.
- Für reine Coverage-Läufe überspringt `FOLEY_E2E_SKIP_AUDIO=1` (Alias: `FOLEY_E2E_SKIP_INITIAL_PLAYBACK=1`) alle audioabhängigen Erwartungen; UI-Klicks und der übrige Ablauf laufen weiter. Das belegt **keine** echte Wiedergabe.
- **Vollständiger Multi-Flow mit 47 Schritten** (Quellen/Aliase, Review, Revision, Loop, Folder-/ZIP-/Managed-Export, Batch, Request, Format-&-Render-Panel, Exportdialog-Varianten, Transport/Zurückstellen/Wellenformgesten, RightRail-Filter/Suche/Markieren/Warnungen/Bulk/Undo, BatchPanel-Profil/Quellen/Verlauf, RequestsPanel-Formate/Warnung/Commit/Fehler/Namenspräfix, RevisionTools-Formulare/Vorschlag-Liste, ImportPanel-Optionen/Drag/Dateiauswahl, Wiederherstellungsdialog, Projekt-Schließen): **88,45 % Lines (7967/9007), 70,08 % Branches (1342/1915), 84,64 % Functions (248/293)**; Exit 0, 0 Page-Errors.
- **B84 (Mittel) — Wheel-Listener war passiv und rief `preventDefault`.** Der E2E-Wellentest erzeugte zwei Browser-Konsolenfehler `Unable to preventDefault inside passive event listener invocation.`; Zoom/Pan per Mausrad war betroffen. Behoben durch nativen `wheel`-Listener mit `{passive:false}` in `Wave.tsx`; seither page-error-frei.
- Gezielte Panels: `FormatControls` 369/373 Lines, 26/26 Functions; `ExportDialog` 507/709, 16/22; `CenterView` 523/586, 29/32; `Wave` 506/524, 19/22; `RightRail` 981/1095, 25/30; `BatchPanel` 913/1019, 21/28; `RequestsPanel` 638/746, 15/20; `RevisionTools` 830/934, 22/25; `ImportPanel` 568/677, 15/16; `ActionRail` 57/57 Lines, 5/5 Functions; `AppHeader` 55/60 Lines, 3/3 Functions; `AppView` 4/4 Functions.
- Frühere 45-/44-/43-/42-/41-/40-/39-/37-/36-/14-/11-Schritt-Baselines: 88,04/69,85/82,94; 87,55/69,68/80,20; 87,34/69,51/77,47; 86,50/68,60/75,77; 87,02/68,23/75,71; 83,99/68,08/69,18; 82,22/66,50/64,38; 81,25/64,45/61,30; 78,27/62,53/53,45; 58,62/56,20/32,98; 51,96/55,64/25,00.
- Die Branch-/Funktionsnenner des V8→Source-Map-Mappings sind noch nicht statisch validiert; unausgeführte Funktionen werden teils nicht in die Map aufgenommen (sichtbar an wechselnden Nennern zwischen Läufen). Vor einer 100-%-Bewertung ist eine statische Istanbul-Instrumentierung oder ein äquivalenter fester Nenner nötig. Das ist ein offener Messpunkt, keine Abnahme.
- Größte Lücken nach dem 47-Schritt-Lauf: `ExportDialog` 507/709 (6 Functions offen), `BatchPanel` 913/1019 (7 offen), `RequestsPanel` 638/746 (5 offen), `ImportPanel` 568/677 (1 offen), `RevisionTools` 830/934 (3 offen), `RightRail` 981/1095 (5 offen), `useMediaPlayer` 215/284, `CenterView` 523/586, `AppHeader` 55/60.
