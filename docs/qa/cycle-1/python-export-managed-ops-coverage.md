# Teil-Coverage `export_managed.py` — Operationen (Cycle 1, 17.12.2026)

- Neue Datei `engine/tests/test_export_managed_ops.py` mit **5 Tests**; zusammen mit den Helfer-Tests **11 Tests**.
- Stand full-9: `export_managed.py` **837/967 Statements, 369/464 Branches**; noch **130 fehlende Zeilen** (Preview-/Start-/Publish-/Recovery-Pfade).
- Abgedeckt: Materialize-Fehler (Kollision, Verify, Staging, Drift, Namensbindung), Stage-Größe/-Hash/-Unexpected, Backup-Kollision/Missing/Drift, No-Replace (TARGET_EXISTS/POSIX-Link), Zielverifikation (fehlend/ungültig/Run-Mismatch/Drift/Member/Size/Hash).
- Entfernte tote Materialize-Zweige: unerreichbare Delta-Unchanged-Prüfung und unerreichbare Sidecar-Kollision (nach Audio-Namensprüfung).
- Kein neuer Produktdefekt.