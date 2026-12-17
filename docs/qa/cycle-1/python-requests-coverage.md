# Gezielte Coverage `foley_engine/requests.py` (Cycle 1, 17.12.2026)

- Ausführung: `.venv/Scripts/python.exe -B scripts/qa/run_python_coverage.py --label cycle1-requests-final --replace --pytest-target engine/tests/test_requests.py engine/tests/test_requests_edges.py`
- Ergebnis: **76/76 Tests bestanden**, Exit 0 (28 bestehende + 53 neue Edge-Tests, 5 neue Parser-Fälle inklusive B82-Regression).
- `requests.py`: **727/727 Statements, 346/346 Branches, 46/46 Funktionen (100 %)**, 0 Exklusionen.
- Fehlende Zeilen/Branches: keine.
- Abgedeckt: Parser (JSON/AST/TXT, alle Labelzweige, Limits, Fehlercodes), B82-Schutz gegen Labels ohne ID, Helfer/Kanonisierung/Spaltenmigration, Commit-CAS/Duplikate/BAD_BASE_NAME, Assign/Bulk-Fehler und Apply-Pfade, Mapping-Helfer, List-Zähler, Candidate-Zeilen, Naming-Format/-Preview/-Apply inklusive Konflikt- und Stale-Pfade.
- B82: TXT-Labels wie `Filename`, `Loop`, `Scope` oder `Quellen` ohne vorherige ID lieferten früher `IndexError`; seit dem Fix liefern sie `BAD_REQUEST`. Der unerreichbare Nachlaufzweig `warnings.append("UNKNOWN_LABEL")` wurde entfernt.
