# Gezielte Coverage `foley_engine/workers.py` (Cycle 1, 17.12.2026)

- Ausführung: `.venv/Scripts/python.exe -B scripts/qa/run_python_coverage.py --label cycle1-workers-final --replace --pytest-target engine/tests/test_workers_edges.py`
- Ergebnis: **32 Tests bestanden**, Exit 0.
- `workers.py`: **327/327 Statements, 94/94 Branches, 25/25 Funktionen (100 %)**.
- Fehlende Zeilen/Branches: keine.
- 2 ausgeschlossene Zeilen: `558, 559` (Entry-Point-Guard).
- Abgedeckt: Worker-State, Signal-/Sidecar-/Hash-/Formatprüfung, Event-Zusammenfassung, `_run`/`_run_task_safe`/`analyze_task`, JSON-Senden/-Parsen, Proc-/Poll-/Read-Helfer, Worker-Loop-Protokoll samt Fehlern/Limits, Spawn-Kontext-/Prozess-/Pipe-Fehlerpfade, `send_task`/`send_bye`/`_priority_bonus`.
