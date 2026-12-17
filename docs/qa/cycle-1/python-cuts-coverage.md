# Gezielte Coverage `foley_engine/cuts.py` (Cycle 1, 17.12.2026)

- Ausführung: `.venv/Scripts/python.exe -B scripts/qa/run_python_coverage.py --label cycle1-cuts-final --replace --pytest-target engine/tests/test_cuts_edges.py engine/tests/test_vertical.py engine/tests/test_export_managed.py engine/tests/test_extras.py engine/tests/test_formats.py engine/tests/test_rpc_workflows.py engine/tests/test_rpc_product.py engine/tests/test_crash_recovery.py`
- Ergebnis Cuts: **406/406 Statements, 190/190 Branches, 26/26 Funktionen = 100 %**, 2 bestehende `pragma: no cover`-Zeilen.
- Neue Datei `engine/tests/test_cuts_edges.py` mit **22 Tests**; neue Regression insgesamt 642 Python-Tests (638 bestanden, 4 übersprungen).
- **B83 gefunden und behoben:** Replay von `editor.commit` mit gleichem Mutation-Token griff vor dem Fallback auf `result["dto"]` zu und warf `KeyError`; jetzt wird bei leerem `result` das gespeicherte Receipt über `_fresh_dto_after_replay` aufgelöst.
- Entfernte tote Guards: unerreichbarer `INVALID_TRACK`-Check nach der Bounds-Prüfung und unerreichbare Mode-Prüfung im Kandidatenpfad.
- Abgedeckt: Validierungen, Kandidatenfehler, Render-/Verify-Fehler, Replay, Apply-Races, Adopt/Dismiss-Fehler, Default-Namen, Namespace und Dispatch.
