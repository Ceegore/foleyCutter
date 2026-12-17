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
- **Vollständiger Multi-Flow mit 53 Schritten** (Quellen/Aliase, Review, Revision, Loop, Folder-/ZIP-/Managed-Export, Batch, Request, Format-&-Render-Panel, Exportdialog-Varianten, Transport/Zurückstellen/Wellenformgesten, RightRail-Filter/Suche/Markieren/Warnungen/Bulk/Undo/Zeilenaktionen, BatchPanel-Profil/Quellen/Verlauf/Pause/Resume/Retry/Abschluss-Summary, RequestsPanel-Formate/Warnung/Commit/Fehler/Namenspräfix, RevisionTools-Formulare/Vorschlag-Liste/Verwerfen/Namensfehler, ImportPanel-Optionen/Drag/Dateiauswahl/ungültige Datei, Wiederherstellungsdialog, Projekt-Schließen, Neu-Rendern/Auswahl-Reset, Media-Fehler/Ende/Abort, Ablehnen, Zusatzvorschläge, Loop-Fehler/Backdrop, TextField, Projekt-Wiederöffnen, zweites frisches Projekt mit Naming-Lock-Negativtest): **89,93 % Lines (8100/9007), 72,78 % Branches (1473/2024), 93,52 % Functions (274/293)**; Exit 0, 0 Page-Errors.
- **B84 (Mittel) — Wheel-Listener war passiv und rief `preventDefault`.** Der E2E-Wellentest erzeugte zwei Browser-Konsolenfehler `Unable to preventDefault inside passive event listener invocation.`; Zoom/Pan per Mausrad war betroffen. Behoben durch nativen `wheel`-Listener mit `{passive:false}` in `Wave.tsx`; seither page-error-frei.
- Gezielte Panels: `ImportPanel` **596/677 Lines, 16/16 Functions**; `RevisionTools` **866/934 Lines, 25/25 Functions**; `FormatControls` 369/373 Lines, 26/26 Functions; `CenterView` 527/586, 32/32; `useMediaPlayer` 236/284, 13/13; `Wave` 512/524, 22/22; `LoopPanel` 535/559, 14/14; `Toasts` 25/25, 2/2; `SplashView` 107/123, 3/3; `Field` 81/81, 4/4; `ExportDialog` 510/709, 17/22; `RightRail` 990/1095, 27/30; `BatchPanel` 918/1019, 25/28; `RequestsPanel` 638/746, 15/20; `ActionRail` 5/5; `AppHeader` 3/3; `AppView` 4/4.
- **Beobachtung Naming-Lock (kein neuer Defekt):** Im frischen Projekt hat schon der erste gerenderte Kandidat ein veröffentlichtes Revision-Artefakt; `naming.preview` liefert `locked=true`, die UI deaktiviert „Anwenden“ und zeigt die Warnung (B22-Verhalten). Der Apply-Handler ist über den normalen UI-Pfad daher nur mit artefaktlosen Kandidaten erreichbar; das ist als offener Black-Spot für Plan 2 dokumentiert.
- Frühere 52-/50c-/50-/48c-/48b-/48-/47-/45-/44-/43-/42-/41-/40-/39-/37-/36-/14-/11-Schritt-Baselines: 89,75/72,42/93,52; 89,52/72,13/92,83; 89,47/71,95/91,81; 89,29/71,62/90,10; 89,02/71,24/88,74; 89,01/70,33/87,37; 88,45/70,08/84,64; 88,04/69,85/82,94; 87,55/69,68/80,20; 87,34/69,51/77,47; 86,50/68,60/75,77; 87,02/68,23/75,71; 83,99/68,08/69,18; 82,22/66,50/64,38; 81,25/64,45/61,30; 78,27/62,53/53,45; 58,62/56,20/32,98; 51,96/55,64/25,00.
- Die Branch-/Funktionsnenner des V8→Source-Map-Mappings sind noch nicht statisch validiert; unausgeführte Funktionen werden teils nicht in die Map aufgenommen (sichtbar an wechselnden Nennern zwischen Läufen). Vor einer 100-%-Bewertung ist eine statische Istanbul-Instrumentierung oder ein äquivalenter fester Nenner nötig. Das ist ein offener Messpunkt, keine Abnahme.
- Größte Lücken nach 53 Schritten: `ExportDialog` 510/709 (5 Functions offen), `RequestsPanel` 638/746 (5 offen), `BatchPanel` 918/1019 (3 offen), `RightRail` 990/1095 (3 offen).
