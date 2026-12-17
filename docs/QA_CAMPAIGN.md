# QA-Kampagnenprotokoll — Plan 1 (100 % Coverage) / später Plan 2 (Black Spots)

**Kampagne gestartet:** 2026-12-17 · **Aktive Planversion:** Plan 1.0
**Planspezifikation:** [QA_TEST_PLAN_100.md](QA_TEST_PLAN_100.md)
**Status:** Plan 1 aktiv; **Cycle 0 (Baseline) abgeschlossen**, Cycle 1 beginnt. **Plan 2 ist absichtlich noch nicht erstellt** und wird erst nach der ersten Plan-1-Sättigung gemäß Abschnitt 10 des Plans neu geschrieben.
**Ausgangs-Produktstand:** Laufzeit-Commit `6309dade2a0d28b9af1ea4a1ea75af8c08c5a83a`, Dokumentations-Commit `e8f97fd394b4bfd68b4e0db6271fa0b40ecf603e`, Paket `out/Studio-Windows-x64-20261216-214157` (SHA-256 `8466b4ad…`). r2 und frühere Builds bleiben unverändert; kein Push.

## 1. Werkzeuge und Messarchitektur
- **Python:** `coverage.py 7.18.0` mit C-Extension, lokal in `.venv` aus `https://pypi.org/simple` installiert (`uv pip install --python .venv/Scripts/python.exe --index-url https://pypi.org/simple coverage==7.18.0`). Branch-Modus, `source = foley_engine`, parallele Datendateien. Subprozess-Coverage über `.local/qa/coverage_site/sitecustomize.py` (nur aktiv bei `COVERAGE_PROCESS_START`) erfasst echte Controller-/Batch-/Worker-Prozesse.
- **Node/Electron:** integrierte Node-v22.23.4-Testcoverage für die Node-Suite (`node --test --experimental-test-coverage`); Electron-Playwright-Probes und E2E getrennt. **Baseline Cycle 0 abgeschlossen:** 32/32 Tests bestanden, Exit 0, Laufzeit 6.323,497 ms; Log [node-coverage.txt](qa/cycle-0/node-coverage.txt).
  - Vom Node-Reporter geladene Produktionsmodule (Line/Branch/Funktionen): `bridge.mjs` 86,99 %/55,52 %/85,00 %; `import_windows.mjs` 97,22 %/82,93 %/100 %; `media_registry.mjs` 100 %/34,15 %/80 %; `range.mjs` 100 %/26,67 %/100 %; `request_ast.mjs` 68,83 %/40,91 %/83,33 %. Der Gesamtwert 92,81 %/64,62 %/90,91 % enthält auch Testdateien und wird nicht als Produktwert verwendet.
  - **Nicht geladen und damit nicht als abgedeckt zu werten:** `main/index.mjs`, `preload/index.cjs`, `main/lib/keymap.mjs`, `media_adapter.mjs`, `player.mjs`, `rpc_client.mjs` sowie sämtliche 27 Renderer-TS/TSX-Dateien. Der Node-Reporter listet nicht geladene Dateien nicht als 0 %; diese Lücke wird daher explizit im Ledger geführt.
  - Wichtigste Node-Befunde für Zyklus 1: `bridge.mjs` fehlen Zeilen 59–68, 218–220, 237–238, 289–300, 369–377, 397–416, 424–428, 482–484, 518–520, 542–551; besonders niedrige Branch-Werte bei `range.mjs`, `media_registry.mjs` und `request_ast.mjs`.
- **Renderer:** Noch keine TSX-Coverage verankert. Geplante Instrumentierung per Source-Map/V8 plus Komponenten-/Hook-Tests; siehe Plan 1 Abschnitt 2.3.
- **Funktionsauswertung:** `scripts/qa/coverage_functions.py --coverage-json … --details` liest die coverage.py-JSON-Funktionsmetriken und erzeugt Tabellen sowie Uncovered-Funktionslisten; die Cycle-0-Auswertung liegt unter [python-function-coverage.md](qa/cycle-0/python-function-coverage.md).
- **Testarten:** vollständige bestehende Regression, Coverage-Gap-Tests, RPC-Vertragstests, Flow-/E2E-Matrix, Property/Fuzz, Mutation, Fault-Injection, Crash-Recovery, Konkurrenz, Sicherheit, Installation, Performance/Scale, Barrierefreiheit; Plan 2 für Black Spots.

## 2. Coverage-Baseline (Cycle 0, abgeschlossen)
Laufverzeichnis: `.local/qa/coverage/cycle-0/` (Rohdaten: `.coverage.*`, `coverage.json`, HTML, Prozessdaten; versionierte Nachweise unter [docs/qa/cycle-0](qa/cycle-0/)).
- **Python-Baseline (vollständiges Paket inkl. Subprozess-Erfassung):** `pytest` 260 bestanden, 4 übersprungen, Exit 0, 1.062,08 s unter Coverage; 19 parallele Datendateien kombiniert. **10.619 Statements, 7.645 ausgeführt = 71,99 % Line; 2.628/4.564 Branches = 57,58 % Branch; 609/707 Funktionen = 86,14 %; Klassen 10/15; kombinierte Coverage 67,66 %.** 54 Zeilen sind bereits per Code-Pragma ausgeschlossen und werden in Cycle 1 auditiert. Nachweise: [python-coverage.txt](qa/cycle-0/python-coverage.txt), [python-function-coverage.md](qa/cycle-0/python-function-coverage.md), [python-pytest.txt](qa/cycle-0/python-pytest.txt), [excluded-lines-audit.txt](qa/cycle-0/excluded-lines-audit.txt).
- **Größte Python-Lücken:** `lib/publication.py` 19,28 % Line / 2,50 % Branch / 1/9 Funktionen; `lib/verify_members.py` 19,61/10,53/50 %; `recovery.py` 40,00/16,67/28,57 %; `__main__.py` 43,84/22,41/65 %; `lib/provenance_p1.py` 49,02/28,38/100 %; danach `workers.py` 62,08 %, `rendering.py` 64,38 %, `requests.py` 69,19 %, `library.py` 73,90 %, `batch.py` 71,37 %. Die Erreichbarkeit/Legacy-Rolle von `recovery.py` und `lib/publication.py` ist vor dem Testen zu klären (echte Pfade testen oder begründet entfernen).
- **Node-Baseline:** siehe Abschnitt 1; geladene Produktionsmodule zwischen 68,83 % und 100 % Line, Branch-Werte teils unter 30 %; sechs Main-/Preload-/Hilfsmodule werden von den Node-Tests nicht geladen und sind ungemessen. Renderer (27 TS/TSX, 9.004 Zeilen) noch ohne Coverage.
- **Bestehende Tests am Ausgangsstand:** 264 Python-Tests (260 pass, 4 skip), 32 Node-Tests, Produkt-E2E 35 Schritte, Scale-E2E, UI-Probes. In Cycle 0 wurden nur die Python- und Node-Suiten für die Coverage-Baseline ausgeführt; E2E/Installation werden in Cycle 1 auf dem dann gültigen Stand erhoben. Es wurde kein Produktcode geändert; Paket `20261216-214157` bleibt der letzte Build. Die 4 Python-Skips sind bekannte POSIX-/Symlink-Portabilitätsfälle aus `scripts/test_toolchain.py`; ihre Skip-Begründung wird in Cycle 1 formell ledgerisiert.
- **Plan-1-Gesamtmetriken:** je Modul (Statements/Branches/Funktionen) in den Cycle-0-Dateien; Flow-Matrix F01–F32 wird ab Cycle 1 als Abdeckungstabelle fortgeschrieben.

## 3. Cycle-Log

| Zyklus | Datum/Commit | Python-Coverage (Line/Branch/Funktion) | Node/Electron/Renderer | Ausgeführte Suiten (Ergebnis) | Neue Defekte | Geschlossene Defekte | Offene Plan-1-Lücken | Ergebnis/Next Action |
|---|---|---|---|---|---|---|---|
| 0 | 2026-12-17, `6309dad` / `e8f97fd` | 71,99 % / 57,58 % / 86,14 % (kombiniert 67,66 %; 54 Alt-Ausschlüsse) | Node 32/32; geladene Module 68,83–100 % Line, Branch 26,67–82,93 %; 6 Main-/Preload-/Hilfsmodule ungemessen; Renderer ungemessen | Python 264 Tests (260 pass, 4 skip) mit Coverage Exit 0; Node 32/32 Exit 0; E2E in Cycle 0 nicht neu erhoben (kein Produktcode geändert) | 0 | 0 | 2.974 fehlende Statements, 1.936 fehlende Branch-Ziele, 98 nicht ausgeführte Funktionen, ungemessene Node-/Renderer-Schichten, 54 Alt-Ausschlüsse; Vertrags-/Flow-/Spezialmatrizen offen | Baseline + Plan 1 abgeschlossen; Cycle 1: Ausnahmen auditieren, Python-Lücken nach Risiko abarbeiten, Node-Main/Preload einbeziehen, Renderer-Coverage aufsetzen |

## 4. Defekt-Ledger der QA-Kampagne (fortlaufend ab B81)
Noch keine QA-Phase-Defekte in Cycle 0 erfasst. Historische Produktbefunde B01–B80 sind im [Projektstand](../../PROJEKTSTAND.md) und in [QA.md](QA.md) dokumentiert. Jeder neue Befund erhält Schweregrad, Repro, Erwartung/Ist, Log, Commit/Build, Fix und Regression; ein Fix wird erst nach grünem Regressionstest und Wiederholungslauf geschlossen. Cycle 1 wird die Coverage-Lücken mit Tests und gezielten Negativ-/Faultfällen durchsuchen; jeder Produktfix löst einen neuen Paket-/Installations-/E2E-Lauf aus.

## 5. Offene Plan-1-Restliste (Stand nach Cycle 0)
1. **Coverage-Lücken abarbeiten:** 2.974 fehlende Statements, 1.936 fehlende Branch-Ziele und 98 nicht ausgeführte Funktionen nach Risiko triagieren; zuerst Sicherheits-/Datenintegritätsmodule (`verify_members.py`, `publication.py`, `recovery.py`, `__main__.py`, `export`/`managed`/`delivery`/`ledger`, `store`) und die Vertragsmatrix. Jede Lücke wird Test oder nachvollziehbar begründete, befristete Ausnahme.
2. **Alt-Ausschlüsse auditieren:** 54 bestehende `excluded_lines` in 10 Dateien durchsehen; unbegründete Pragmas entfernen und testen, legitime Plattform-/Main-Guards ledgerisieren. Siehe [excluded-lines-audit.txt](qa/cycle-0/excluded-lines-audit.txt).
3. **Node-/Electron-Coverage:** fehlende Tests/Importe für `main/index.mjs`, `preload/index.cjs` und die sechs ungemessenen Main-/Preload-/Hilfsmodule; Branch-Lücken in `bridge.mjs`, `request_ast.mjs`, `range.mjs`, `media_registry.mjs` schließen; Electron-IPC-Integration prüfen.
4. **Renderer-Coverage:** Coverage-Build mit Source Maps, V8-Erfassung aus Electron-E2E plus Komponenten-/Hook-/Store-Tests; alle 27 TS/TSX-Dateien bilanziert und im Ledger geführt.
5. **Vertragsmatrix:** jede Methode aus `engine/contracts/rpc.json` mit Positiv-/Negativ-/Fehler-/Dispatch-Tests; Bridge-Whitelist-Matrix.
6. **Flow-Matrix F01–F32:** Automatisierungslücken schließen, E2E-Fälle mit Daten-/Persistenz-/Negativorakeln; finale Builds frisch bauen und installieren.
7. **Spezialstrategien:** Property/Fuzz, Mutation, deterministische Fault-Injection, Crash-/Publish-Matrix, Konkurrenz, Sicherheit/Isolation, Installation, Performance, Barrierefreiheit.
8. **Abschluss Plan 1:** 100 %-Schwellen erreichen, sämtliche Lücken schließen, zwei aufeinanderfolgende befundfreie Plan-1-Zyklen nachweisen; erst danach Plan 2 entwerfen.

## 6. Wiedergabe der Basiskommandos (Kurzform)
```powershell
# Python-Branch-Coverage mit Subprozessen, Beispielzyklus N
$cov = "$pwd\.local\qa\coverage\cycle-N"; New-Item -ItemType Directory $cov -Force | Out-Null
$env:PYTHONPATH = "$pwd\engine;$pwd\.local\qa\coverage_site"; $env:PYTHONUTF8='1'
$env:COVERAGE_PROCESS_START = "$pwd\.coveragerc"; $env:COVERAGE_FILE = "$cov\.coverage"
.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider -o addopts="" -q --tb=short engine/tests scripts/test_toolchain.py scripts/test_win_metrics.py
Remove-Item Env:COVERAGE_PROCESS_START
.venv\Scripts\python.exe -B -m coverage combine --rcfile=.coveragerc
.venv\Scripts\python.exe -B -m coverage report --rcfile=.coveragerc --show-missing
.venv\Scripts\python.exe -B -m coverage json --rcfile=.coveragerc -o "$cov\coverage.json"
.venv\Scripts\python.exe -B -m coverage html --rcfile=.coveragerc -d "$cov\html"
```
Die vollständige Matrix, Ausnahmepolitik, Fehlerschweregrade und das Plan-2-Vorgehen stehen in [QA_TEST_PLAN_100.md](QA_TEST_PLAN_100.md). Jeder Produktfix erfordert die dort beschriebenen neuen Paket-/Installations-/E2E-Nachweise; frühere Build-Ergebnisse werden nicht wiederverwendet.
