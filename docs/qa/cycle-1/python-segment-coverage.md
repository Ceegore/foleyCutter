# Gezielte Coverage `foley_engine/lib/segment.py` (Cycle 1, 17.12.2026)

- Ausführung: `.venv/Scripts/python.exe -B scripts/qa/run_python_coverage.py --label cycle1-segment-4 --replace --pytest-target engine/tests/test_segment_edges.py engine/tests/test_batch_segment.py engine/tests/test_batch_runtime.py engine/tests/test_worker_reuse.py`
- Ergebnis Segment: **489/489 Statements, 240/240 Branches, 15/15 Funktionen = 100 %**, 0 Exklusionen.
- Neue Datei `engine/tests/test_segment_edges.py` mit **18 Tests**; vollständige Regression 681 Python-Tests (677 bestanden, 4 übersprungen).
- Abgedeckt: Repair-Run mit echten Pulsen und frühen Rückgaben, Build-Event-Grenzen, Spectral-/Texture-Pfade, Analyse-/Direct-/Propose-Validierung, Repair-/Boundary-Fallbacks, Chunked-Event-Ownership/Duplikate/Exceptions, Stationary-Background mit leerem/variiertem Bed, Repair-Tail-/Overlap-/Source-Start-Flags.
- Entfernte defensive/tote Zweige: Audible-Guard in `_onset_indices`, toter Gap-Block in `_analyze_one_shot`, tote Spectral-Guards (hi<=lo, lo>=bins, bt<=0) und doppeltes Signal-Re-Raise in `analyze`.
