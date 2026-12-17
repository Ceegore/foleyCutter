# Gezielte Coverage `foley_engine/extras.py` (Cycle 1, 17.12.2026)

- Ausführung: `.venv/Scripts/python.exe -B scripts/qa/run_python_coverage.py --label cycle1-extras-2 --replace --pytest-target engine/tests/test_extras_edges.py engine/tests/test_extras.py`
- Ergebnis Extras: **186/186 Statements, 82/82 Branches** (100 %), 0 Exklusionen.
- Neue Datei `engine/tests/test_extras_edges.py` mit **6 Tests**.
- Abgedeckt: Keymap- und Settings-Validierung, Settings-Auswahl, Separator-Cancel, Kalibrierungs-Profile, Dispatch-Randpfade inkl. `loops.METHODS`-Weiterleitung und `_ProjectView.root`.
- Artifact type: **100 % Line/Branch**; Funktionen/Exklusionen werden im Gesamtlauf geprüft.