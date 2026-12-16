# Foley Sound Studio – QA-Bericht (Stand 2026-12-16)

**Umgebung:** Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM. Kein Release, kein Gate bestanden, keine Abnahme.
**Laufzeit-Commit:** `ba8cc040691d75a3feb05ed2229d05d146c2f34e`
**Paket:** `out/Studio-Windows-x64-20261216-192131/manifest.json`, SHA256 `ef0ae949d7664ff0147665684fd982fccebee7f198d747bb0695cf18fe7806cc`; 5480 Dateien inkl. Manifest und Installer, 1169150392 Bytes ([package-ba8cc04.txt](evidence/package-ba8cc04.txt), [Paketinfo](evidence/package-ba8cc04-info.json)).
**Privates Testziel:** `../Studio-Test-20261216-192131` ([install-ba8cc04.txt](evidence/install-ba8cc04.txt)). Die bestehenden Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.

## Ergebnisübersicht
- **4 bestandene Kriterien:** T01 (101 identische Kopien in verschachteltem Ordner, Reimport dedupliziert), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-ba8cc04.txt](evidence/target-ba8cc04.txt), [studio-ba8cc04-verify.json](evidence/studio-ba8cc04-verify.json), [wal-ba8cc04.txt](evidence/wal-ba8cc04.txt)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- **P0a:** `in_progress`; Inventory erneuert, Lizenz-/Paketprüfung aber weiter `approved false` ([inventory-ba8cc04.txt](evidence/inventory-ba8cc04.txt)); übrige Karten blocked durch das P0a-Gate. Kein Gate-Approval.
- **Release-Check (Kit):** Exit 2 erwartet; 109 offene Nachweise (99 Tests + 10 Zusatzprüfungen), zurückgestellt T19, T46, T47 ([release-check-ba8cc04.json](evidence/release-check-ba8cc04.json)).
- **Zurückgestellt vom Nutzer:** Hörtest, G2, nicht geprüftes ML-Modell.
- **Performance 500 Videos:** keine vollständige Gesamtmessung; der 500er-UI-Lauf misst Bedienung und Seitenwechsel, nicht Import/Stapel/Gesamtsystem ([scale500-ba8cc04.txt](evidence/scale500-ba8cc04.txt)).

## Behebung der Prüfbefunde
Die Befunde B01–B75 aus den vorangehenden Runden wurden bestätigt und behoben.

**B70–B75 (Vorrunden).** Zustandsbasierte Recovery-Aktion für Ordner/ZIP, Staging-Recovery, Stale-Abbruch, lesender `export.status` mit **Wiederherstellung**-Einstieg ohne akzeptierte Varianten (B70–B73); Managed-Rollback bewahrt/restauriert das alte Manifest und überspringt bereits korrekte Altpaare statt mit `TARGET_EXISTS` abzubrechen (B74/B75).

**B76 (Mittel) in dieser Runde behoben: Managed-Finish scheiterte nach Absturz vor Publish mit `FOREIGN_BYTES`.** Bei einer neuen aktiven Revision eines bereits exportierten Kandidaten enthält `entries_new` das geänderte Paar. Ein Absturz vor `_publish` bei Zustand `publishing` lässt die alten Bytes im Ziel. Die Finish-Vorprüfung akzeptierte nur die neuen Soll-Hashes und lehnte die Altbytes ab; zusätzlich hätte `_publish_resume` bereits veröffentlichte neue Bytes am alten Pfad fälschlich als fremd behandelt. Behoben: Die Vorprüfung erlaubt je Datei den neuen Soll-Hash oder den passenden alten Hash; `_publish_resume` verschiebt alte Bytes, überspringt bereits identische neue Bytes und blockiert nur echte Fremdbytes. Belege: `test_finish_after_crash_before_publish_commits_changed_pair`; der zuvor fehlschlagende Lauf endete mit `FOREIGN_BYTES` ([Fehlerlauf](evidence/managed-finish-changed-before-ba8cc04.txt)), nach dem Fix besteht der Test ([Log](evidence/managed-finish-changed-after-ba8cc04.txt)).

**B77 (Mittel) in dieser Runde behoben: Managed-Finish scheiterte nach vollständigem Publish mit `AUTHORIZATION_STALE`.** Die Autorisierungsprüfung rekonstruierte den Managed-Preview erneut gegen den Zielbestand, den der Lauf selbst bereits verändert hatte; ein geändertes Paar wurde als Konflikt gewertet und der ursprüngliche Preview-Hash stimmte nicht mehr. Behoben: Neue Managed-Intents speichern `candidate_ids` und `authorization_hash` aus dem ziel-/baselineunabhängigen Folder-Vollpreview (Auswahl, Revision, Review, QC, Namen). `_recover_finish` prüft diesen Snapshot; eine nach dem Absturz geänderte Freigabe endet weiterhin mit `AUTHORIZATION_STALE` (`test_finish_rejects_changed_managed_authorization`). Ältere Intents nutzen die bisherige Rekonstruktion. Der Zielbestand wird zusätzlich über Dateivorprüfung, Manifest-Prüfung und finalen Verify gesichert. Der zuvor fehlschlagende Test `test_finish_after_full_publish_commits_changed_pair` bestand nach dem Fix ([Fehlerlauf mit `AUTHORIZATION_STALE` und `FOREIGN_BYTES`](evidence/managed-finish-changed-before-ba8cc04.txt), [Nachher](evidence/managed-finish-changed-after-ba8cc04.txt)).

**Optimierung.** Der für B77 nötige Folder-Vollpreview wird jetzt direkt im Managed-Preview erzeugt und als `authorization_hash` samt `candidate_ids` in den Intent übernommen; der Vertrag von `export.preview` erlaubt das optionale Feld. Eine zweite Kandidatenauflösung beim Start entfällt. Der erste Fixlauf brauchte für die Export-Suiten 358,94 s, danach 170,69 s.

## Test- und Laufzeitprotokolle
- **Python gesamt:** 259 gesammelt, 255 bestanden, 4 übersprungen, Exit 0, 553,74 s ([full-ba8cc04.txt](evidence/full-ba8cc04.txt)); die 4 Skips sind POSIX-/Symlink-Portabilitätsfälle in `scripts/test_toolchain.py`.
- **Export-Suiten:** 32 passed, Exit 0, 170,69 s ([export-tests-ba8cc04.txt](evidence/export-tests-ba8cc04.txt)).
- **Ziel-Suite:** 28 passed, Exit 0, 46,30 s ([target-ba8cc04.txt](evidence/target-ba8cc04.txt)).
- **SQLite-/WAL-Gate:** 19 passed, 50 deselected, Exit 0, 0,31 s ([wal-ba8cc04.txt](evidence/wal-ba8cc04.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests, Exit 0 ([desktop-ba8cc04.txt](evidence/desktop-ba8cc04.txt)).
- **Quell-E2E:** Exit 0; 35 Schritte, echte Wiedergabe, WAV-Export, 0 Renderer-Fehler; Wiedergabefortschritt 0 → 0,126514 s; Dauer 131,14 s ([e2e-source-ba8cc04.txt](evidence/e2e-source-ba8cc04.txt)).
- **Skalen-E2E:** Exit 0; 500 Quellen, 20 Seitenwechsel, p50 98 ms/p95 179 ms ([scale500-ba8cc04.txt](evidence/scale500-ba8cc04.txt)).
- **Installierter E2E:** Exit 0; 35 Schritte, Wiedergabe 0 → 0,1269 s, 1 Export, 0 Page-Errors; Dauer 120,99 s ([installed-ba8cc04.txt](evidence/installed-ba8cc04.txt)).
- **Installierter Export:** `foley_engine verify --export` Exit 0, `status ok`, 1 Eintrag, keine Issues ([verify-ba8cc04.txt](evidence/verify-ba8cc04.txt)).
- **Doctor:** positive Installation Exit 0, `verified true`, `approved false`; Negativfall mit älterem Python Exit 2, `SQLITE_WAL_FIX_NOT_EVIDENCED (version=3.49.1)` ([studio-ba8cc04-verify.json](evidence/studio-ba8cc04-verify.json), [studio-ba8cc04.txt](evidence/studio-ba8cc04.txt), [reject-ba8cc04-verify.json](evidence/reject-ba8cc04-verify.json), [reject-ba8cc04.txt](evidence/reject-ba8cc04.txt)).
- **UI-Zusatzprobe 201 Kandidaten (Quell-App):** Deferred-Filter, Tastatur A/D/S mit Warnbestätigung, 201er-Bulk und Undo (201/201), Auftragstabelle über 202 Einträge, Markdown-Übernahme, manuelle Zuordnung, Namensvorschau über 201 Einträge mit Sperrstatus ([ui-review-requests-ba8cc04.json](evidence/ui-review-requests-ba8cc04.json), [Log](evidence/ui-review-requests-ba8cc04.txt)).
- **Installierter 201-Varianten-Export:** Exit 0; Vorschau 143,79 s, Export 264,45 s, Erfolg „… 201 Datei(en) · verifiziert“, 201 WAVs rekursiv, 403 Dateien; auf Paket `20261216-192131` ([Bericht](evidence/ui-export201-installed-ba8cc04.json)).

## Reproduktion

```powershell
# Im Produkt-Repo D:\Projects\FoleyCutter\foley-sound-studio
# Wichtig: Der Harness-Prozess darf ELECTRON_RUN_AS_NODE nicht gesetzt lassen.
Remove-Item Env:ELECTRON_RUN_AS_NODE -ErrorAction Ignore
$node = 'C:\Users\user\AppData\Roaming\fnm\node-versions\v22.23.4\installation\node.exe'

# Python gesamt (Exit 0)
$env:PYTHONPATH="$pwd/engine"; $env:PYTHONUTF8='1'
.venv/Scripts/python -B -m pytest -p no:cacheprovider -o addopts="" -q --tb=short engine/tests scripts/test_toolchain.py scripts/test_win_metrics.py

# Export-Suiten (Exit 0, 32 passed)
.venv/Scripts/python -B -m pytest -p no:cacheprovider -o addopts="" -q --tb=short engine/tests/test_export.py engine/tests/test_export_managed.py

# Ziel-Suite (Exit 0, 28 passed)
.venv/Scripts/python -B -m pytest -p no:cacheprovider -o addopts="" -q --tb=short engine/tests/test_scale.py engine/tests/test_pcm.py engine/tests/test_formats.py

# SQLite-/WAL-Gate (Exit 0, 19 passed, 50 deselected)
.venv/Scripts/python -B -m pytest -p no:cacheprovider -o addopts="" -q --tb=short engine/tests/test_store.py scripts/test_toolchain.py -k 'sqlite or wal'

# Desktop (Typprüfung, Renderer-Build, 32 Node-Tests, Exit 0)
$env:Path = "$(Split-Path $node);$env:Path"
pwsh -NoProfile -File scripts/test.ps1 -Suite desktop

# Quell-E2E (Exit 0, Mehrquellen-Modus mit 35 Schritten; nicht parallel zur vollen Python-Suite starten)
$env:FOLEY_E2E_MULTI = '1'
& $node apps/desktop/tests/product.e2e.mjs
Remove-Item Env:FOLEY_E2E_MULTI -ErrorAction Ignore

# Skalen-E2E mit vorhandenem 500er-Projekt (Exit 0)
$env:FOLEY_LOAD_ID = 'load-dc393023dfb6'
& $node apps/desktop/tests/scale.e2e.mjs
Remove-Item Env:FOLEY_LOAD_ID -ErrorAction Ignore
```

```powershell
# Paket und Testinstallation (Zielordner müssen neu sein; r2 bleibt unangetastet)
$tag = '20261216-192131'
$paket = "out/Studio-Windows-x64-$tag"
$ziel = "D:\Projects\FoleyCutter\Studio-Test-$tag"
npm run renderer:build
.venv/Scripts/python -B scripts/inventory.py
.venv/Scripts/python -B scripts/package.py build --output $paket
$hash = (Get-FileHash "$paket/manifest.json" -Algorithm SHA256).Hash.ToLower()
pwsh -NoProfile -File "$paket/Install.ps1" -ManifestSha256 $hash -Destination $ziel

# Installierter E2E (Exit 0, 35 Schritte)
$env:FOLEY_E2E_INSTALLED = $ziel
$env:FOLEY_E2E_MULTI = '1'
& $node apps/desktop/tests/product.e2e.mjs
Remove-Item Env:FOLEY_E2E_INSTALLED,Env:FOLEY_E2E_MULTI -ErrorAction Ignore
```

```powershell
# Export-Verifikation mit der installierten Engine (Exit 0)
Push-Location 'D:\Projects\FoleyCutter\Studio-Test-20261216-192131\engine'
..\python.exe -B -m foley_engine verify --export 'D:\Projects\FoleyCutter\foley-sound-studio\.local\e2e-2026-12-16T18-23-12-549Z-9b7fd697\export\foley-export-20261216T182344Z-eef31370'
Pop-Location

# Doctor positive Installation (Exit 0, approved false)
pwsh -NoProfile -File scripts/doctor.ps1 -Config (Resolve-Path '../Studio-Test-20261216-192131/.local/tools.json').Path -Label studio-ba8cc04 -NpmLock (Resolve-Path '../Studio-Test-20261216-192131/package-lock.json').Path

# Doctor Negativfall (Exit 2 erwartet)
pwsh -NoProfile -File scripts/doctor.ps1 -Config "$pwd/.local/negative35.json" -Label reject-ba8cc04

# Release-/Evidenzprüfung im Kit (Exit 2 erwartet, 109 offene Nachweise)
cd 'D:\Projects\FoleyCutter\Foley_Sound_Studio_Starter_Kit_V3_2'
python3.12 -B agent/release_evidence.py --root ../foley-sound-studio --record ../foley-sound-studio/docs/release_evidence.json
```

## Hinweise und nächste Schritte
- Der `ELECTRON_RUN_AS_NODE=1`-Wert des Harness-Prozesses ist kein Produktfehler; ohne Rücknahme startet Electron als Node. Der Quell-E2E sollte nicht parallel zur vollen Python-Suite laufen; ein solcher Lauf blieb in einer Vorrunde unter Last an einer Warnungs-Checkbox hängen, die isolierten Läufe bestanden. Ursache nicht als Produktfehler bestätigt.
- 4 Kriterien bestanden, 5 blocked, 97 not_run. Die 109 offenen Pflichtbelege und die zurückgestellten T19/T46/T47 bleiben bestehen; es gibt keine Freigabe.
- Die bisherigen Belege unter den Suffixen `35`, `2a4cdb5`, `98d0766`, `6ebde74`, `7199e5d`, `40b60ed`, `0e718cc`, `48a017c`, `ae1a7ec`, `eee8df7`, `8470cf9`, `b2917a8`, `c84bfbf`, `d2d2a48`, `7855e69`, `dceafcc`, `d104e50`, `f1760fa`, `85da898`, `7db9fb4`, `14175c4`, `c55d000`, `4f90805`, `d5a1308`, `52cd8ab`, `1ddc539`, `9d08883`, `33c2da1`, `37cd937`, `3e98422`, `02eb2df`, `8c0b054`, `ed4e94c`, `4ab10bd`, `51bd38d` und `9026275` bleiben unverändert; neue Belege tragen Suffix `ba8cc04` und den Laufzeit-Commit `ba8cc04…`.
- Weitere UI-Pfade wurden auf vorangehenden Laufzeitständen ohne Befund geprüft: ZIP-/verwalteter Export und Loop-Vorschlag ([Exportlog](evidence/ui-export-formats-40b60ed.txt), [Looplog](evidence/ui-loop-propose-40b60ed.txt)), Pfeiltasten-/Modal-/Vorschlagsproben ([Pfeilprobe](evidence/ui-arrow-source-0e718cc.txt), [Modalprobe](evidence/ui-modal-shortcut-48a017c.txt), [Vorschlagsprobe](evidence/ui-revision-probe-0e718cc.txt)), Escape-Probe ([Log](evidence/ui-escape-dialogs-d2d2a48.txt)), Stapel-Reopen-Probe ([Log](evidence/ui-batch-reopen-7855e69.txt)), Abbruch-Probe ([Log](evidence/ui-batch-cancel-retry-dceafcc.txt)), Ende-Probe ([Log](evidence/ui-space-after-end-d104e50.txt)), Sequenzproben ([Seiten](evidence/ui-sequence-pages-b2917a8.txt), [Gesamt](evidence/ui-sequence-allpages-b2917a8.txt), [Runden](evidence/ui-sequence-rounds-b2917a8.txt)), Close-Failure-Probe ([Log](evidence/ui-close-failure-after-9d08883.txt)), Batch-Pause ([Bericht](evidence/ui-batch-pause-33c2da1.json)), Recovery mit alten Schaltflächen ([Abschluss](evidence/ui-export-recovery-finish-full-02eb2df.json), [Zurückrollen](evidence/ui-export-recovery-rollback-full-02eb2df.json)).
- P0a bleibt offen: Lizenzinventar und Paketentscheidung sind nicht freigegeben. G0 bleibt ohne Hörtest, G1 ohne vollständige Crash-Matrix, G3/G2/G4 bleiben zurückgestellt.
- **Offene Grenzen:** Der Pending-Einstieg ist im UI für Ordner/ZIP belegt; der Managed-Einstieg bei 0 akzeptierten Varianten ist auf Engine-/Vertragsebene getestet, aber nicht per UI-Probe. Für Ordner/ZIP ist ein freiwilliger Abbruch eines gültigen Stagings bei weiterhin gültiger Freigabe derzeit nur über den Engine-Aufruf `export.recover` mit `action=rollback` möglich.
- Der 201er-Export, die UI-Zusatzproben und die 35-Schritt-E2E-Abdeckung ersetzen keine vollständigen Abnahmetests der jeweiligen T-IDs.
- Das Paket wurde aus Laufzeit-Commit `ba8cc04…` gebaut; spätere Dokumentation und Evidenz sind nicht im Paket.
