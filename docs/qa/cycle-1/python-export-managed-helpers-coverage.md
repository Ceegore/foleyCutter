# Teil-Coverage `export_managed.py` — Helfer (Cycle 1, 17.12.2026)

- Neue Datei `engine/tests/test_export_managed_helpers.py` mit **6 Tests**.
- Stand full-8: `export_managed.py` **798/974 Statements, 346/468 Branches**; noch **176 fehlende Zeilen** (Preview-/Start-/Materialize-/Publish-/Verify-/Recover-Pfade).
- Abgedeckt: Pfad-/UNC-/ADS-/Reparse-Validierung, `_is_reparse(_chain)`, `_ensure_*`, `_mkdir_private`, Same-Volume, `_validate_args`, unfinished intent und `_actual_pair_state` inklusive Hash-/Existenzkonflikten.
- Kein neuer Produktdefekt.