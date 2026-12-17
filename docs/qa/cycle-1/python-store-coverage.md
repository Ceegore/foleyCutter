# Gezielte Coverage `foley_engine/store.py` (Cycle 1, 17.12.2026)

- Ausführung: `.venv/Scripts/python.exe -B scripts/qa/run_python_coverage.py --label cycle1-store-final --replace --pytest-target engine/tests/test_store.py engine/tests/test_store_edges.py`
- Ergebnis: **44 neue Edge-Tests**, kombiniert mit `test_store.py`; Exit 0.
- `store.py`: **479/479 Statements, 39/39 Funktionen, 4/4 Klassen (100 %)**; Branches **175/176 (99,43 %)**.
- Fehlende Zeilen: keine.
- Einzige fehlende Branch: `[675, 677]` in `_split_sql` (die innere Prüfung `if stmt.endswith(";")` ist nach `stripped.endswith(";")` und `.strip()` strukturell nicht falsch erreichbar); Kandidat für Code-Cleanup oder begründete Branch-Exklusion im Audit.
- 14 ausgeschlossene Zeilen: `76, 77, 124, 125, 176, 177, 549, 550, 587, 588, 762, 763, 764, 765` (Debug-/Fallback-/Testhilfen-Pfade).
- Abgedeckt: Reparse-/UNC-/ADS-Pfade, Windows-Lockattribute, POSIX-Lock-Simulation, SQLite-Integritätsgate, Lock-Release, Kanonisierungstypen/-tiefe/-JSON-Fehler, Create/Open-Fehler und Cleanup, Schema-Mismatch, Backup-Fehler (geschlossen, relativ, Reparse, Integrität, FK), Transaktions-/Mutate-Fehler, ConnProxy, DB-Helfer, Write-TX-Rollback, Meta-Write-Cleanup und Epoch-Fehler.
