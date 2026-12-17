# Gezielte Coverage kleiner Restmodule (Cycle 1, 17.12.2026)

- Ausführung: `.venv/Scripts/python.exe -B scripts/qa/run_python_coverage.py --label cycle1-smalllibs-3 --replace --pytest-target engine/tests/test_small_libs_edges.py engine/tests/test_pcm.py engine/tests/test_formats.py`
- Zielmodule im Gesamtlauf (cycle1-full-2): `lib/dsp.py`, `lib/features.py`, `lib/features_validate.py`, `lib/waveform.py`, `lib/rpc.py`, `lib/publication.py` jeweils **100 % Line/Branch/Funktion**, 0 Exklusionen.
- Neue Datei `engine/tests/test_small_libs_edges.py` mit **7 Tests**.
- Entfernte tote Zeile: unerreichbarer `BIT_DEPTH`-Fallback in `dsp.pcm_bytes`.
- Gesamtstand (full-2, 39/39 Dateien): **9470/10935 Statements (86,60 %), 3636/4632 Branches (78,50 %)**, 1465 fehlende Zeilen, 996 fehlende Branches, 54 Exklusionen.