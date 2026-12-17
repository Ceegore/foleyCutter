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
- **Vollständiger Multi-Flow mit 37 Schritten** (Quellen/Aliase, Review, Revision, Loop, Export, Batch, Request, Format-&-Render-Panel): **81,25 % Lines (7315/9003), 64,45 % Branches (1010/1567), 61,30 % Functions (179/292)**; Exit 0, 0 Page-Errors.
- FormatControls nach dem gezielten Panel-Durchlauf: **369/373 Lines, 81/86 Branches, 26/26 Functions**.
- Frühere 36-/14-/11-Schritt-Baselines: 78,27/62,53/53,45; 58,62/56,20/32,98; 51,96/55,64/25,00.
- Die Branch-/Funktionsnenner des V8→Source-Map-Mappings sind noch nicht statisch validiert; unausgeführte Funktionen werden teils nicht in die Map aufgenommen. Vor einer 100-%-Bewertung ist eine statische Istanbul-Instrumentierung oder ein äquivalenter fester Nenner nötig. Das ist ein offener Messpunkt, keine Abnahme.
- Größte Lücken nach dem 37-Schritt-Lauf: `ExportDialog.tsx` (420/709 Lines, 7/22 Functions), `CenterView.tsx` (495/586, 19/32), `RightRail.tsx` (775/1095, 14/29), `RevisionTools.tsx` (809/934, 15/25), `RequestsPanel.tsx` (562/746, 10/20), `Wave.tsx` (382/520, 14/22), `useMediaPlayer.ts` (202/284, 10/13), `BatchPanel.tsx` (882/1019, 12/28), `ImportPanel.tsx` (524/677, 7/16), `AppHeader.tsx` (46/60, 1/3).
