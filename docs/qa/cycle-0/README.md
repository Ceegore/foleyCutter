# QA Cycle 0 — Coverage-Baseline (2026-12-17)

**Produkt-Ausgangsstand:** Laufzeit-Commit `6309dade2a0d28b9af1ea4a1ea75af8c08c5a83a`, Dokumentations-Commit `e8f97fd394b4bfd68b4e0db6271fa0b40ecf603e`, Paket `20261216-214157`. **Kein Produktcode geändert, kein neuer Build in Cycle 0.**

## Zweck
Erster Basislauf der QA-Kampagne zu [QA-Testplan 1](../../QA_TEST_PLAN_100.md). Werkzeuge einrichten, bestehende Tests vollständig unter Coverage ausführen, blinde Flecken sichtbar machen. **Keine Freigabe, keine Plan-1-Sättigung.** Plan 2 (Black Spots) ist absichtlich noch nicht erstellt.

## Python (Engine-Paket)
- Werkzeug: coverage.py 7.18.0, Branch-Modus, Subprozess-Erfassung über `COVERAGE_PROCESS_START` und lokalen `sitecustomize`-Hook; Konfiguration [`.coveragerc`](../../../.coveragerc).
- Befehl: vollständige Suite `engine/tests`, `scripts/test_toolchain.py`, `scripts/test_win_metrics.py` unter Coverage.
- Ergebnis: 260 bestanden, 4 übersprungen; Exit 0; 1.062,08 s; 19 Prozess-Datendateien kombiniert.
- **10.619 Statements, 7.645 ausgeführt = 71,99 % Line.**
- **2.628 / 4.564 Branches = 57,58 % Branch.**
- **609 / 707 Funktionen = 86,14 % Funktion** (Funktionsdefinition mit mindestens einer ausgeführten Body-Zeile).
- Klassen 10/15; kombinierte Coverage 67,66 %; 54 Zeilen per bestehendem Code-Pragma ausgeschlossen (Audit in Cycle 1).
- Auswertung der Funktionen: `scripts/qa/coverage_functions.py`; Details in [python-function-coverage.md](python-function-coverage.md).

## Node / Desktop-Main / Preload
- Befehl: `node --test --experimental-test-coverage apps/desktop/tests/*.test.mjs`.
- Ergebnis: 32/32 Tests bestanden, Exit 0, 6.323,497 ms.
- Geladene Produktionsmodule (Line/Branch/Funktionen): `bridge.mjs` 86,99/55,52/85,00 %; `import_windows.mjs` 97,22/82,93/100 %; `media_registry.mjs` 100/34,15/80 %; `range.mjs` 100/26,67/100 %; `request_ast.mjs` 68,83/40,91/83,33 %.
- Noch nicht geladen/ungemessen: `main/index.mjs`, `preload/index.cjs`, `main/lib/keymap.mjs`, `media_adapter.mjs`, `player.mjs`, `rpc_client.mjs`. Der integrierte Reporter zeigt nicht geladene Dateien nicht an; sie gelten ausdrücklich **nicht** als abgedeckt.
- Renderer: 27 TS/TSX-Dateien, 9.004 Zeilen, noch keine Coverage-Instrumentierung; in Cycle 1 aufzusetzen.

## Wichtigste offene Punkte für Cycle 1
1. 54 bestehende `excluded_lines` in 10 Dateien auditieren ([excluded-lines-audit.txt](excluded-lines-audit.txt)).
2. Fehlende Statements/Branches/Funktionen nach Risiko abarbeiten; besonders niedrig: `lib/publication.py` 19,28 % Line, `lib/verify_members.py` 19,61 %, `recovery.py` 40,00 %, `__main__.py` 43,84 %, `lib/provenance_p1.py` 49,02 %. Erreichbarkeit/Legacy-Status von `lib/publication.py` und `recovery.py` zuerst klären.
3. Node-Lücken schließen (Main/Preload/Hilfsmodule laden, Branch-Fälle in `bridge.mjs`/`request_ast.mjs`/`range.mjs`/`media_registry.mjs`).
4. Renderer-Coverage instrumentieren und Komponenten-/Hook-/Store-Tests ergänzen.
5. Vertragsmatrix (alle `rpc.json`-Methoden), Flow-Matrix F01–F32 und Spezialstrategien (Property/Fuzz, Mutation, Fault-Injection, Crash, Security, Installation, Barrierefreiheit) ausführen.
6. Plan 1 erst nach 100-%-Schwellen und zwei befundfreien Zyklen abschließen; danach Plan 2 neu entwerfen.

## Artefakte
- [python-coverage.txt](python-coverage.txt) — vollständiger Coverage-Report je Datei/Missing Lines
- [python-pytest.txt](python-pytest.txt) — pytest/Zusammenfassung
- [python-function-coverage.md](python-function-coverage.md) — Funktionstabelle und nicht ausgeführte Funktionen
- [node-coverage.txt](node-coverage.txt) — Node-Testprotokoll inkl. Coverage
- [excluded-lines-audit.txt](excluded-lines-audit.txt) — bestehende `pragma: no cover`-Zeilen
- Rohdaten (nicht versioniert): `.local/qa/coverage/cycle-0/` (u. a. `coverage.json`, HTML, parallele `.coverage.*`).
