# Gezielte Coverage `foley_engine/library.py` (Cycle 1, 17.12.2026)

- Ausführung: `.venv/Scripts/python.exe -B scripts/qa/run_python_coverage.py --label cycle1-library-final --replace --pytest-target engine/tests/test_library_edges.py engine/tests/test_vertical.py engine/tests/test_rpc_workflows.py engine/tests/test_rpc_product.py engine/tests/test_rpc_batch.py engine/tests/test_crash_recovery.py`
- Ergebnis Library: **455/455 Statements, 226/226 Branches, 27/27 Funktionen = 100 %**, 0 Exklusionen.
- Neue Datei `engine/tests/test_library_edges.py` mit **26 Tests**; insgesamt 620 Python-Tests nach Regression (616 bestanden, 4 übersprungen).
- Abgedeckt: Katalog/Detail/Filter, Medien-Info und PCM-Peaks inklusive RIFF/RF64-Formate und Sidecar-Fehler, Editor-Draft-Validierung/Insert/Update/Reset, sichere Pfade, Kanonisierung, DTO-/Query-Fehler.
- Entfernter toter Branch: die Decision-Zählung in `_list` prüfte nochmals auf die vier Werte, die die SQL-Expression ausschließlich liefert; die redundante Prüfung wurde entfernt.
