# Renderer-Coverage (V8 → Source Maps, 17.12.2026)

## Werkzeuge

- Electron-E2E: `playwright-core` (`page.coverage.startJSCoverage` / `stopJSCoverage`), optional über `FOLEY_E2E_COVERAGE=1`.
- Konvertierung: `v8-to-istanbul` + `istanbul-lib-coverage`, QA-lokal unter `.local/qa/node-lib` installiert (nicht in den Produktabhängigkeiten):
  `npm install --prefix .local/qa/node-lib --no-save --no-package-lock v8-to-istanbul istanbul-lib-coverage istanbul-lib-report istanbul-reports`
- Build: `npx vite build --config apps/desktop/vite.config.ts --sourcemap --minify false`
- Mapping: `node scripts/qa/renderer_coverage.mjs <v8-coverage.json> <outDir> apps/desktop/dist`
- Nur Testharness: Die E2E wrappt den `studio:call`-IPC-Handler im Main-Prozess und erlaubt gezielte, einmalige bzw. persistente Faults (`error`, `transform` mit `total`/`unlock`, `response`). Dialog-Queue kann Abbruch simulieren. Der Produktcode bleibt unverändert; Faults werden nach der jeweiligen Phase geleert.

## Ablauf

1. Coverage-Build des Renderers herstellen (unminifiziert, mit Sourcemaps).
2. E2E mit `FOLEY_E2E_COVERAGE=1` starten; die erhobene Coverage liegt unter `<run>/logs/v8-coverage.json`.
3. Mapping-Skript ausführen; Ausgabe unter `outDir` (`coverage-final.json`, `summary.txt`).

## Baseline und Umgebungsblocker

- **Standard-E2E blockiert in dieser Umgebung am Wiedergabefortschritt** (15 s Timeout, `currentTime` bleibt 0, `paused=false`, keine Page-Errors). Das tritt mit der aktuellen Quelle und mit dem unveränderten B83-Installationsbuild (`Studio-Test-20261217-063231`) identisch auf. Zusätzlich getestet: `--autoplay-policy=no-user-gesture-required` und `--mute-audio` ändern nichts. Das ist ein Audio-/Umgebungsblocker, kein durch die aktuelle Quelle eingeführter Regressionsbefund.
- Für reine Coverage-Läufe überspringt `FOLEY_E2E_SKIP_AUDIO=1` (Alias: `FOLEY_E2E_SKIP_INITIAL_PLAYBACK=1`) alle audioabhängigen Erwartungen; UI-Klicks und der übrige Ablauf laufen weiter. Das belegt **keine** echte Wiedergabe.
- **Vollständiger Multi-Flow mit 86 Schritten**: **Functions 100,00 % (291/291)**, **Lines 94,24 % (8475/8993)**, **Branches 76,76 % (1704/2220)**; Exit 0, 0 Page-Errors, Laufzeit ca. 225 s. Zusätzlich in dieser Runde: Mock-Importvorschau mit 61 Einträgen, Duplikatwarnung und unbekannten Fehlercodes; Direkt-Commit ohne Preflight; synthetischer Drop-Fehler.
- **B84 (Mittel) — Wheel-Listener war passiv und rief `preventDefault`.** Der E2E-Wellentest erzeugte zwei Browser-Konsolenfehler `Unable to preventDefault inside passive event listener invocation.`; Zoom/Pan per Mausrad war betroffen. Behoben durch nativen `wheel`-Listener mit `{passive:false}` in `Wave.tsx`; seither page-error-frei.
- **Toter Code entfernt:** `RpcError` wurde nirgends instanziiert; die `instanceof RpcError`-Zweige waren unerreichbar. Klasse und Zweige entfernt; Fehlertexte bleiben über `Error.message` identisch. Node 163/163 und `tsc --noEmit` grün.
- Gezielte Panels: `ImportPanel` **643/677 Lines, 16/16 Functions**; `ExportDialog` 657/709, 22/22; `RightRail` 1018/1094, 30/30; `BatchPanel` 967/1019, 28/28; `AppHeader` 60/60, 3/3; `SplashView` 120/123, 3/3; `RequestsPanel` 709/745, 20/20; `CenterView` 541/586, 32/32; `RevisionTools` 866/934, 25/25; `LoopPanel` 537/558, 14/14; `useMediaPlayer` 236/284, 13/13; `Wave` 512/524, 22/22; `Field` 81/81, 4/4; `Toasts` 25/25, 2/2; `FormatControls` 369/373, 26/26; `ActionRail` 5/5; `AppView` 47/54, 4/4; `StudioStore` 449/478, 6/6; `studio-api` 90/90, 1/1.
- **Kompakter Lückenbericht:** [renderer-uncovered-full86.txt](renderer-uncovered-full86.txt). Stand Run 86: **518 offene Statement-Lines, 516 offene Branches** (Quellcode ohne Vendor-Dateien). Schwerpunkte: `RightRail` 76/76, `RevisionTools` 68/72, `ExportDialog` 52/46, `BatchPanel` 52/62, `useMediaPlayer` 48/16, `CenterView` 45/42, `RequestsPanel` 36/25, `ImportPanel` 34/42, `StudioStore` 29/34.
- **Messvarianz:** Die V8→Sourcemap-Nenner unterscheiden sich zwischen Läufen (Function-Nenner 290/291; einzelne Dateien wechseln zwischen `B 0/0` und `B n/n`). 100 % Functions ist daher ein Lauf-Messwert auf dem erfassten Set, keine statische Autoritätszusage. Statische Istanbul-Instrumentierung bleibt offener Messpunkt.
- **Naming-Lock:** Im frischen Projekt hat schon der erste gerenderte Kandidat ein veröffentlichtes Revision-Artefakt; `naming.preview` liefert `locked=true`, die UI deaktiviert „Anwenden“ (B22). Der Apply-Handler wurde per IPC-Transform mit `locked=false` als UI-Vertragspfad abgedeckt; ein realer UI-Pfad zu ungesperrten Kandidaten existiert nicht und bleibt Plan-2-Black-Spot.
- **UI-Guards:** Viele `run*`-Guards sind durch `disabled` gespiegelt (Loop-Render Basisname/Bereich/Crossfade, Requests-Commit-Warnungsack, Bulk-ohne-Markierung, Export-Preview-Guards u. a.). Sie sind per UI nicht auslösbar; als offene defensive Lücken dokumentiert.
- Frühere 83-/77-/74-/66-/61-/53-/52-/50c-/50-/48c-/48b-/48-/47-/45-/44-/43-/42-/41-/40-/39-/37-/36-/14-/11-Schritt-Baselines: 93,91/76,12/100; 93,57/75,82/100; 93,24/75,10/100; 92,69/74,37/100; 92,26/73,83/100; 89,93/72,78/93,52; 89,75/72,42/93,52; 89,52/72,13/92,83; 89,47/71,95/91,81; 89,29/71,62/90,10; 89,02/71,24/88,74; 89,01/70,33/87,37; 88,45/70,08/84,64; 88,04/69,85/82,94; 87,55/69,68/80,20; 87,34/69,51/77,47; 86,50/68,60/75,77; 87,02/68,23/75,71; 83,99/68,08/69,18; 82,22/66,50/64,38; 81,25/64,45/61,30; 78,27/62,53/53,45; 58,62/56,20/32,98; 51,96/55,64/25,00.
