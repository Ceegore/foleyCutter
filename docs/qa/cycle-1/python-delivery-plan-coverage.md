# Teil-Coverage `delivery.py` — Plan/Receipt/Verify-Export (Cycle 1, 17.12.2026)

- Neue Datei `engine/tests/test_delivery_plan.py` mit **6 Tests**.
- Stand full-16: `delivery.py` **1059/1200 Statements, 445/528 Branches**; noch **141 fehlende Zeilen** (Start-/Rest-Verify-/Recovery-Pfade).
- Abgedeckt: Build-Plan, Lookup-Receipt (DB/JSON/Run/State/Name), Cleanup, Materialize-Plan, Stage-Liste, Same-Volume/Publish-No-Replace (NT/POSIX), Verify-Export und Folder-Manifest-Fehler.
- Kein neuer Produktdefekt.