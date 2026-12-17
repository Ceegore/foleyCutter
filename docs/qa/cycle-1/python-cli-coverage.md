# Gezielte Coverage `foley_engine/__main__.py` (Cycle 1, 17.12.2026)

- Ausführung: `.venv/Scripts/python.exe -B scripts/qa/run_python_coverage.py --label cycle1-cli-final --replace --pytest-target engine/tests/test_cli.py`
- Ergebnis: **64/64 Tests bestanden** (`.local/qa/coverage/cycle1-cli-final/`), Exit 0.
- `__main__.py`: **292/292 Statements, 58/58 Branches, 20/20 Funktionen, 3/3 Klassen** (100 %).
- Fehlende Zeilen: keine; fehlende Branches: keine.
- 19 Zeilen sind derzeit als Ausschluss markiert: `174, 175, 176, 177, 178, 179, 180, 181, 182, 183, 184, 185, 186, 187, 188, 189, 469, 473, 474`.
- Funktionen (laut `function-coverage.json`): statements=292, covered_lines=292, branches=58, covered_branches=58, functions=20, covered_functions=20, classes=3, covered_classes=3.
- Enthalten ist ein echter Subprozess-Test von `python -m foley_engine doctor`; Controller-/Batch-Pfade werden mit Fakes und echten stdio-Fake-Streams getestet.

Die 19 Ausschlüsse (u. a. `_StdinReader.run` und Entry-Point-Guard) sind noch nicht abschließend auditiert; siehe QA-Plan Abschnitt Ausschlussrichtlinie.
