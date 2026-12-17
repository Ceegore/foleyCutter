# Gezielte Coverage `foley_engine/recovery.py` (Cycle 1, 17.12.2026)

- Ausführung: `.venv/Scripts/python.exe -B scripts/qa/run_python_coverage.py --label cycle1-recovery-final --replace --pytest-target engine/tests/test_recovery.py`
- Ergebnis: **24/24 Tests bestanden**, Exit 0.
- `recovery.py`: **250/250 Statements, 78/78 Branches, 21/21 Funktionen, 1/1 Klasse** (100 %).
- Fehlende Zeilen/Branches: keine.
- 7 ausgeschlossene Zeilen: `42, 43, 44, 45, 46, 47, 48` (Fallback-SHA256-Pfad bei fehlender `lib.contracts`-Importmöglichkeit).
- Abgedeckt: Journal-Lebenszyklus, atomare Writes/Reads, Journal-Filter, Audio-/Sidecar-Scan, Quarantäne, `classify_pending` (stale Jobs/Attempts, Batch-Zustände, Adoption/Quarantäne/Missing, geschlossenes Projekt, Row-Fehler), Row-Helfer, Lease-Matrix und Reconcile-Einstieg.
