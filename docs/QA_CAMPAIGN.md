# QA-Kampagnenprotokoll — Plan 1 (100 % Coverage) / später Plan 2 (Black Spots)

**Kampagne gestartet:** 2026-12-17 · **Aktive Planversion:** Plan 1.1
**Planspezifikation:** [QA_TEST_PLAN_100.md](QA_TEST_PLAN_100.md)
**Status:** Plan 1 aktiv; **Cycle 0 (Baseline) korrigiert abgeschlossen**, **Cycle 1 läuft**. **Plan 2 ist absichtlich noch nicht erstellt** und wird erst nach der ersten Plan-1-Sättigung gemäß Abschnitt 10 des Plans neu geschrieben.
**Ausgangs-Produktstand:** Laufzeit-Commit `6309dade2a0d28b9af1ea4a1ea75af8c08c5a83a`, Paket `out/Studio-Windows-x64-20261216-214157` (SHA-256 `8466b4ad…`). r2 und frühere Builds bleiben unverändert; kein Push. **Kein Produktcode wurde in dieser QA-Phase bislang geändert.**

## 1. Werkzeuge und Messarchitektur
- **Python:** `coverage.py 7.18.0` mit C-Extension, lokal in `.venv` aus `https://pypi.org/simple` installiert (`uv pip install --python .venv/Scripts/python.exe --index-url https://pypi.org/simple coverage==7.18.0`). Branch-Modus, parallele Datendateien. Kanonischer Lauf: [scripts/qa/run_python_coverage.py](../scripts/qa/run_python_coverage.py); er schreibt eine absolute Konfiguration für **beide** Quellwurzeln, erfasst Kindprozesse über [scripts/qa/coverage_site/sitecustomize.py](../scripts/qa/coverage_site/sitecustomize.py), erzeugt Report/JSON/HTML/Funktionstabelle und prüft die Vollständigkeit aller 39 `.py`-Dateien.
- **Messlücke geschlossen:** `foley_engine/lib` ist ein Namespace-Paket ohne `__init__.py`. Mit `source = foley_engine` (modulbasiert) meldete coverage.py nur 34 von 39 Dateien, weil nie importierte Dateien nicht gescannt werden. Der Runner nutzt deshalb absolute Verzeichnisse und prüft die Dateiliste; `.coveragerc` ist auf beide relativen Quellwurzen umgestellt und nur noch Fallback für direkte Läufe.
- **Node/Electron:** integrierte Node-v22.23.4-Testcoverage (`node --test --experimental-test-coverage`). **Cycle 0:** 32/32 Tests. **Cycle 1:** 87/87 Tests (55 neue Tests) bestanden, Exit 0, 8.794,163 ms; Log [node-coverage.txt](qa/cycle-1/node-coverage.txt).
  - Geladene Produktionsmodule nach Cycle 1 (Line/Branch/Funktionen): `bridge.mjs` 86,99 %/55,52 %/85,00 %; `import_windows.mjs` 97,22/82,93/100; `keymap.mjs` 100/84,44/100; `media_adapter.mjs` 100/74,36/93,33; `media_registry.mjs` 100/79,17/86,67; `player.mjs` 98,11/83,87/100; `range.mjs` 100/96,77/100; `request_ast.mjs` 100/96,49/100; `rpc_client.mjs` 97,48/88,36/81,82 (Zeilen 115–117 offen).
  - **Ungemessen:** `main/index.mjs`, `preload/index.cjs` sowie der Renderer (27 TS/TSX, 9.004 Zeilen). Der Node-Reporter zeigt nicht geladene Dateien nicht an; sie gelten ausdrücklich **nicht** als abgedeckt. Testdateien werden nicht zur Produktmetrik gerechnet.
- **Renderer:** noch keine TSX-Coverage verankert; Instrumentierung per Source-Map/V8 plus Komponenten-/Hook-Tests ist offen.
- **Funktionsauswertung:** [coverage_functions.py](../scripts/qa/coverage_functions.py) liest coverage.py-JSON und erzeugt Line-/Branch-/Funktionstabellen sowie Uncovered-Listen.
- **Testarten:** vollständige Regression, Coverage-Gap-Tests, RPC-Vertragstests, Flow-/E2E-Matrix, Property/Fuzz, Mutation, Fault-Injection, Crash-Recovery, Konkurrenz, Sicherheit, Installation, Performance/Scale, Barrierefreiheit; Plan 2 für Black Spots.

## 2. Coverage-Baseline (Cycle 0, korrigiert)
- **Python-Ausgangsmessung:** 260 bestanden, 4 übersprungen, Exit 0, 1.062,08 s unter Coverage; 19 parallele Datendateien kombiniert. Die Erstmessung umfasste 34/39 Dateien; die fünf nicht importierten Namespace-Dateien wurden mit 0 % aus einer separaten Vollbereichs-Probe ergänzt ([baseline-correction.txt](qa/cycle-0/baseline-correction.txt)).
- **Korrigierte Werte (39 Dateien):** **10.959 Statements, 7.645 ausgeführt = 69,76 % Line; 2.628/4.654 Branches = 56,47 % Branch; 609/741 Funktionen = 82,19 %; Klassen 10/15; kombinierte Coverage 65,80 %.** 3.314 fehlende Statements, 2.026 fehlende Branch-Ziele, 132 nicht ausgeführte Funktionen; 54 bestehende `excluded_lines`. Nachweise: [python-coverage-corrected.md](qa/cycle-0/python-coverage-corrected.md), [python-coverage-incomplete-34-of-39.txt](qa/cycle-0/python-coverage-incomplete-34-of-39.txt), [python-function-coverage-incomplete-34-of-39.md](qa/cycle-0/python-function-coverage-incomplete-34-of-39.md), [python-pytest.txt](qa/cycle-0/python-pytest.txt), [excluded-lines-audit.txt](qa/cycle-0/excluded-lines-audit.txt).
- **Die fünf vorher fehlenden Dateien:** `lib/benchmark_calibration.py` (94 Statements/11 Funktionen), `lib/calibration.py` (135/16), `lib/calibration_sampling.py` (40/2), `lib/policy.py` (14/2), `lib/source_copy.py` (57/3) — alle bei 0 % Line/Branch/Funktion in der Baseline, zusammen 340 Statements, 90 Branches, 34 Funktionen.
- **Größte Python-Lücken der Baseline:** die fünf 0-%-Dateien, danach `lib/publication.py` 19,28 % Line / 2,50 % Branch / 1/9 Funktionen, `lib/verify_members.py` 19,61/10,53/50 %, `recovery.py` 40,00/16,67/28,57 %, `__main__.py` 43,84/22,41/65 %, `lib/provenance_p1.py` 49,02/28,38/100 %, `workers.py` 62,08 % Line, `rendering.py` 64,38 %, `requests.py` 69,19 %, `library.py` 73,90 %, `batch.py` 71,37 %. Erreichbarkeit/Legacy-Status von `recovery.py`, `lib/publication.py`, `lib/source_copy.py` und der Kalibrierungsmodule ist zu klären. **Cycle-1-Zwischenstand:** Die fünf zuvor fehlenden Dateien sind inzwischen getestet (gezielte Werte: `benchmark_calibration.py` 99,18 %, `calibration.py` 100 %, `calibration_sampling.py` 97,92 %, `policy.py` 100 %, `source_copy.py` 100 % Line).
- **Bestehende Tests am Ausgangsstand:** 264 Python-Tests (260 pass, 4 skip), 32 Node-Tests, Produkt-E2E 35 Schritte, Scale-E2E, UI-Probes. In Cycle 0 wurden nur Python-/Node-Suiten für die Coverage-Baseline ausgeführt; E2E/Installation folgen auf dem gültigen Stand. Die 4 Python-Skips sind bekannte POSIX-/Symlink-Portabilitätsfälle; die Skip-Begründung wird formell ledgerisiert.
- **Plan-1-Gesamtmetriken:** je Modul in den Cycle-0-Dateien; Flow-Matrix F01–F32 wird fortgeschrieben.

## 3. Cycle-Log

| Zyklus | Datum/Commit | Python-Coverage (Line/Branch/Funktion) | Node/Electron/Renderer | Ausgeführte Suiten (Ergebnis) | Neue Defekte | Geschlossene Defekte | Offene Plan-1-Lücken | Ergebnis/Next Action |
|---|---|---|---|---|---|---|---|---|
| 0 | 2026-12-17, `6309dad` / `e8f97fd` | **69,76 % / 56,47 % / 82,19 %** (39 Dateien; 54 Alt-Ausschlüsse; Erstmessung 34/39) | Node 32/32; geladene Module 68,83–100 % Line, Branch 26,67–82,93 %; 6 Main-/Preload-/Hilfsmodule ungemessen; Renderer ungemessen | Python 264 Tests (260 pass, 4 skip) mit Coverage Exit 0; Node 32/32 Exit 0 | 0 Produktdefekte | 0 | 3.314 fehlende Statements, 2.026 fehlende Branch-Ziele, 132 ungetestete Funktionen, 5 ungemessene Main-/Preload-/Hilfsmodule plus Renderer, 54 Alt-Ausschlüsse, Vertrags-/Flow-/Spezialmatrizen offen | Baseline korrigiert; Cycle 1 läuft |
| 1 | 2026-12-17, Arbeitsbaum auf `f045f04` + QA-Änderungen | noch offen; neue Tests: `publication.py` 94,31 %, `verify_members.py` 96,63 %, `policy.py` 100 %, `calibration.py` 100 %, `calibration_sampling.py` 97,92 %, `benchmark_calibration.py` 99,18 %, `source_copy.py` 100 % | **87/87 Tests**; neun Produktionsmodule gemessen; `main/index.mjs`, `preload/index.cjs`, Renderer offen | 70 neue Python-Tests bestanden; vollständige Python-Regression **334 Tests (330 bestanden, 4 übersprungen), Exit 0, 397,93 s**; Node 87/87 Exit 0 | 0 Produktdefekte; 2 QA-Prozessbefunde (Messlücke, unverdrahtete Module) | 2 Mess-/Scope-Befunde geschlossen (QA-01, QA-03) | Branch-Partials in `calibration_sampling`/`benchmark_calibration`, übrige Python-Lücken, Ausnahmen-Audit, Node-Hauptmodule, Renderer, Vertrags-/Flow-/Spezialmatrix, vollständige Cycle-1-Coverage und E2E | fünf zuvor 0-%-Module getestet; Cycle 1 weiterführen |

## 4. Defekt- und Prozessbefunde

**Produktdefekte in der QA-Phase:** noch keine (B81+). Historische Produktbefunde B01–B80 sind im [Projektstand](../../PROJEKTSTAND.md) und in [QA.md](QA.md) dokumentiert.

**Prozess-/Messbefunde:**
- **QA-01 (S4) — Baseline unvollständig (geschlossen):** Modulbasierte Coverage-Quelle ließ fünf nie importierte Namespace-Dateien unter `lib` aus (34/39). Behoben durch absoluten Multi-Source-Runner mit Dateivollständigkeitsprüfung; Baseline korrigiert. Kein Produktfehler.
- **QA-02 (S4) — Nicht verdrahtete Node-Helfer (offen):** `keymap.mjs`, `media_adapter.mjs`, `player.mjs` werden derzeit von keinem Produktpfad importiert; die Kit-Referenztests bestehen. Zu entscheiden ist, ob sie später verdrahtet, entfernt oder als Referenz gekennzeichnet werden.
- **QA-03 (S4) — Nicht importierte Python-Module (geschlossen):** `benchmark_calibration.py`, `calibration.py`, `calibration_sampling.py`, `source_copy.py` waren in der Baseline 0 % und wurden von keinem Test importiert. In Cycle 1 sind alle fünf Module (inkl. `policy.py`) mit portierten Kit-Tests und eigenen Grenzwerttests abgedeckt. Verbleibende Branch-Lücken: `benchmark_calibration.py` 82->78, `calibration_sampling.py` 44->38; ansonsten 100 %. Die Module bleiben Referenz-/G2-/P10-Helfer ohne Produktverdrahtung.
- **QA-04 (S4/Umgebung, entschärft):** Laufwerk D: war während der Coverage-Läufe mit 0 Bytes frei; HTML-Erzeugung und Kopien schlugen fehl. Reproduzierbare QA-Rohdaten wurden gelöscht, keine Produkt-/Testbestände. Die regenerierbaren Paket-Caches `.local/npm-cache` und `.local/uv-cache` wurden nach `C:\Users\user\AppData\Local\FoleyQACaches\` verschoben (Inhalt erhalten, rund 375 MB freigegeben). D: ist weiterhin knapp; vor größeren Builds/Speicherläufen ist Platzbereinigung einzuplanen.
- **Node-Abdeckung (kein Defekt):** `bridge.mjs` Branch-Coverage 55,52 %; `media_adapter` 74,36 %; `media_registry` 79,17 %; `rpc_client` 88,36 %; Player-Zeile 51 und RpcClient-Zeilen 115–117 offen.

Jeder neue Befund erhält Schweregrad, Repro, Erwartung/Ist, Log, Commit/Build, Fix und Regression; ein Fix gilt erst nach grünem Regressionstest und Wiederholungslauf als geschlossen.

## 5. Offene Plan-1-Restliste (Stand Cycle 1)
1. **Python-Lücken:** Die zuvor fünf fehlenden Dateien sind jetzt abgedeckt; verbleibende Branch-Partials (`benchmark_calibration` 82->78, `calibration_sampling` 44->38) und die übrigen Module nach Risiko schließen (zuerst `__main__`, `recovery`, `rendering`, `workers`, `requests`, `library`, `batch`, `delivery`, `export_managed`, `store`).
2. **Alt-Ausschlüsse auditieren:** 54 bestehende `excluded_lines` in 10 Dateien durchsehen; unbegründete Pragmas entfernen/testen, legitime Plattform-/Main-Guards ledgerisieren. Siehe [excluded-lines-audit.txt](qa/cycle-0/excluded-lines-audit.txt).
3. **Node/Electron:** `main/index.mjs` und `preload/index.cjs` in Tests laden; Branch-Lücken (`bridge`, `media_adapter`, `media_registry`, `player` Zeile 51, `rpc_client` Zeilen 115–117) schließen; Electron-IPC-Integration prüfen.
4. **Renderer-Coverage:** Coverage-Build mit Source Maps, V8-Erfassung aus Electron-E2E plus Komponenten-/Hook-/Store-Tests; alle 27 TS/TSX-Dateien bilanzieren.
5. **Vertragsmatrix:** jede Methode aus `engine/contracts/rpc.json` mit Positiv-/Negativ-/Fehler-/Dispatch-Tests; Bridge-Whitelist-Matrix.
6. **Flow-Matrix F01–F32:** Automatisierungslücken schließen, E2E-Fälle mit Daten-/Persistenz-/Negativorakeln; finale Builds frisch bauen und installieren.
7. **Spezialstrategien:** Property/Fuzz, Mutation, deterministische Fault-Injection, Crash-/Publish-Matrix, Konkurrenz, Sicherheit/Isolation, Installation, Performance, Barrierefreiheit; **vollständiger Cycle-1-Lauf** inklusive Regression/E2E auf gültigem Stand.
8. **Abschluss Plan 1:** 100 %-Schwellen erreichen (oder dokumentierte, befristete Ausnahmen), sämtliche Lücken schließen, zwei aufeinanderfolgende befundfreie Plan-1-Zyklen nachweisen; erst danach Plan 2 (Black Spots) entwerfen.
9. **Umgebung:** D:-Speicherplatz vor größeren Läufen/Builds freiräumen. Keine alten Builds/Installationen ohne ausdrückliche Entscheidung entfernen (r2 und frühere Builds müssen erhalten bleiben).

## 6. Basiskommandos
```powershell
# Vollständiger Python-Coverage-Lauf mit Subprozessen und 39-Dateien-Prüfung
.venv\Scripts\python.exe -B scripts\qa\run_python_coverage.py --label cycle-N --replace
# Gezielter Lauf
.venv\Scripts\python.exe -B scripts\qa\run_python_coverage.py --label probe --replace --pytest-target engine/tests/test_publication.py
# Node-Coverage
node --test --experimental-test-coverage apps/desktop/tests/*.test.mjs
```
Die vollständige Matrix, Ausnahmepolitik, Fehlerschweregrade und das Plan-2-Vorgehen stehen in [QA_TEST_PLAN_100.md](QA_TEST_PLAN_100.md). Jeder Produktfix erfordert die dort beschriebenen neuen Paket-/Installations-/E2E-Nachweise; frühere Build-Ergebnisse werden nicht wiederverwendet.
