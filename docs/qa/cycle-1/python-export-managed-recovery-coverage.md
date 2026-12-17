# Teil-Coverage `export_managed.py` — Recovery (Cycle 1, 17.12.2026)

- Neue Datei `engine/tests/test_export_managed_recovery.py` mit **9 Tests**.
- Stand full-11: `export_managed.py` **932/967 Statements, 423/464 Branches**; noch **35 fehlende Zeilen** (Start-Callbacks, `_recover_finish`, `_recover_rollback`).
- Abgedeckt: Preview-from-Intent, Staged-Intact, Backup-Missing-Check, Publish-Resume (Retire/Foreign/Stage/Drift/Manifest), Recovery-Validierung/Stage-Fehler und Handle-Dispatch.
- Kein neuer Produktdefekt.