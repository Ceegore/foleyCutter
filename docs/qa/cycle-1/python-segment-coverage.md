# Gezielte Coverage `foley_engine/lib/segment.py` (Cycle 1, 17.12.2026)

- Ausführung: `.venv/Scripts/python.exe -B scripts/qa/run_python_coverage.py --label cycle1-segment-2 --replace --pytest-target engine/tests/test_segment_edges.py engine/tests/test_batch_segment.py engine/tests/test_batch_runtime.py engine/tests/test_worker_reuse.py`
- Ergebnis Segment: **477/506 Statements, 223/254 Branches**, 92.11 % Line/Branch kombiniert.
- Neue Datei `engine/tests/test_segment_edges.py` mit **11 Tests**; vollständige Regression 674 Python-Tests (670 bestanden, 4 übersprungen).
- Fehlende Zeilen: [256, 268, 280, 300, 301, 302, 303, 304, 305, 306, 308, 309, 310, 311, 315, 316, 317, 355, 357, 362, 461, 747, 753, 759, 762, 764, 765, 766, 767].
- Fehlende Branches: [[131, 130], [153, 157], [164, 167], [181, 178], [255, 256], [267, 268], [279, 280], [293, 243], [298, 300], [304, 305], [304, 306], [311, 315], [311, 318], [354, 355], [356, 357], [361, 362], [407, 387], [460, 461], [572, 580], [575, 572], [612, 659], [746, 747], [751, 757], [752, 753], [754, 751], [758, 759], [761, 762], [763, 764], [765, 766], [765, 768], [779, 735]].
- Abgedeckt: Repair-Run mit echten Pulsen und frühen Rückgaben, Build-Event-Grenzen, Spectral-/Texture-Pfade, Analyse-/Direct-/Propose-Validierung, Repair-/Boundary-Fallbacks, Chunked-Event-Ownership/Duplikate/Exceptions.
- **Noch offen:** Stationary-Background-Pfad in `_analyze_one_shot`, einige Tail-/Geometry-Zweige und defensive Branches; kein neuer Produktdefekt.
