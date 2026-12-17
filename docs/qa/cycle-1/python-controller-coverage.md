# Gezielte Coverage `foley_engine/controller.py` (Cycle 1, 17.12.2026)

- Ausführung: `.venv/Scripts/python.exe -B scripts/qa/run_python_coverage.py --label cycle1-controller-final --replace --pytest-target engine/tests/test_controller_edges.py engine/tests/test_rpc_product.py engine/tests/test_rpc_workflows.py engine/tests/test_rpc_batch.py engine/tests/test_crash_recovery.py engine/tests/test_cli.py`
- Ergebnis Controller: **450/450 Statements, 182/182 Branches, 42/42 Funktionen, 1/1 Klasse = 100 %**, 6 bestehende `pragma: no cover`-Zeilen.
- Neue Datei `engine/tests/test_controller_edges.py` mit **21 Tests**; neue Regression insgesamt 663 Python-Tests (659 bestanden, 4 übersprungen).
- Abgedeckt: Contract-Loader und Shared-Refs, Validator-Bau, Tools-Konfiguration, Controller-Konstruktion, Dispatch-/Lifecycle-Fehler, Block-/Close-Pfade, Doctor, Projekt-Lifecycle, Extra-Contract-Discovery, `build_controller` und `verify_export_dir`.
- Kein neuer Produktdefekt; 6 Exklusionszeilen bleiben im Exklusions-Audit zu prüfen.
