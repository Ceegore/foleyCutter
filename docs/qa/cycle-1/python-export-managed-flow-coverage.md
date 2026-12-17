# Teil-Coverage `export_managed.py` — Preview/Start/Publish (Cycle 1, 17.12.2026)

- Neue Dateien `engine/tests/test_export_managed_flow.py` (**2 Tests**) und `engine/tests/test_export_managed_publish.py` (**4 Tests**), zusammen **6 Tests**.
- Stand full-10: `export_managed.py` **867/967 Statements, 388/464 Branches**; noch **100 fehlende Zeilen** (Start-Callbacks, Recovery, Handle-Dispatch).
- Abgedeckt: Preview-Selektion/Conflict/Renamed/Name-Collision/Retention, Start-Validierung/Pending/Volume-Mismatch, Publish-Foreign/Old-Hash/Retired-Collision/Drift/Manifest-Fehler.
- Kein neuer Produktdefekt.