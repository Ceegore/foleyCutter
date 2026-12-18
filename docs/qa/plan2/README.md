# Plan 2 — Blackspot-Ausfuehrung

Stand: 18.12.2026, Runde 160. Plan: [QA_TEST_PLAN_PLAN2.md](../../QA_TEST_PLAN_PLAN2.md). Referenzmessung Plan 1 (R158): Statements 96,75 %, Lines 98,64 %, Branches 91,51 %, Functions 100,00 %; Audit: [QA_COVERAGE_EXCLUSIONS.md](../../QA_COVERAGE_EXCLUSIONS.md).

## Suite

`apps/desktop/tests/blackspots.e2e.mjs` startet die echte Electron-App mit eigenem User-Data-Verzeichnis unter `.local/plan2-<stamp>`, erzeugt deterministisches Noise-Testmedium (ffmpeg) und fuehrt B1-B11 aus:

- B1 zusaetzliches BrowserWindow ohne Preload -> `.boot-error` „Desktop-Brücke ist nicht verfügbar“, keine PageErrors.
- B2 IPC-Grenze: unbekannte Methode, ungueltige Parameter, `project.open` ohne Token, `media.peaks` ungueltig; frozen `window.studio`; kein `require`/`process`.
- B3 Persistenz: Projekt mit Unicode-/Leerzeichen-Namen anlegen, Quelle importieren, Variante rendern, App beenden, mit gleichem User-Data neu starten, Projekt oeffnen; Projektname, Quelle und Kandidat muessen erhalten sein.
- B4 Referenzimport mit langem Unicode-Dateinamen: Vorschau „Referenzieren (1)“, Commit, DB `source.mode=reference`, `status=referenced`, keine Kopie in `sources`, Original bleibt; anschliessend Variante aus der Referenzquelle rendern.
- B5 Fehlerhafte Projektquelle: fehlender Pfad, beschaedigte Kopie eines echten Projekts (`project.json` zerstoert) -> Fehlermeldung, Splash bleibt; danach oeffnet das gueltige Projekt.
- B6 Extreme Eingaben: 4-MiB+1-Request-Text -> `EINGABE_ZU_GROSS`, negativer Startframe wird geklemmt, riesiger Endframe auf Quelllaenge geklemmt; langer Unicode-Projekt-/Dateiname in B3/B4.
- B7 Barrierefreiheit: Splash-, Projekt- und Dialog-DOM-Audit auf zugaengliche Namen, `role=dialog`, `aria-modal=true`, Label; Tab bewegt Fokus; Fokus nach Dialog-Schliessen nicht in Dialog/Backdrop.
- B8 Sicherheit/CSP: Produktionsindex mit strikter CSP, kein Inline-Script, keine Remote-URL; Inline-Script-Injektion wird blockiert; `window.studio` frozen; kein Node-`require`/`process`.
- B9 Dialog-/Wiederholungsstress: je 3 Oeffnen/Schliessen-Zyklen fuer Batch, Loop, Auftraege, Revisionen, Export; Doppelaktivierung des Auftraege-Triggers erzeugt genau einen Dialog; Akzeptanz einer Variante.
- B10 Media ohne Audiohardware: `Quelle hoeren`/`Variante hoeren` mit synthetischen `error`/`ended`-Events, Stopp, keine haengenden Fehler.
- B11 Projekt-Lock-Konkurrenz: zweite App-Instanz mit anderem User-Data oeffnet dasselbe Projekt -> `PROJECT_LOCKED`, Splash bleibt, erste Instanz und Projekt bleiben unveraendert bedienbar.

## Laeufe

| Lauf | Ergebnis | Bemerkung |
|---|---|---|
| 1 | rot | Harness-Luecke: im Referenzprojekt war fuer B10 noch keine Variante gerendert. Skript ergaenzt; kein Produktdefekt. |
| 2 | gruen | 12 Schritte, 0 PageErrors (Suite vor Haertung). |
| 3 | gruen | 12 Schritte, 0 PageErrors (Suite vor Haertung). |
| 4 | rot | Harness-Absturz: Node-25-`cpSync` beendet den Prozess bei langem Unicode-Pfad mit 0xC0000409. Durch eigene rekursive Kopie ersetzt; kein Produktdefekt. |
| 5 | gruen | Gehaertete Suite, 12 Schritte, 0 PageErrors. |
| 6 | gruen | Gehaertete Suite, 12 Schritte, 0 PageErrors. |
| 7 | gruen | B11 ergaenzt, 13 Schritte, 0 PageErrors. |
| 8 | gruen | B11 ergaenzt, 13 Schritte, 0 PageErrors. |
| 9 | gruen | Finale Suite B1-B11, 13 Schritte, 0 PageErrors. |
| 10 | gruen | Finale Suite B1-B11, 13 Schritte, 0 PageErrors. |

**Abnahme erfuellt:** zwei aufeinanderfolgende vollstaendig gruene Laeufe der finalen Suite B1-B11 (**9 und 10**), keine Produktdefekte, keine PageErrors. Vorher waren die Laeufe 5/6 (ohne B11) und 7/8 (mit B11, alter Testtitel) ebenfalls gruen. Belege: [blackspots-run9.txt](blackspots-run9.txt), [blackspots-run10.txt](blackspots-run10.txt). Harness-Fehler 1 und 4 traten nur im Testskript auf und wurden im Skript behoben; der Produktquellstand wurde in Runde 160 nicht veraendert.

**Abschlussverifikation R160:** Node-Regressionstests **163/163 gruen** (Exit 0) und Python-Regressionstestlauf **Exit 0** (895 Tests im bisherigen Umfang); Belege: [final-node-tests.txt](final-node-tests.txt), [final-python-tests.txt](final-python-tests.txt). Der Haupt-E2E-Lauf R158 (278 Schritte, 0 PageErrors) bleibt fuer den unveraenderten Produktquellstand gueltig.
