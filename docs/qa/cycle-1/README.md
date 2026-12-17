# QA Cycle 1 — Zwischenstand (2026-12-17, in Arbeit)

**Produktstand:** Quellstand `64a1f37…` (B81-Bridge-Fix in `af8de03…`, B82-Request-Parser-Fix, Library-Cleanup, B83-Editor-Commit-Replay-Fix, Segment-Cleanup, DSP-Cleanup, Export-Managed-Cleanup, Delivery-Cleanup); letzter Standard-Produktbuild `20261216-214157` (B80). Sauberer QA-Verifikationsbuild auf D:: `D:\Projects\FoleyCutter\foley-sound-studio\out\Studio-Windows-x64-20261217-063231` (B83), installiert unter `D:\Projects\FoleyCutter\Studio-Test-20261217-063231`; der B82-Build `20261217-050111` bleibt ebenfalls auf D:. Der frühere B81-QA-Build und alle C:-QA-Bestände wurden entfernt, der B81-Fix ist im B82/B83-Paket enthalten (nicht in den Produkt-Release-Dokumenten). Kein Release, kein Push. Ziel: Lücken aus der korrigierten Baseline schließen und Defekte suchen. Vollständiger Cycle-1-Abschluss (Full Coverage, übrige Flows) steht noch aus.

## Neue Tests
- **Python (543 neue Tests):**
- **Python-Delivery-Final (14 neue Tests):**
  - `engine/tests/test_delivery_start.py` (**3 Tests**), `test_delivery_staging.py` (**3 Tests**), `test_delivery_recovery.py` (**4 Tests**) und `test_delivery_recover.py` (**4 Tests**) — Start-Fehler, Staging-State, Recovery-Klassifikation/-Aktionen.
- **Python-Delivery-Verify (4 neue Tests):**
  - `engine/tests/test_delivery_verify.py` — 4 Tests für Folder-Issues, ZIP-Limits/CRC/No-Manifest/Compression/Member/Unreadable und ZIP-Lesefehler.
- **Python-Delivery-Plan/Receipt/Verify-Export (6 neue Tests):**
  - `engine/tests/test_delivery_plan.py` — 6 Tests für Build-Plan, Receipt-Lookup, Cleanup, Materialize-Plan, Stage-Liste, Same-Volume/Publish-No-Replace und Verify-Export/Folder.
- **Python-Delivery-Status/Preview (4 neue Tests):**
  - `engine/tests/test_delivery_preview.py` — 4 Tests für Status-/Handle-Fehler, Managed-Routing, Ledger-Korruption, Item-/Pair-Exceptions und Namenskollisionen.
- **Python-Delivery-Pair (4 neue Tests):**
  - `engine/tests/test_delivery_pair.py` — 4 Tests für Pair-Resolution, Sidecar-/Channel-Lesen, Delta-Klassifikation und Baseline-State (Folder/ZIP/Fehler).
- **Python-Delivery-Helfer (7 neue Tests):**
  - `engine/tests/test_delivery_helpers.py` — 7 Tests für Pfad-/Reparse-/Datei-/Target-Validierung, Library-Detail, Warning-IDs, Review/QCs, Format-Policy, Zip-/Preview-Args, Blocked- und Relative-Pfade.
- **Python-Export-Managed-Final (11 neue Tests):**
  - `engine/tests/test_export_managed_callbacks.py` (**5 Tests**) und `engine/tests/test_export_managed_rollback.py` (**6 Tests**) — Start-Callbacks, `_recover_finish`-Manifest-/Blocked-Pfade, Rollback-Manifest-/Backup-/Restore-Pfade sowie Branch-Ergänzungen.
- **Python-Export-Managed-Recovery (9 neue Tests):**
  - `engine/tests/test_export_managed_recovery.py` — 9 Tests für Preview-from-Intent, Staged-Intact, Backup-Missing-Check, Publish-Resume, Recovery-Validierung/Stage-Fehler und Handle-Dispatch.
- **Python-Export-Managed-Flow/Publish (6 neue Tests):**
  - `engine/tests/test_export_managed_flow.py` (**2 Tests**) und `engine/tests/test_export_managed_publish.py` (**4 Tests**) — Preview-Selektion/Conflict/Renamed/Collision/Retention, Start-Validierung/Pending/Volume-Mismatch, Publish-Foreign/Drift/Manifest-Fehler.
- **Python-Export-Managed-Operations (5 neue Tests):**
  - `engine/tests/test_export_managed_ops.py` — 5 Tests für Materialize-Fehler, Stage-Verifikation, Backup-Fehler, No-Replace (NT/POSIX) und Zielverifikation.
- **Python-Export-Managed-Helfer (6 neue Tests):**
  - `engine/tests/test_export_managed_helpers.py` — 6 Tests für Pfad-/UNC-/ADS-/Reparse-Validierung, `_ensure_*`, `_mkdir_private`, Same-Volume, `_validate_args`, unfinished intent und `_actual_pair_state`.
- **Python-Manifest/Ledger-Edge (13 neue Tests):**
  - `engine/tests/test_manifest_edges.py` (**6 Tests**) und `engine/tests/test_ledger_edges.py` (**7 Tests**) — Manifest-Mitglieds-/Pair-/Set-/Parse-/Serialize-/Entry-/Root-Pfade sowie Ledger-Payload-/Decode-/Target-/Transition-/Intent-/Lineage-/Baseline-Pfade.
- **Python-Request-Plan/Contracts-Edge (15 neue Tests):**
  - `engine/tests/test_request_plan_edges.py` (**7 Tests**) und `engine/tests/test_contracts_edges.py` (**8 Tests**) — Request-Normalisierung/Parsing/Mapping/Progress sowie strikte JSON-/Hash-/Tool-/Token-/Hint-/Preview-/Intervall-/Zeitpfade.
- **Python-Render-Lib-Edge (6 neue Tests):**
  - `engine/tests/test_render_lib_edges.py` — 6 Tests für Recipe-Validierung/Apply-Fehler, Quiet-/Channel-Cancel-Review sowie Parent-/Basename-/Encoded-/Materialize-/Verify-Fehler.
- **Python-Extras-Edge (6 neue Tests):**
  - `engine/tests/test_extras_edges.py` — 6 Tests für Keymap-/Settings-Validierung, Settings-Auswahl, Separator-Cancel, Kalibrierungsprofile, Dispatch-Randpfade und `_ProjectView`.
- **Python-Small-Libs-Edge (7 neue Tests):**
  - `engine/tests/test_small_libs_edges.py` — 7 Tests für `dsp`, `features`, `features_validate`, `waveform`, `rpc` und `publication` (Rand-/Fehlerpfade, POSIX-Publish-Zweig).
- **Python-Segment-Edge (18 neue Tests):**
  - `engine/tests/test_segment_edges.py` — 18 Tests für Repair-Run/Pulse, Build-Event-Grenzen, Spectral-/Texture-Pfade, Analyse-/Direct-/Propose-Validierung, Repair-/Boundary-Fallbacks, Chunked-Ownership/Duplikate/Exceptions, Stationary-Background sowie Repair-Tail-/Overlap-/Source-Start-Flags.
- **Python-Controller-Edge (21 neue Tests):**
  - `engine/tests/test_controller_edges.py` — 21 Tests für Contract-/Shared-Loader, Validator- und Tools-Konfiguration, Controller-Konstruktion/Dispatch/Lifecycle, Doctor, Projekt-Lifecycle, Extra-Contract-Discovery, `build_controller` und `verify_export_dir`.
- **Python-Cuts-Edge (22 neue Tests):**
  - `engine/tests/test_cuts_edges.py` — 22 Tests für Editor-Commit-Validierung/Kandidatenfehler/Rendererfehler, **B83-Replay**, Apply-Races, Proposal-Adopt/Dismiss-Fehler, Default-Namen, Namespace und Dispatch.
- **Python-Library-Edge (26 neue Tests):**
  - `engine/tests/test_library_edges.py` — 26 Tests für Katalog/Detail/Filter, Medien-Info/PCM-Peaks (RIFF/RF64, Sidecar-Fehler), Editor-Draft-Validierung/Insert/Update/Reset, Pfad-/Kanonisierungs-/DTO-Fehler und Safe-Join-Escape.
- **Python-Requests-Edge (54 neue Tests):**
  - `engine/tests/test_requests_edges.py` — 54 Tests für Parser (JSON/AST/TXT, Limits, Fehlercodes, B82-Schutz), Helfer/Kanonisierung/Spaltenmigration, Commit-/Assign-/Bulk-Fehler, `_apply_single_mapping`, List-Zähler, `_active_candidate_rows`, Naming-Format/-Preview/-Apply inklusive Stale-/Konflikt-Pfaden.
- **Python-Scheduler-Edge (14 neue Tests):**
  - `engine/tests/test_scheduler_edges.py` — 14 Tests für Schätzformeln/Untergrenzen, Test-Hooks, Disk-Minimum, RAM-/Disk-Plattformpfade (Windows/POSIX/Fallback), Reservierung, Workerslots, RAM-Ceiling, Admission-Matrix (CPU/RAM/ML/Disk) und Release-Matrix samt Exact-Preference und Null-Aktiv-Fall.
- **Python-Rendering-Edge (28 neue Tests):**
  - `engine/tests/test_rendering_edges.py` — 28 Tests für Rezept-/Signal-/Trackvalidierung, Warn-/Namenshelfer, Namensreservierungskonflikte inkl. Guard-Pfad, DB-Parentauflösung mit Hash-/Pfad-/Zustandsfehlern, Projektpfadschutz, Parent-Auflösung, `render_slice`, Materialisierungs-/Verify-/Persistenzfehler inkl. Sidecar-, DB- und partieller Datei-Rollbacks, JSON-/Format-Fingerprint.
- **Python-Worker-Edge (32 neue Tests):**
  - `engine/tests/test_workers_edges.py` — 32 Tests für Worker-State, Signal-/Sidecar-/Hash-/Formatprüfung, Event-Zusammenfassung, `_run`/`_run_task_safe`/`analyze_task`, JSON-Senden/-Parsen, Proc-/Poll-/Read-Helfer, Worker-Loop-Protokoll inkl. Fehler/Limits, Spawn-Kontext-/Prozess-/Pipe-Fehlerpfade, `send_task`/`send_bye`/`_priority_bonus`.
- **Python-Store-Edge (44 neue Tests):**
  - `engine/tests/test_store_edges.py` — 44 Tests für Reparse-/UNC-/ADS-Pfade, Windows-Lockattribute und POSIX-Lock-Simulation, SQLite-Integritätsgate, Kanonisierungstypen/-tiefe/-JSON-Fehler, Create/Open/Backup/Mutate-/Transaktions-/DB-Helfer-Fehlerpfade, Lock-Release, Claim-/Cleanup-Verhalten und Epoch-Fehler.
- **Python-Recovery (24 neue Tests):**
  - `engine/tests/test_recovery.py` — 24 Tests für Journal-Lebenszyklus, atomare Writes/Reads, Journal-Filter, Audio-/Sidecar-Scan, Quarantäne, `classify_pending` inkl. stale Jobs/Attempts/Batch-Zuständen, Adoption/Quarantäne/Missing, Row-Helfer, Lease-Matrix und Reconcile-Einstieg.
- **Python-CLI (64 neue Tests):**
  - `engine/tests/test_cli.py` — 64 Tests für `doctor`, `verify`, `batch` (inkl. Konfigurationsmatrix, Terminal-/Timeout-Pfade, Cleanup-Fehler), `controller`-Startfehler, `main`-Fehlerbehandlung, `_StdoutWriter`, `_StdinReader`, Methodenmap und `_run_controller_loop` (EOF, Requests, Framing-/Writer-/Reader-/Tick-/Signalfehler). Ein echter Subprozess-Test prüft `python -m foley_engine doctor`.
- **Python-Sicherheit/Publish (24 neue Tests):**
  - `engine/tests/test_publication.py` — 19 Tests für `lib/verify_members.py` und `lib/publication.py` (ZIP-Validierung, Namens-/Größen-/Hash-/Modus-/Verschlüsselungsprüfung, Ordnerprüfung, No-Replace-Publish, Klassifizierung, Gesamtablauf).
  - `engine/tests/test_policy.py` — 5 Tests für `lib/policy.py` (`can_export`-Wahrheitstabelle, Wilson-Untergrenze und ungültige Evidenz).
- **Python-Kalibrierung/Referenz (46 neue Tests):**
  - `test_calibration.py` (22 Tests, aus Kit `test_v28.py` + Ausstellungs-/Malformed-Zertifikatstests) für `calibration.py` und `calibration_sampling.py`.
  - `test_benchmark_calibration.py` (12 eigene Tests) für Matching, Toleranzen, Cluster-/Coverage-Kennzahlen und alle Fehlercodes.
  - `test_source_copy.py` (12 Tests, aus Kit `test_v18.py` + Grenzwert-/Mutationstests) für `source_copy.py`.
  - Gezielte Coverage: `calibration.py` 100 % Line/Branch, `benchmark_calibration.py` 99,18 % Line (Branch 82->78 offen), `calibration_sampling.py` 97,92 % Line (Branch 44->38 offen), `source_copy.py` 100 % Line/Branch, `policy.py` 100 %.
- **Node (61 neue Tests, insgesamt 93):**
  - `request_ast.test.mjs` — 23 Tests: Kit-Referenzfälle, echte remark/GFM-Integration, alle Parserfehlercodes, AST-/Request-Limits, Warnungsdedup.
  - Portierte Kit-Referenztests für `range.mjs`, `player.mjs`, `ui_helpers.test.mjs` (`media_adapter`, `player`, `keymap`), `media_registry.mjs` — 24 Tests.
  - `rpc_client.test.mjs` + lokaler `rpc_fixture.mjs` — 8 Tests für JSONL-Korrelation, Timeout, Backpressure, Crash, Protokoll-/Frame-Fehler, ungültige Konfiguration.
  - 6 zusätzliche Bridge-Tests: Ordnerdialog, Markdown-Fehlerpfade, Export-Verify/Status mit Tokens, Media-Fehlerzuordnung, Renderer-Reset und **B81-Regression** (17 Ordner).
  - Die Kit-Tests waren im Produkt zuvor nicht vorhanden; die Gemeinsamkeiten/Unterschiede der Implementierungen wurden vor der Übernahme geprüft.

## Ergebnisse (Zwischenstand)
- **Python:** 543 neue Tests bestehen (24 Publication/Policy + 46 Kalibrierung/Source-Copy/Benchmark + 64 CLI + 24 Recovery + 44 Store-Edge + 32 Worker-Edge + 28 Rendering-Edge + 14 Scheduler-Edge + 54 Requests-Edge + 26 Library-Edge + 22 Cuts-Edge + 21 Controller-Edge + 18 Segment-Edge + 7 Small-Libs-Edge + 6 Extras-Edge + 6 Render-Lib-Edge + 7 Request-Plan-Edge + 8 Contracts-Edge + 6 Manifest-Edge + 7 Ledger-Edge + 6 Export-Managed-Helper + 5 Export-Managed-Operations + 2 Export-Managed-Flow + 4 Export-Managed-Publish + 9 Export-Managed-Recovery + 11 Export-Managed-Final + 7 Delivery-Helper + 4 Delivery-Pair + 4 Delivery-Preview + 6 Delivery-Plan + 4 Delivery-Verify + 14 Delivery-Final). **Gesamtstand full-18 (39/39 Dateien): 10218/10926 Statements (93,52 % Line), 4154/4626 Branches (89,80 %), 54 Exklusionen** ([Gesamtbeleg](python-full-coverage.md)). `delivery.py` ist **1198/1198 Statements, 526/526 Branches = 100 %**, 0 Exklusionen, Funktionen 100 % ([Final-Beleg](python-delivery-final-coverage.md)). `export_managed.py` ist **967/967 Statements, 464/464 Branches = 100 %**, 0 Exklusionen, Funktionen 100 % ([Final-Beleg](python-export-managed-final-coverage.md)). Gezielte Coverage: `manifest.py` **173/173 Statements, 60/60 Branches**, `ledger.py` **146/146 Statements, 58/58 Branches** (jeweils 100 %, Funktionen 100 %; [Manifest/Ledger-Beleg](python-manifest-ledger-coverage.md)); `lib/request_plan.py` **124/124 Statements, 84/84 Branches**, `lib/contracts.py` **184/184 Statements, 88/88 Branches** (jeweils 100 %, Funktionen 100 %; [Request/Contracts-Beleg](python-request-plan-contracts-coverage.md)); `lib/render_recipe.py` **106/106 Statements, 56/56 Branches**, `lib/render_media.py` **100/100 Statements, 36/36 Branches** (jeweils 100 %; [Render-Lib-Beleg](python-render-lib-coverage.md)); `extras.py` **186/186 Statements, 82/82 Branches (100 %)** ([Extras-Beleg](python-extras-coverage.md)); `lib/dsp.py`, `lib/features.py`, `lib/features_validate.py`, `lib/waveform.py`, `lib/rpc.py`, `lib/publication.py` jeweils **100 % Line/Branch/Funktion** ([Small-Libs-Beleg](python-small-libs-coverage.md)); `lib/segment.py` **489/489 Statements, 240/240 Branches, 15/15 Funktionen (100 %; 0 Exklusionen)** ([Beleg](python-segment-coverage.md)); `controller.py` **450/450 Statements, 182/182 Branches, 42/42 Funktionen, 1/1 Klasse (100 %; 6 bestehende `pragma: no cover`-Zeilen)** ([Beleg](python-controller-coverage.md)); `cuts.py` **406/406 Statements, 190/190 Branches, 26/26 Funktionen (100 %; 2 bestehende `pragma: no cover`-Zeilen; B83)** ([Beleg](python-cuts-coverage.md)); `library.py` **455/455 Statements, 226/226 Branches, 27/27 Funktionen (100 %; 0 Exklusionen)** ([Beleg](python-library-coverage.md)); `requests.py` **727/727 Statements, 346/346 Branches, 46/46 Funktionen (100 %; 0 Exklusionen)** ([Beleg](python-requests-coverage.md)); `scheduler.py` **207/207 Statements, 52/52 Branches, 22/22 Funktionen (100 %; keine Exklusionen)** ([Beleg](python-scheduler-coverage.md)); `rendering.py` **320/320 Statements, 144/144 Branches, 25/25 Funktionen (100 %; 2 Exklusionen)** ([Beleg](python-rendering-coverage.md)); `workers.py` **327/327 Statements, 94/94 Branches, 25/25 Funktionen (100 %; 2 Exklusionen)** ([Beleg](python-workers-coverage.md)); `store.py` **479/479 Statements, 39/39 Funktionen, 4/4 Klassen (100 %), Branches 175/176** (unerreichbarer Branch `[675,677]`; 14 Exklusionen; [Beleg](python-store-coverage.md)); `policy.py` 100 % Line; `publication.py` 94,31 % Line (fehlend nur POSIX-Zweig Zeilen 84–89) und 40 Branches mit 1 Partial; `verify_members.py` 96,63 % Line (3 Partial-Branches); `calibration.py` 100 % Line/Branch; `calibration_sampling.py` 97,92 % Line (Branch 44->38 offen); `benchmark_calibration.py` 99,18 % Line (Branch 82->78 offen); `source_copy.py` 100 % Line/Branch; `__main__.py` **292/292 Statements, 58/58 Branches, 20/20 Funktionen (100 % gemessen; 19 Ausschlusszeilen offen)** ([Beleg](python-cli-coverage.md)); `recovery.py` **250/250 Statements, 78/78 Branches, 21/21 Funktionen (100 % gemessen; 7 Fallback-Exklusionen)** ([Beleg](python-recovery-coverage.md)). Die vollständige Python-Regression besteht: **807 Tests, 803 bestanden, 4 übersprungen, Exit 0, 485,25 s (Coverage-Lauf)** ([Log](python-full.txt)). Die vollständige Cycle-1-Gesamtcoverage steht noch aus.
- **Node:** **93/93 Tests bestehen**, Exit 0, 2.887,683 ms. Produktionsmodule: `bridge.mjs` 97,56/61,29/97,50 %; `import_windows.mjs` 100/92,11/100 %; `keymap.mjs` 100/84,44/100 %; `media_adapter.mjs` 100/74,36/93,33 %; `media_registry.mjs` 100/79,17/86,67 %; `player.mjs` 98,11/83,87/100 % (Zeile 51 offen); `range.mjs` 100/96,77/100 %; `request_ast.mjs` 100/95,61/100 %; `rpc_client.mjs` 97,48/88,36/81,82 % (Zeilen 115–117 offen). **Weiter ungemessen:** `main/index.mjs`, `preload/index.cjs`, Renderer und Skripte.
- **B81 (Mittel, behoben und installiert verifiziert):** `import.preview` mit mehr als 16 ausgewählten Ordnern scheiterte am echten RPC-Vertrag mit `SCHEMA_VIOLATION` (`file_limit`). Die Bridge aktiviert Ordnermodus-Paging jetzt nur für `import.commit`; 17 Ordner werden bei der Vorschau in 16+1 Pfade zerlegt. Regressionstest und Bestätigung mit echtem `rpc.json` bestehen. Sauberes QA-Paket `20261217-031453` (Hash `b7eb784d…`) auf C: installiert; installierte Bridge-Realprüfung, E2E (35 Schritte, 0 Fehler), Doctor positiv/negativ und Export-Verify sind grün. Der erste Build `20261217-030012` enthielt ungewollt `coverage` und wurde ersetzt; siehe QA-05 im [Kampagnenprotokoll](../../QA_CAMPAIGN.md).
- **B82 (Mittel, behoben und installiert verifiziert):** TXT-Labels ohne vorherige Request-ID (`Filename`, `Loop`, `Scope`, `Quellen`, `Label`, `Prompt`, `Target_description`) lösten einen `IndexError` aus. Sie liefern jetzt `BAD_REQUEST`; ein unerreichbarer Parser-Zweig wurde entfernt. Sauberes QA-Paket `20261217-050111` (Manifest-SHA-256 `f196701a…`) auf D: installiert: installierter Parsercheck, E2E 35/35, Doctor positiv/negativ und Export-Verify grün. Details unter QA-06/B82 im [Kampagnenprotokoll](../../QA_CAMPAIGN.md).
- **B83 (Mittel, behoben und installiert verifiziert):** Ein Replay von `editor.commit` mit gleichem Mutation-Token warf `KeyError: 'dto'`. Fix: Fallback über `result.get("dto")`/`_fresh_dto_after_replay`. Sauberes QA-Paket `20261217-063231` (Manifest-SHA-256 `91415816…`) auf D: installiert: installierter Replaycheck, E2E 35/35, Doctor positiv/negativ und Export-Verify grün.
- **D:-Bereinigung:** Auf Nutzeranweisung wurden 42 alte Paketbauten, 38 alte Testinstallationen, `.local`-Testartefakte und zwei alte `.flow`-Installationen entfernt (≈97 GB frei); Standard-Build `214157`, r2 und B82-QA-Build blieben erhalten. Nach der B82-Verifikation wurden alle C:-QA-Bestände entfernt (Pakete/Installationen/E2E: 5,47 GB, QA-Caches 0,37 GB, Test-Temp 603,9 MB); B82 liegt jetzt vollständig auf D:.
- **D:-Speichergrenze:** Ein früherer E2E-Lauf mit Projekt auf D: blieb im Batch-Start bei `LÄUFT`/`queued` stehen. Ursache war kein Produktfehler, sondern `DISK_LOW` des Scheduler (2,5 GiB Mindestreserve bei ca. 200 MB frei auf D:). Nach der Bereinigung lief der B82-E2E direkt auf D: durch (35 Schritte, 101,409 s); der Batch-Scheduler bleibt korrekt.
- **Produktdefekte:** In Cycle 1 wurden B81, B82 und B83 gefunden und im Quellstand behoben; B82/B83 sind in sauberen QA-Paketen auf D: verifiziert, B81-Paket entfernt. Mess-/Prozess- und Strukturbeobachtungen stehen in [QA_CAMPAIGN.md](../../QA_CAMPAIGN.md).
- **Mess-/Prozess:** QA-01 (fehlende 5 Dateien) und QA-03 (nicht importierte lib-Dateien) geschlossen; QA-02 (unwired Node-Helfer) offen; QA-04 (D:-Speicherplatz) geschlossen durch D:-Bereinigung und Entfernen aller C:-QA-Reste. Der neue Runner validierte 39/39 Dateien in gezielten Läufen; die vollständige absolute Cycle-1-Gesamtcoverage steht wegen Laufzeit noch aus.

## Nächste Schritte
1. Vollständige Cycle-1-Gesamtcoverage mit dem Runner (Laufzeit optimieren), Baseline-Delta dokumentieren.
2. Große Restmodule `batch`, `ingest` schließen; danach `lib/media`, `review`, `loops`, `lib/provenance_p1`, Branch-Partials und Store-Exklusionsaudit; Branch-Partials in `calibration_sampling.py`/`benchmark_calibration.py`; unerreichbaren Store-Branch im Exklusions-Audit behandeln.
3. Node-Hauptmodule (`main/index.mjs`, `preload/index.cjs`) und verbleibende Branch-Lücken; danach Renderer-Coverage aufsetzen.
4. 54 Alt-Ausschlüsse auditieren; Vertrags-, Flow- und Spezialmatrizen beginnen.
5. Produkt-Release-Dokumente/Evidenz für die B81-/B82-QA-Builds aktualisieren oder für einen späteren Produktbuild bündeln; QA-02 (unwired Node-Helfer) klären.
6. Plan 1 erst nach gesättigter Coverage und zwei sauberen Zyklen abschließen; erst dann Plan 2 entwerfen.

## Artefakte
- [node-coverage.txt](node-coverage.txt) — Node-Gesamtprotokoll inkl. Coverage (93 Tests)
- [node-bridge-tests.txt](node-bridge-tests.txt) — erweiterte Bridge-Tests inkl. B81-Regression
- [python-new-tests.txt](python-new-tests.txt) — Python-Testprotokoll Publication/Policy (24 Tests)
- [python-new-tests-coverage.txt](python-new-tests-coverage.txt) — gezielter Python-Coverage-Report Publication/Policy
- [python-calibration-tests.txt](python-calibration-tests.txt) — Python-Testprotokoll Kalibrierung/Source-Copy/Benchmark (51 Tests inkl. Policy)
- [python-full.txt](python-full.txt) — vollständige Python-Regression/Coverage-Lauf (728 Tests, 724 bestanden, 4 übersprungen)
- [python-requests-tests.txt](python-requests-tests.txt) — Request-Edge-Testprotokoll (54 neue, insgesamt 76 Request-Tests)
- [python-requests-coverage.md](python-requests-coverage.md) — gezielter `requests.py`-Coveragebeleg (100 %, B82)
- [python-library-tests.txt](python-library-tests.txt) — Library-Edge-Testprotokoll (26 Tests)
- [python-library-coverage.md](python-library-coverage.md) — gezielter `library.py`-Coveragebeleg (100 %)
- [python-cuts-tests.txt](python-cuts-tests.txt) — Cuts-Edge-Testprotokoll (22 Tests)
- [python-cuts-coverage.md](python-cuts-coverage.md) — gezielter `cuts.py`-Coveragebeleg (100 %, B83)
- [python-controller-tests.txt](python-controller-tests.txt) — Controller-Edge-Testprotokoll (21 Tests)
- [python-controller-coverage.md](python-controller-coverage.md) — gezielter `controller.py`-Coveragebeleg (100 %)
- [python-segment-tests.txt](python-segment-tests.txt) — Segment-Edge-Testprotokoll (18 Tests)
- [python-segment-coverage.md](python-segment-coverage.md) — gezielter `lib/segment.py`-Coveragebeleg (100 %)
- [python-small-libs-tests.txt](python-small-libs-tests.txt) — Small-Libs-Testprotokoll (7 Tests)
- [python-small-libs-coverage.md](python-small-libs-coverage.md) — Coveragebeleg `dsp`/`features`/`features_validate`/`waveform`/`rpc`/`publication` (100 %)
- [python-extras-tests.txt](python-extras-tests.txt) — Extras-Testprotokoll (6 Tests)
- [python-extras-coverage.md](python-extras-coverage.md) — Coveragebeleg `extras.py` (100 %)
- [python-render-lib-tests.txt](python-render-lib-tests.txt) — Render-Lib-Testprotokoll (6 Tests)
- [python-render-lib-coverage.md](python-render-lib-coverage.md) — Coveragebeleg `render_recipe.py`/`render_media.py` (100 %)
- [python-request-plan-contracts-tests.txt](python-request-plan-contracts-tests.txt) — Request-Plan/Contracts-Testprotokoll (15 Tests)
- [python-request-plan-contracts-coverage.md](python-request-plan-contracts-coverage.md) — Coveragebeleg `request_plan.py`/`contracts.py` (100 %)
- [python-manifest-ledger-tests.txt](python-manifest-ledger-tests.txt) — Manifest/Ledger-Testprotokoll (13 Tests)
- [python-manifest-ledger-coverage.md](python-manifest-ledger-coverage.md) — Coveragebeleg `manifest.py`/`ledger.py` (100 %)
- [python-export-managed-helpers-tests.txt](python-export-managed-helpers-tests.txt) — Export-Managed-Helfer-Testprotokoll (6 Tests)
- [python-export-managed-helpers-coverage.md](python-export-managed-helpers-coverage.md) — Teil-Coveragebeleg `export_managed.py` (Helfer)
- [python-export-managed-ops-tests.txt](python-export-managed-ops-tests.txt) — Export-Managed-Operations-Testprotokoll (11 Tests gesamt)
- [python-export-managed-ops-coverage.md](python-export-managed-ops-coverage.md) — Teil-Coveragebeleg `export_managed.py` (Operationen)
- [python-export-managed-flow-tests.txt](python-export-managed-flow-tests.txt) — Export-Managed-Flow/Publish-Testprotokoll (6 Tests)
- [python-export-managed-flow-coverage.md](python-export-managed-flow-coverage.md) — Teil-Coveragebeleg `export_managed.py` (Flow/Publish)
- [python-export-managed-recovery-tests.txt](python-export-managed-recovery-tests.txt) — Export-Managed-Recovery-Testprotokoll (9 Tests)
- [python-export-managed-recovery-coverage.md](python-export-managed-recovery-coverage.md) — Teil-Coveragebeleg `export_managed.py` (Recovery)
- [python-export-managed-final-tests.txt](python-export-managed-final-tests.txt) — Export-Managed-Final-Testprotokoll (11 Tests)
- [python-export-managed-final-coverage.md](python-export-managed-final-coverage.md) — Coveragebeleg `export_managed.py` (100 %)
- [python-delivery-helpers-tests.txt](python-delivery-helpers-tests.txt) — Delivery-Helfer-Testprotokoll (7 Tests)
- [python-delivery-helpers-coverage.md](python-delivery-helpers-coverage.md) — Teil-Coveragebeleg `delivery.py` (Helfer)
- [python-delivery-pair-tests.txt](python-delivery-pair-tests.txt) — Delivery-Pair-Testprotokoll (11 Tests gesamt)
- [python-delivery-pair-coverage.md](python-delivery-pair-coverage.md) — Teil-Coveragebeleg `delivery.py` (Pair)
- [python-delivery-preview-tests.txt](python-delivery-preview-tests.txt) — Delivery-Status/Preview-Testprotokoll (4 Tests)
- [python-delivery-preview-coverage.md](python-delivery-preview-coverage.md) — Teil-Coveragebeleg `delivery.py` (Status/Preview)
- [python-delivery-plan-tests.txt](python-delivery-plan-tests.txt) — Delivery-Plan-Testprotokoll (6 Tests)
- [python-delivery-plan-coverage.md](python-delivery-plan-coverage.md) — Teil-Coveragebeleg `delivery.py` (Plan/Receipt/Verify-Export)
- [python-delivery-verify-tests.txt](python-delivery-verify-tests.txt) — Delivery-Verify-Testprotokoll (4 Tests)
- [python-delivery-verify-coverage.md](python-delivery-verify-coverage.md) — Teil-Coveragebeleg `delivery.py` (Verify)
- [python-delivery-final-tests.txt](python-delivery-final-tests.txt) — Delivery-Final-Testprotokoll (14 Tests)
- [python-delivery-final-coverage.md](python-delivery-final-coverage.md) — Coveragebeleg `delivery.py` (100 %)
- [python-full-coverage.md](python-full-coverage.md) — Gesamtcoverage-Snapshot (full-18, 93,52 % Line / 89,80 % Branch)
- [python-cli-tests.txt](python-cli-tests.txt) — CLI-Testprotokoll (64 Tests)
- [python-cli-coverage.md](python-cli-coverage.md) — gezielter `__main__.py`-Coveragebeleg (100 % gemessen)
- [python-recovery-tests.txt](python-recovery-tests.txt) — Recovery-Testprotokoll (24 Tests)
- [python-recovery-coverage.md](python-recovery-coverage.md) — gezielter `recovery.py`-Coveragebeleg (100 % gemessen)
- [python-store-tests.txt](python-store-tests.txt) — Store-Edge-Testprotokoll (44 Tests)
- [python-store-coverage.md](python-store-coverage.md) — gezielter `store.py`-Coveragebeleg (100 % Line/Funktion/Klasse, 175/176 Branches)
- [python-workers-tests.txt](python-workers-tests.txt) — Worker-Edge-Testprotokoll (32 Tests)
- [python-workers-coverage.md](python-workers-coverage.md) — gezielter `workers.py`-Coveragebeleg (100 % Line/Branch/Funktion)
- [python-rendering-tests.txt](python-rendering-tests.txt) — Rendering-Edge-Testprotokoll (28 Tests)
- [python-rendering-coverage.md](python-rendering-coverage.md) — gezielter `rendering.py`-Coveragebeleg (100 % Line/Branch/Funktion)
- [python-scheduler-tests.txt](python-scheduler-tests.txt) — Scheduler-Edge-Testprotokoll (14 Tests)
- [python-scheduler-coverage.md](python-scheduler-coverage.md) — gezielter `scheduler.py`-Coveragebeleg (100 % Line/Branch/Funktion)
- [python-calibration-coverage.txt](python-calibration-coverage.txt) — gezielter Coverage-Report Kalibrierung/Source-Copy/Policy
- [node-rpc-client-tests.txt](node-rpc-client-tests.txt) — RpcClient-Testprotokoll
- [b81-clean-package-info.json](b81-clean-package-info.json) — sauberes B81-QA-Paket (Tag, Hash, Dateien, Bytes)
- [b81-clean-installed-bridge-check.txt](b81-clean-installed-bridge-check.txt) — Bridge-Realprüfung aus der Installation
- [b81-clean-installed-e2e.txt](b81-clean-installed-e2e.txt) — installierter E2E (35 Schritte)
- [b81-clean-export-verify.txt](b81-clean-export-verify.txt), [b81-clean-doctor-positive.txt](b81-clean-doctor-positive.txt), [b81-clean-doctor-negative.txt](b81-clean-doctor-negative.txt) — Verify/Doctor-Belege
- [b82-package-info.json](b82-package-info.json) — sauberes B82-QA-Paket (Tag, Hash, Dateien, Bytes)
- [b82-installed-parser-check.txt](b82-installed-parser-check.txt) — installierter B82-Parsercheck
- [b82-installed-e2e.txt](b82-installed-e2e.txt) — installierter E2E (35 Schritte)
- [b82-export-verify.txt](b82-export-verify.txt), [b82-doctor-positive.txt](b82-doctor-positive.txt), [b82-doctor-negative.txt](b82-doctor-negative.txt) — B82-Verify/Doctor-Belege
- [b83-package-info.json](b83-package-info.json) — sauberes B83-QA-Paket (Tag, Hash, Dateien, Bytes)
- [b83-installed-replay-check.txt](b83-installed-replay-check.txt) — installierter B83-Replaycheck
- [b83-installed-e2e.txt](b83-installed-e2e.txt) — installierter E2E (35 Schritte)
- [b83-export-verify.txt](b83-export-verify.txt), [b83-doctor-positive.txt](b83-doctor-positive.txt), [b83-doctor-negative.txt](b83-doctor-negative.txt) — B83-Verify/Doctor-Belege
