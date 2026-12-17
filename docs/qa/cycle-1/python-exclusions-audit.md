# Python-Exklusions-Audit (Cycle 1, 17.12.2026)

## Ergebnis

- Full-34: **10951/10951 Statements (100,00 %), 4616/4616 Branches (100,00 %), 39/39 Dateien.**
- Exklusionen von **54 auf 20** reduziert.
- Neu abgedeckt und aus den Pragmas entfernt: Reader-Thread (`__main__`), defensiver Batch-Tick-DB-Fallback, Rendering-Stagingkonflikt, `StoreError.__repr__`, unlesbarer Projektroot, SQLite-Versionsparser, korruptes Receipt, `_ConnProxy`-Delegation und `_create_in_temp`.
- Tests: `test_exclusions_edges.py` (4) plus Batch-Tick-DB-Fall (1), zusammen 5 Tests; Nachweis in [python-exclusions-tests.txt](python-exclusions-tests.txt).

## Verbleibende 20 Exklusionen

| Datei:Zeilen | Anzahl | Grund | Einordnung |
|---|---:|---|---|
| `__main__.py:469,473,474` | 3 | Modul-Main-Guard (`freeze_support`, `sys.exit(main())`) | Nur bei Skriptstart aktiv; Servicepfade getestet. Befristete Ausnahme für Umgebungs-/Installationsprüfung in Plan 2. |
| `controller.py:36-39` | 4 | Optionaler `jsonschema`-Import-Fallback | Fehlende optionale Abhängigkeit; Doctor meldet FATAL. Umgebungsfall, kein Kernpfad. |
| `controller.py:396-397` | 2 | Optionaler `batch`-Import im Tick | Fehlende Moduldatei ist Umgebungs-/Installationsfehler; Tick bleibt lebendig. |
| `cuts.py:408-409` | 2 | `conn2.in_transaction is False` | Invariante: `mutate` beginnt eine Transaktion; kein erreichbarer Produktpfad innerhalb dieses Vertrags. |
| `recovery.py:42-48` | 7 | Optionaler `sha256_file`-Import-Fallback | Fehlende Moduldatei ist Umgebungs-/Installationsfehler; Recovery bleibt lauffähig. |
| `workers.py:558-559` | 2 | Modul-Main-Guard (`sys.exit(0)`) | Nur bei direktem Worker-Skriptstart; Worker-Protokollpfade getestet. |

**Summe: 20.** Alle übrigen 54 ursprünglichen Exklusionszeilen sind jetzt durch Tests abgedeckt. Die 20 verbleibenden Fälle sind Import-/Umgebungsfallbacks, eine Transaktionsinvariante und Modul-Main-Guards; sie werden in Plan 2 als Umgebungs-/Installationsblackspots erneut ausgeführt.
