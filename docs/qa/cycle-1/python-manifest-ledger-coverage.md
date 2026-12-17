# Gezielte Coverage `manifest.py` / `ledger.py` (Cycle 1, 17.12.2026)

- Neue Dateien `engine/tests/test_manifest_edges.py` (**6 Tests**) und `engine/tests/test_ledger_edges.py` (**7 Tests**), zusammen **13 Tests**.
- Im Gesamtlauf full-7: `manifest.py` **173/173 Statements, 60/60 Branches**, `ledger.py` **146/146 Statements, 58/58 Branches** (jeweils 100 %), 0 Exklusionen.
- Abgedeckt: Manifest-Mitglieds-/Pair-/Set-/Parse-/Serialize-/Entry-/Root-Validierung und Expected-Members; Ledger-Payload-/Typ-/Größen-/Decode-/Target-/Transition-/Intent-/Pending-/Lineage-/Baseline-Fehler.
- Kein neuer Produktdefekt.