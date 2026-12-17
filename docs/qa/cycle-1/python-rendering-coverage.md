# Gezielte Coverage `foley_engine/rendering.py` (Cycle 1, 17.12.2026)

- Ausführung: `.venv/Scripts/python.exe -B scripts/qa/run_python_coverage.py --label cycle1-rendering-final --replace --pytest-target engine/tests/test_rendering_edges.py`
- Ergebnis: **28 Tests bestanden**, Exit 0.
- `rendering.py`: **320/320 Statements, 144/144 Branches, 25/25 Funktionen (100 %)**.
- Fehlende Zeilen/Branches: keine.
- 2 ausgeschlossene Zeilen: `424, 425` (FileExistsError des Materialisierens; per pragma als defensiv markiert).
- Abgedeckt: Rezept-/Signal-/Trackvalidierung, Event-/Warn-Helfer, Namensnormalisierung/-reservierung inkl. Konflikt- und Guard-Pfad, DB-Parentauflösung mit allen Hash-/Pfad-/Zustandsfehlern, `_safe_relative`-/Projektpfadschutz, Parent-Auflösung, `render_slice`, Materialisierungs- und Verify-Fehler, `verify_artifact`-Vorprüfungen/Replay-Fehler, `persist_render_artifact`-Rollbacks (Sidecar, DB, partiell fehlende Zieldateien) sowie JSON-/Format-Fingerprint-Fehler.
