# Abdeckungs- und Lückenanalyse T01–T106

> **Historischer Stand.** Diese statische Auswertung wurde vor den Fehlerkorrekturen B01–B24 erstellt und bezieht sich auf den r2-nahen Testbestand. Die neuen Regressionstests und Laufzeitergebnisse stehen in [QA.md](QA.md) und im [Projektstand](../../PROJEKTSTAND.md); die Tabelle ist keine aktuelle Abdeckungs- oder Pass-Aussage.

Stand: statische Auswertung der aktuell vorgelegten Testdateien. Keine Ausführung, keine Pass-Aussage, keine Gate-Freigabe. „belegt“ bedeutet im vorhandenen Testcode adressiert (Datei/Testname). „teilweise“ bedeutet nur Teilaspekte oder indirekt. „fehlt“ bedeutet kein Testcode im Bestand.

Quellen: `engine/tests/test_vertical.py`, `test_export.py`, `test_export_managed.py`, `test_formats.py`, `test_ingest.py`, `test_media.py`, `test_requests.py`, `test_batch_runtime.py`, `test_batch_segment.py`, `test_extras.py`, `test_pcm.py`, `test_scale.py`, `test_store.py`, `test_rpc_product.py`, `test_rpc_batch.py`, `test_rpc_workflows.py`, `apps/desktop/tests/bridge.test.mjs`, `apps/desktop/tests/product.e2e.mjs`.

## Trace-Tabelle T01–T106

| ID | Status | Beleg / Lücke |
|---|---|---|
| T01 | belegt | `test_scale.test_t01_101_files_nested_unicode_dedup` 101 bewusst byte-identische Videos über verschachtelte Unicode-Pfade, genau eine physische Quelle und ein Decode, 101 logische Assignments, idempotenter Reimport. `test_ingest.test_order_is_stable_across_files`, `test_dedup_same_bytes_same_stream`. Dragdrop nur über `bridge.test drop resolves trusted absolute paths only`, kein echter Explorer-Drop |
| T02 | teilweise | `test_ingest.test_partial_failure_isolated`, `test_media.test_missing_audio_stream`, `test_ambiguous_stream_requires_index`, `test_source_changed_between_probe_and_decode`, `test_corrupt_source_rejected`. Quelländerung mitten im Batch fehlt |
| T03 | teilweise | `test_scale.test_t03_blocked_paths_outside_authorization` (relative Pfade, Traversal, UNC, ADS), `test_ingest.test_unc_and_ads_rejected`, `test_store.TestPathSafety`, `test_requests.test_parse_rejects_traversal`, `bridge.test` drop/drop-trusted. Junction und fremde URL fehlen |
| T04 | teilweise | `test_requests` JSON, TXT und AST-Wrapping. Markdown/GFM-Parser fehlt, fehlende und mehrdeutige Hinweise über `test_scale.test_t05_reserved_names_and_hint_normalization` (`AMBIGUOUS_HINT`) |
| T05 | belegt | `test_scale.test_t05_reserved_names_and_hint_normalization` (CON/COM1/NUL/LPT9/aux/PRN, ä/ö/ü/ß zu ae/oe/ue/ss, mehrdeutiger Hinweis), `test_requests.test_parse_rejects_windows_reserved`, `test_ingest.test_basename_windows_reserved_rejected`, `naming.preview` in `test_requests` |
| T06 | teilweise | `test_scale.test_t06_collision_numbers_over_999` 1001 Varianten, casefold-kollisionsfrei, `_v1000` und `_v1001`. Echte Parallelität auf gleichem Namespace und lange Pfade fehlen |
| T07 | teilweise | `test_requests.test_assign_source_name_priority`, `test_assign_ambiguous_blocked`, `test_bulk_assign_atomic`, `test_request_list_unknown_target_null`. Alternativen und Bulk-Mapping-Zähler nur teilweise |
| T08 | belegt | `test_media` mkv/mp4/mov/webm/avi, `test_decode_render_media_compat`, `test_formats` 44.1k-Stereo zu WAV/FLAC 16/24 native und 48k, PCM-Hash und Container-Metadaten |
| T09 | belegt | `test_batch_segment.test_t09_simple_pulses_multiple_proposals` synthetisch |
| T10 | belegt | `test_batch_segment.test_t10_dense_successive_events_without_silence` |
| T11 | teilweise | `test_t10`; echte Überlagerung, Mehrteilgeräusch und Nachhall fehlen explizit |
| T12 | belegt | `test_pcm.test_t12_digital_silence_slice_is_hard_blocked`, `test_t12_dc_is_reported_and_removed_without_audible_change`, `test_t12_source_clip_over_fullscale_is_review_not_silent_clamp`, `test_t12_antiphase_is_not_treated_as_silence_before_mono`, `test_batch_segment.test_stereo_antiphase_energy_preserved` |
| T13 | belegt | `test_pcm.test_t13_slice_end_is_exclusive_and_last_frame_reachable` (letzter Frame, off-by-one), `test_t13_attack_shorter_than_safe_pre_clamps_fade`, `test_short_signal_less_than_window` |
| T14 | belegt | `test_pcm.test_t14_gain_cap_common_gain_and_no_hidden_limiter`, `test_t14_noop_render_does_not_requantize_or_shift`, `test_formats` 44.1k zu 48k WAV/FLAC 16/24 real |
| T15 | teilweise | `test_batch_segment.test_long_source_uses_chunked_analysis`. Retry und Alternativen auf Duplikate nicht gezielt |
| T16 | teilweise | `test_batch_runtime.test_silence_fails_item_without_stopping_rest`, `test_partial_failure_isolated`. Abschlussdialog der GUI fehlt |
| T17 | teilweise | `test_vertical.test_export_rejected_when_unreviewed`, `test_batch_segment.test_uncalibrated_flag_present_and_no_auto_release_field`. Unkalibriert-Autoexport als eigener Fall fehlt |
| T18 | fehlt | kein Zertifikat/Rejection/Defer-Gate-Test |
| T19 | fehlt | Holdout-Kalibrierung fehlt (P10) |
| T20 | teilweise | `product.e2e.mjs` echtes Playback und Stop über `htmlMediaElement`. Sequence, Endlos, Esc und Pause nicht gezielt |
| T21 | fehlt | kein Edit/Reject während Wiedergabe |
| T22 | teilweise | `test_extras.KeymapTests` Konflikt und reserviert, `test_rpc_workflows.test_settings_roundtrip_and_keymap_conflicts`. QWERTZ, Fokus, Repeat und Persistenz der Keymap fehlen |
| T23 | teilweise | Backend über `test_rpc_workflows.test_bulk_review_on_two_rendered_candidates_and_undo`. 500er-Liste und UI-Flüssigkeit fehlen |
| T24 | teilweise | `product.e2e.mjs` Editor-Render. Erweiterung zu kurzer Auto-Schnitt fehlt |
| T25 | teilweise | `test_vertical.test_editor_commit_returns_candidate_dto`, `test_rpc_workflows.test_editor_commit_rejects_invalid_bounds`, `test_import_editor_draft_reset_commit_proposal_dismiss`. Frameinput, Reset und genau-ein-Render fehlen gezielt |
| T26 | teilweise | `test_rpc_workflows.test_import_editor_draft_reset_commit_proposal_dismiss` Draft speichern und zurücklesen, Reset. Crash-Recovery des Drafts fehlt |
| T27 | teilweise | `test_vertical.test_editor_creates_proposal_not_active_revision`, `test_stale_base_revision_rejected`, `test_rpc_workflows.test_proposal_adopt_switches_current_revision`. Reanalyse, Split und Merge fehlen |
| T28 | teilweise | `test_vertical.test_export_folder_verified`, `test_export_zip_verified`, `test_formats` Folder je Format. Request- und Projekt-Scope nicht separat |
| T29 | teilweise | `test_export.test_delta_new_then_no_changes_then_conflict`, `test_export_managed`. Renamed und Withdrawn fehlen |
| T30 | belegt | `test_export.test_recovery_divergent_member_is_conflict`, `test_delta…conflict`, `test_export_managed.test_foreign_bytes_block_preview` |
| T31 | belegt | `test_export.test_tamper_zip_member_detected`, `test_zip_export_verifies_members`. ZIP64-spezifisch nicht separat |
| T32 | fehlt | Formatwechsel, Prefixwechsel und mehrere Ziele je Ledger fehlen |
| T33 | belegt | `test_vertical.test_export_start_rejects_stale_preview`, `test_export.test_stale_preview_hash_rejected` |
| T34 | teilweise | Sidecar-Hash in `test_vertical` und `test_media`. 100-Prozent-Prüfung aller persistierten Artefakte fehlt |
| T35 | teilweise | `test_media` provenance und `test_decode_render_media_compat`. Vollständige Kette Original zu PCM zu Trim zu DSP zu Export extern fehlt |
| T36 | fehlt | Fingerprint-Stabilität bei vollem Zeitstempel fehlt |
| T37 | belegt | `test_batch_runtime.test_resume_after_controller_kill` echter Kill. Verwaiste Prozesse nach Cancel und Retry nicht separat |
| T38 | belegt | `test_dedup_same_bytes_same_stream`, Receipt-Replays in `test_store`, `test_batch_runtime.test_create_validates_and_is_idempotent` |
| T39 | teilweise | `test_export._demote` mit recovery. Kill vor/nach Rename und vor/nach DB-Commit nur simuliert |
| T40 | fehlt | Disk full, Datei gesperrt und RAM pressure fehlen |
| T41 | teilweise | `test_store.TestBackup`, `test_open_rejects_meta_mismatch`, `TestSingleWriter`. Zweite Instanz über echten Prozess und Migration fehlen |
| T42 | belegt | `test_pcm.test_t42_loop_frame_count_and_seam_metrics` (N=1000, L=100, Seam, ungültige L), `test_extras.LoopMathTests` |
| T43 | teilweise | `test_batch_segment.test_texture_stationary_region_detected`, `test_extras.test_seam_metrics_on_smooth_sine`. Echte periodische Textur mit mehreren hörbaren Wiederholungen fehlt |
| T44 | teilweise | `test_extras.test_propose_and_render_preserves_original` mit Crossfade 0. One-shot gegen Loop-Naht fehlt gezielt |
| T45 | belegt | `test_extras.SeparatorTests.test_status_not_available_without_registry`, `test_run_denied`, `test_rpc_workflows.test_separator_gate_and_calibration_review_first` |
| T46 | fehlt | genehmigter Modellversuch mit Cancel/OOM fehlt |
| T47 | fehlt | realer Separator A/B fehlt (blocked G4) |
| T48 | fehlt | Dependency-/Binary-/Modell-Inventarprüfung fehlt |
| T49 | fehlt | Clean-Windows-VM-Smoke fehlt |
| T50 | teilweise | `bridge.test` Methodengate, Schema, Token-Revocation, Medienpfad, `test_rpc_product.test_rpc_vertical` (additionalProperties). CSP und Prozesssicherheit nicht vollständig |
| T51 | teilweise | `test_store.TestSqliteGate` zu alt, 3.44.6, 3.51.3 akzeptiert, 3.51.0 bis 3.51.2 abgelehnt. Installiertes SQLite 3.53.1 mit Source-ID gleich https://sqlite.org/releaselog/3_53_1.html belegt, WAL-Reset-Fix seit 3.51.3 laut https://sqlite.org/wal.html. Negativlauf mit 3.49.1 Exit 2 erwartet. Belege [studio35-verify.txt](evidence/studio35-verify.txt) und [reject35-verify.txt](evidence/reject35-verify.txt). Kein vollständiges Security-Review |
| T52 | belegt | `test_store.TestTransaction` FK, Rollback, rekursive Transaktion. Echter Crash fehlt |
| T53 | belegt | `test_store.TestReceipts` Replay und Konflikt, Replay in `test_rpc_workflows` |
| T54 | fehlt | Controller-Epoch, Resync und Stale-Events fehlen |
| T55 | teilweise | `test_requests.test_assign_ambiguous_blocked`, `test_commit_creates_revision_and_is_idempotent`, `test_assign_stale_preview_rejected`. Stiller Assignment-Wechsel fehlt gezielt |
| T56 | fehlt | zwei Familien gleicher Stamm, Bulk-Rename und historische Pfade fehlen |
| T57 | teilweise | `test_media.test_source_changed…`, `test_no_audio`, `test_ambiguous_stream`. Playlist und Fremd-Read/Write fehlen |
| T58 | belegt | `test_pcm.test_t58_single_and_two_frame_clips_are_not_erased_by_fade` PCM, `test_t13_slice_end_is_exclusive_and_last_frame_reachable` (genau letzter Frame), `test_short_signal_less_than_window` |
| T59 | belegt | `test_pcm.test_t59_resample_frame_formula_exact` (44.1/48/96 kHz), `test_media` 48k, `test_batch_segment.test_stereo_antiphase_energy_preserved` |
| T60 | teilweise | `test_pcm.test_t85_negative_fullscale_legal_but_overshoot_hard_blocks`, `test_t85_quantization_only_silence_is_blocked_even_before_dither`, `test_nonfinite_rejected`. Nichtfinite über Hochspracheneingabe nicht separat |
| T61 | teilweise | `test_pcm.test_t99_chunk_reference_matches_whole_file_slice` Referenzen an Chunkgrenzen. Produktiver Analysepfad nicht geprüft |
| T62 | fehlt | Aggregat RAM/Disk bei zwei Jobs, geteilter Decode und Consumer-Cancel fehlen |
| T63 | fehlt | 100 Quellen mit gemischtem Ergebnis und Abschlussdialog fehlen |
| T64 | fehlt | Endlosplayer mit kaputten Medien fehlt |
| T65 | teilweise | `test_vertical.test_editor_creates_proposal_not_active_revision`, `test_stale_base_revision_rejected`, `test_rpc_workflows.test_proposal_adopt_switches_current_revision`. Fehlgeschlagener neuer Render nicht gezielt |
| T66 | teilweise | `test_formats` WAV/FLAC 16/24 Stereo. Formatrechsel mit neuer Warnung und erneute QC fehlen gezielt |
| T67 | belegt | `test_vertical.test_export_start_rejects_stale_preview`, `test_export.test_stale_preview_hash_rejected` |
| T68 | teilweise | `test_export_managed` trennt Work und Target. Delta-ZIP je Run-Ordner und Baseline-Trennung nicht vollständig belegt |
| T69 | teilweise | `test_formats` Folder-Export je Format und `test_export_managed`. ZIP und Folder nur-teilweise-Recovery fehlt |
| T70 | belegt | `test_export.test_recovery_divergent_member_is_conflict`, `test_export_managed.test_foreign_bytes_block_preview` |
| T71 | teilweise | Sidecars in `test_vertical`, `test_media`, `test_formats`. Alle Sidecar-Typen, Join auf Video-SHA und semantische Negativfälle fehlen |
| T72 | fehlt | Wilson-Gate und Zertifikat fehlen (P10) |
| T73 | fehlt | Drift-Sperre und Exportmeldung fehlen (P10) |
| T74 | fehlt | Clean Windows mit Standardbenutzer, Offline, Upgrade und Restore fehlt |
| T75 | teilweise | `test_scale.test_t01_101_files_nested_unicode_dedup` (byte-identische Videos, ein Decode, 101 Alias-Assignments, idempotenter Reimport) mit MKV-Fixture. MP4-spezifisch nicht separat |
| T76 | fehlt | kaputter erster Render und Editor create_from_track bei No-events fehlen |
| T77 | teilweise | `test_rpc_workflows.test_import_editor_draft_reset_commit_proposal_dismiss` (Stale-Adoption abgelehnt, Dismiss), `test_vertical.test_editor_creates_proposal_not_active_revision`. Zwei parallele Proposals auf derselben Base fehlen |
| T78 | fehlt | identischer Reimport und Retry mit unterschiedlichen Bounds und Recipes fehlt |
| T79 | fehlt | Namensswap, Prefixwechsel, Tombstones und keine Renummerierung fehlen |
| T80 | teilweise | `test_store.TestReceipts` Replay und Conflict, `test_non_finite_params_rejected`. Duplicate-Key und malformed JSON über Service nicht gezielt |
| T81 | teilweise | `bridge.test` Range 206 und Revoke bei Project-close, `test_rpc_workflows` Rücklesen. HEAD, Suffix, multiple Range, abgelaufene Tokens und Projektwechsel fehlen gezielt |
| T82 | fehlt | manipulierte MOV-Datenreferenz fehlt |
| T83 | teilweise | `test_batch_segment.test_t10_dense_successive_events_without_silence` drei Ereignisse ohne Stille. Überlappender Fall als Review fehlt gezielt |
| T84 | fehlt | Proxy-Native-Mapping bei 44.1/24k und halben Frames fehlt |
| T85 | teilweise | `test_pcm.test_t85_negative_fullscale_legal_but_overshoot_hard_blocks`, `test_t85_pcm16_near_max_rounds_to_unrepresentable_and_blocks`, `test_t85_quantization_only_silence_is_blocked_even_before_dither`, `test_t12_antiphase_is_not_treated_as_silence_before_mono` (Stereo-zu-Mono-Energieverlust). Dither-only-Silence eigenständig fehlt |
| T86 | teilweise | `test_export` Recovery adopt/abandon/conflict. Kill vor und nach Rename und vor und nach Jobcommit fehlen |
| T87 | teilweise | `test_store.TestBackup`. Backup während laufender Jobs, gepinnte Artefakte und Restore in neuen Ordner fehlen |
| T88 | fehlt | Pause im Sequenzintervall, Edit/Stop/Stale-Accept, 200-Prozent-DPI und Fokus fehlen |
| T89 | fehlt | Downmix im Exportdialog, fehlender Format-Render und neue Warnung fehlen |
| T90 | fehlt | Exportsidecar ohne Parent, Alias und stabiler Fingerprint fehlen |
| T91 | fehlt | Folder committed, ZIP fehlerhaft, Retry mit unabhängigen Delivery-Keys fehlt |
| T92 | fehlt | externer Zielname zwischen Preflight und Rename fehlt |
| T93 | teilweise | `test_export.test_delta_new_then_no_changes_then_conflict`. Withdrawal, Reaktivierung und ZIP-Symlink fehlen |
| T94 | fehlt | Sampling off/advisory/required als Policy-Simulation fehlt |
| T95 | teilweise | `test_batch_runtime.test_resume_after_controller_kill` (Controller-Kill, getrennter Spawn ohne Launcher). Worker-, Renderer- und Controllercrash getrennt fehlen |
| T96 | fehlt | falsche Zuordnung und identische Review-Zeitstempel über FK/Service fehlen |
| T97 | fehlt | Bulk mit Konflikt und 10k Items, paginierbares Receipt und Undo nur erfolgreicher Items fehlen |
| T98 | teilweise | `test_pcm.test_t98_native_bounds_survive_broken_rate_mapping` Proxy zu nativ, Antiphase. Einzelframe an gebrochener Rate fehlt gezielt |
| T99 | teilweise | `test_pcm.test_t99_chunk_reference_matches_whole_file_slice` Referenzgleichheit inklusive verschobenem Ereignis. Produktiver Chunk-Pfad nicht geprüft |
| T100 | fehlt | Musik- und Stimmendetektor not_checked und Scope-Gating fehlen |
| T101 | fehlt | Backup während Publikation, gepinnte IDs und abgebrochener Backup fehlen |
| T102 | fehlt | Budgetüberschreitung, ENOSPC, Prozesskill und Reservationsfreigabe genau einmal fehlen |
| T103 | fehlt | Keymap-Konflikt bei Textfokus, Draft-Save-Fehler, Navigation und Reviewrevision fehlen |
| T104 | fehlt | Sharing Violation, Disk full und Volume-Wechsel mit Retry fehlen |
| T105 | fehlt | Folder- und ZIP-Delta mit verschiedenen Baselines und Verify ohne Projekt-DB fehlen |
| T106 | fehlt | perfekte Quote mit null oder niedriger Coverage und überlappende Cluster fehlen |

## F01–F12 Trace-Abdeckung (qualitativ)

| F-ID | Abdeckung | Beleg / Elücke |
|---|---|---|
| F01 | teilweise | Import über `test_ingest`, `test_scale` 101 Dateien, `product.e2e.mjs` Datei und Ordnermodus. Echter Dragdrop und 500-Skala fehlen (T01, T49) |
| F02 | teilweise | Request-Parser und Mapping über `test_requests`. Markdown/GFM und volle Soll-Ist-Zähler fehlen (T04–T07) |
| F03 | teilweise | Segment, DSP und QC über `test_batch_segment`, `test_media`, `test_pcm`. Chunk-Rand im Produktpfad und T84 fehlen (T08–T15, T98–T100) |
| F04 | teilweise | Batch-Isolation und Kill-Recovery über `test_batch_runtime`, `test_rpc_batch`. Abschlussdialog und kein-Autoexport fehlen (T16–T19) |
| F05 | teilweise | Player-E2E über `product.e2e.mjs`, Keymap über `test_extras` und `test_rpc_workflows`. Sequence, Endlos und Stop fehlen (T20–T23) |
| F06 | teilweise | Editor-Commit und Proposal über `test_vertical`, `test_rpc_workflows`. Rahmen-Draft-Recovery und T24/T25-T25-Fälle fehlen |
| F07 | teilweise | Export, Delta, ZIP und Managed über `test_export`, `test_export_managed`, `test_formats`, `test_vertical`. Delivery-Trennung fehlt (T28–T33, T68, T69, T91, T93, T105) |
| F08 | teilweise | Sidecar und Hash über `test_media`, `test_formats`, `test_vertical`. Vollständige Provenance-Kette fehlt (T34–T36, T90) |
| F09 | teilweise | Store-Transaktionen, Receipts und Lock über `test_store`, Kill-Resume über `test_batch_runtime`. Crash-Matrix und Disk-full fehlen (T37–T41, T86, T101, T102) |
| F10 | teilweise | Loop-Mathematik über `test_extras`, `test_pcm`. Echte Textur und Loop-Naht fehlen (T42–T44) |
| F11 | teilweise | Separator disabled über `test_extras` und `test_rpc_workflows`, kein zugelassenes Modell (blocked G4) |
| F12 | fehlt | kein Dependency-, Binary- und Modell-Inventar im Testcode (T48–T50) |

## Gates G0–G5 (Ableitung aus Testbelegen, keine Abnahme)

| Gate | Beleglage | Offene Blocker |
|---|---|---|
| G0 Vertikalschnitt | teilweise belegt über `product.e2e.mjs` (Import, Render, Playback, Accept, Export) und `test_vertical` | integrierte tatsächliche Windows-Wiedergabe nicht belegt, bisher nur technische Wiedergabe über HTML-Audio, T17 und T18 fehlen, kein integrierter `tools.json`-Report des Produkts |
| G1 Integrität | teilweise über `test_export`, `test_export_managed`, `test_formats`, `test_vertical` | T29, T32, T39, T40, T66, T68–T70, T89–T93 unvollständig, Windows-Dateisystemfälle fehlen |
| G2 Auto je Profil | fehlt | P10-Korpus und Zertifikat fehlen (T19, T72, T73, T94, T106) |
| G3 Loop | teilweise | echte periodische Textur und Hörprüfung fehlen (T42–T44) |
| G4 ML | fehlt | kein freigegebenes Modell (T45–T47 blockiert) |
| G5 Review-first Core | fehlt | offene Windows, Recovery und Lizenznachweise, zahlreiche T01–T106 fehlen |

## Auffällige Lücken (Priorität)

1. Kein Test für T48, T49, T50 und T74 (Lizenzinventar, Clean-Windows-VM, Offline-Smoke, vollständige Prozesssicherheit).
2. Keine P10-Tests (T19, T72, T73, T94, T106), Korpus und Zertifikat fehlen.
3. Keine GUI-E2E für Review-Queue, Bulk und Undo in der UI, Sequenz, Endlos, Editor-Draft-Recovery (T20–T27, T63, T88, T103).
4. Keine Windows-Dateisystem- und Recovery-Fehltests (T39, T40, T86, T92, T104, T105).
5. Keine Parallelitäts-, Epoch- und Resync-Tests (T06, T54, T77, T97).
6. Keine Float-zu-PCM16-Matrix als T60-Eigenfall zu T85 (T60, T84, T85).
7. Keine Delta-Delivery-Trennung (T29, T68, T69, T91, T93, T105).

## Referenzumfeld (keine Abnahme)

Umfeld einer privaten Windows-11-Pro-x64-Installation Build 26200 vom 2026-12-15. Laufzeit-Commit f07c5d388131647984a6935f54d892a72d903959. Paket `out/Studio-Windows-x64-r2/manifest.json` SHA256 ceaa008311d56a531b4edec8ecd77228ff7d2715a6e5ad9d937c0d655ba52549, installiert unter `../Foley Sound Studio/Start-Foley.cmd`. Diese Angaben sind nur Referenz für spätere Läufe. Keine Verteilung, kein Gate und keine Abnahme erteilt.
