# QA Cycle 1 — Zwischenstand (2026-12-17, in Arbeit)

**Produktstand:** unverändert `6309dad…` / Paket `20261216-214157`. **Kein Produktcode geändert, kein neuer Build.** Ziel: Lücken aus der korrigierten Baseline schließen und dabei Defekte suchen. Vollständiger Cycle-1-Abschluss (Full Regression, Coverage, ggf. E2E/Paket) steht noch aus.

## Neue Tests
- **Python (24 neue Tests):**
  - `engine/tests/test_publication.py` — 19 Tests für `lib/verify_members.py` und `lib/publication.py` (ZIP-Validierung, Namens-/Größen-/Hash-/Modus-/Verschlüsselungsprüfung, Ordnerprüfung, No-Replace-Publish, Klassifizierung, Gesamtablauf).
  - `engine/tests/test_policy.py` — 5 Tests für `lib/policy.py` (`can_export`-Wahrheitstabelle, Wilson-Untergrenze und ungültige Evidenz).
- **Node (55 neue Tests, insgesamt 87):**
  - `request_ast.test.mjs` — 23 Tests: Kit-Referenzfälle, echte remark/GFM-Integration, alle Parserfehlercodes, AST-/Request-Limits, Warnungsdedup.
  - Portierte Kit-Referenztests für `range.mjs`, `player.mjs`, `ui_helpers.test.mjs` (`media_adapter`, `player`, `keymap`), `media_registry.mjs` — 24 Tests.
  - `rpc_client.test.mjs` + lokaler `rpc_fixture.mjs` — 8 Tests für JSONL-Korrelation, Timeout, Backpressure, Crash, Protokoll-/Frame-Fehler, ungültige Konfiguration.
  - Die Kit-Tests waren im Produkt zuvor nicht vorhanden; die Gemeinsamkeiten/Unterschiede der Implementierungen wurden vor der Übernahme geprüft.

## Ergebnisse (Zwischenstand)
- **Python:** Testdateien bestehen (24/24). Gezielte Coverage: `policy.py` 100 % Line; `publication.py` 94,31 % Line (fehlend nur POSIX-Zweig Zeilen 84–89) und 40 Branches mit 1 Partial; `verify_members.py` 96,63 % Line (3 Partial-Branches). Die vollständige Python-Regression besteht: **288 Tests, 284 bestanden, 4 übersprungen, Exit 0, 725,43 s** ([Log](python-full.txt)). Die vollständige Cycle-1-Gesamtcoverage steht noch aus.
- **Node:** **87/87 Tests bestehen**, Exit 0, 8.794,163 ms. Produktionsmodule: `bridge.mjs` 86,99/55,52/85,00 %; `import_windows.mjs` 97,22/82,93/100 %; `keymap.mjs` 100/84,44/100 %; `media_adapter.mjs` 100/74,36/93,33 %; `media_registry.mjs` 100/79,17/86,67 %; `player.mjs` 98,11/83,87/100 % (Zeile 51 offen); `range.mjs` 100/96,77/100 %; `request_ast.mjs` 100/96,49/100 %; `rpc_client.mjs` 97,48/88,36/81,82 % (Zeilen 115–117 offen). **Weiter ungemessen:** `main/index.mjs`, `preload/index.cjs`, Renderer und Skripte.
- **Produktdefekte:** in Cycle 1 bislang keine gefunden. Befunde sind bisher Mess-/Prozess- und Strukturbeobachtungen (siehe [QA_CAMPAIGN.md](../../QA_CAMPAIGN.md)).
- **Mess-/Prozess:** QA-01 (fehlende 5 Dateien) geschlossen; QA-02 (unwired Node-Helfer), QA-03 (nicht importierte lib-Dateien), QA-04 (D:-Speicherplatz) offen. Der neue Runner validierte 39/39 Dateien in gezielten Läufen; ein vollständiger Lauf mit absolutem Quellscan wurde wegen Laufzeit abgebrochen und die Baseline stattdessen exakt aus der 34-Datei-Messung plus fünf 0-%-Dateien ergänzt.

## Nächste Schritte
1. Vollständige Python-Regression und Cycle-1-Coverage nach den neuen Tests (Runner), Baseline-Delta dokumentieren.
2. `benchmark_calibration.py`, `calibration.py`, `calibration_sampling.py`, `source_copy.py` testen oder ihren Scope/Status begründet festlegen.
3. Node-Hauptmodule (`main/index.mjs`, `preload/index.cjs`) und verbleibende Branch-Lücken; danach Renderer-Coverage aufsetzen.
4. 54 Alt-Ausschlüsse auditieren; Vertrags-, Flow- und Spezialmatrizen beginnen.
5. Plan 1 erst nach gesättigter Coverage und zwei sauberen Zyklen abschließen; erst dann Plan 2 entwerfen.

## Artefakte
- [node-coverage.txt](node-coverage.txt) — Node-Gesamtprotokoll inkl. Coverage
- [python-new-tests.txt](python-new-tests.txt) — Python-Testprotokoll (24 Tests)
- [python-new-tests-coverage.txt](python-new-tests-coverage.txt) — gezielter Python-Coverage-Report
- [python-full.txt](python-full.txt) — vollständige Python-Regression (288 Tests, 284 bestanden, 4 übersprungen)
- [node-rpc-client-tests.txt](node-rpc-client-tests.txt) — RpcClient-Testprotokoll
