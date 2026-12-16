# Foley Sound Studio – QA-Bericht (Stand 2026-12-16)

**Umgebung:** Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM. Kein Release, kein Gate bestanden, keine Abnahme.
**Laufzeit-Commit:** `ed4e94cee40d4ef0539b627e3863ce3c362185ae`
**Paket:** `out/Studio-Windows-x64-20261216-163129/manifest.json`, SHA256 `92076da8712dc0ed7baf95173def391326f017e993cfe3f019751c48292d27d5`; 5480 Dateien inkl. Manifest und Installer, 1169139973 Bytes ([package-ed4e94c.txt](evidence/package-ed4e94c.txt), [Paketinfo](evidence/package-ed4e94c-info.json)).
**Privates Testziel:** `../Studio-Test-20261216-163129` ([install-ed4e94c.txt](evidence/install-ed4e94c.txt)). Die bestehenden Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.

## Ergebnisübersicht
- **4 bestandene Kriterien:** T01 (101 identische Kopien in verschachteltem Ordner, Reimport dedupliziert), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-ed4e94c.txt](evidence/target-ed4e94c.txt), [studio-ed4e94c-verify.json](evidence/studio-ed4e94c-verify.json), [wal-ed4e94c.txt](evidence/wal-ed4e94c.txt)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- **P0a:** `in_progress`; Inventory erneuert, Lizenz-/Paketprüfung aber weiter `approved false` ([inventory-ed4e94c.txt](evidence/inventory-ed4e94c.txt)); übrige Karten blocked durch das P0a-Gate. Kein Gate-Approval.
- **Release-Check (Kit):** Exit 2 erwartet; 109 offene Nachweise (99 Tests + 10 Zusatzprüfungen), zurückgestellt T19, T46, T47 ([release-check-ed4e94c.json](evidence/release-check-ed4e94c.json)).
- **Zurückgestellt vom Nutzer:** Hörtest, G2, nicht geprüftes ML-Modell.
- **Performance 500 Videos:** keine vollständige Gesamtmessung; der 500er-UI-Lauf misst Bedienung und Seitenwechsel, nicht Import/Stapel/Gesamtsystem ([scale500-ed4e94c.txt](evidence/scale500-ed4e94c.txt)).

## Behebung der Prüfbefunde
Die Befunde B01–B70 aus den vorangehenden Runden wurden bestätigt und behoben.

**B70 (Niedrig) in der Vorrunde behoben: Irreführende Recovery-Auswahl bei Ordner/ZIP.** Der Dialog bot nach `DELIVERY_PENDING` für Ordner und ZIP wie bei Managed **Unterbrochenen Export abschließen** und **Unterbrochenen Export zurückrollen** an, obwohl die Engine bei Ordner/ZIP nach dem tatsächlichen Zustand entscheidet. Behoben: Bei Ordnern und ZIP gibt es nur noch **Unterbrochenen Export auflösen**; bei Managed bleiben die beiden echten Entscheidungen. Die Anleitung wurde angepasst.

**B71 (Mittel) in dieser Runde behoben: Folder-/ZIP-Staging-Recovery verlor gültiges Staging.** Der Start legte das private Staging unter einem zufälligen `.foley-staging-<hex>`-Namen an, speicherte diesen Ort jedoch nicht im Intent; auch die ursprüngliche Auswahl und der ZIP-Name fehlten. Die Recovery suchte nach einem aus der Run-ID abgeleiteten Namen, erkannte das Staging nicht und stufte den Lauf als „abandon“ ein. Reproduziert mit einem simulierten Absturz vor `_publish_no_replace`: Zustand `prepared`, Ziel enthielt `.foley-staging-708440f6f0b0`; ein Recovery-Aufruf mit `action=finish` lieferte `action=rollback`, `recovered=true`, `status=ok`, der Intent wurde `abandoned` und die Staging-Dateien blieben liegen ([Fehlerprobe](evidence/staging-recovery-before-ed4e94c.txt)). Behoben: Der Intent speichert jetzt `staging_ref`, `candidate_ids` und `zip_name`; die Recovery findet das Staging über diese Referenz (ältere Intents über die Manifest-`run_id`), veröffentlicht es nur bei unveränderter aktueller Preview-Autorisierung, verifiziert das finale Ziel und committet im Ledger. `action=rollback` entfernt das verifizierte Staging und bricht den Intent ab; auch beim Übernehmen eines gültigen Endstands wird zuzuordnendes Staging aufgeräumt. Belege: drei neue Engine-Tests ([export-tests-ed4e94c.txt](evidence/export-tests-ed4e94c.txt)); Orphan-Probe nach dem Fix mit `action=finish`, finalem Ordner, entferntem Staging und Zustand `committed` ([Log](evidence/staging-recovery-after-ed4e94c.txt)); UI-Probe mit gültigem Staging und leerem Ziel bis zur erfolgreichen Veröffentlichung und einem anschließenden Voll-Export ([Bericht](evidence/staging-recovery-ui-ed4e94c.json), [Log](evidence/staging-recovery-ui-ed4e94c.txt)). Für die UI-/Anleitungstexte gilt jetzt: **Unterbrochenen Export auflösen** kann ein vollständig vorbereitetes Staging veröffentlichen, wenn die Freigabe noch gilt; sonst meldet die Anwendung den Zustand und lässt die Dateien unverändert.

## Test- und Laufzeitprotokolle
- **Python gesamt:** 252 gesammelt, 248 bestanden, 4 übersprungen, Exit 0, 472,46 s ([full-ed4e94c.txt](evidence/full-ed4e94c.txt)); die 4 Skips sind POSIX-/Symlink-Portabilitätsfälle in `scripts/test_toolchain.py`. Die neuen Tests: `test_recovery_publishes_verified_folder_staging`, `test_recovery_publishes_verified_zip_staging`, `test_recovery_rolls_back_verified_staging`.
- **Export-Suiten:** 25 passed (Folder/ZIP plus Managed, inklusive der beiden Managed-Recovery-Tests), Exit 0, 89,52 s ([export-tests-ed4e94c.txt](evidence/export-tests-ed4e94c.txt)).
- **Ziel-Suite:** 28 passed, Exit 0, 40,76 s ([target-ed4e94c.txt](evidence/target-ed4e94c.txt)).
- **SQLite-/WAL-Gate:** 19 passed, 50 deselected, Exit 0 ([wal-ed4e94c.txt](evidence/wal-ed4e94c.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests, Exit 0 ([desktop-ed4e94c.txt](evidence/desktop-ed4e94c.txt)).
- **Quell-E2E:** Exit 0; 35 Schritte, echte Wiedergabe, WAV-Export, 0 Renderer-Fehler; Wiedergabefortschritt 0 → 0,141577 s; Dauer 120,24 s ([e2e-source-ed4e94c.txt](evidence/e2e-source-ed4e94c.txt)).
- **Skalen-E2E:** Exit 0; 500 Quellen, 20 Seitenwechsel, p50 96 ms/p95 196 ms ([scale500-ed4e94c.txt](evidence/scale500-ed4e94c.txt)).
- **Installierter E2E:** Exit 0; 35 Schritte, Wiedergabe 0 → 0,1221 s, 1 Export, 0 Page-Errors; Dauer 123,54 s ([installed-ed4e94c.txt](evidence/installed-ed4e94c.txt)).
- **Installierter Export:** `foley_engine verify --export` Exit 0, `status ok`, 1 Eintrag, keine Issues ([verify-ed4e94c.txt](evidence/verify-ed4e94c.txt)).
- **Doctor:** positive Installation Exit 0, `verified true`, `approved false`; Negativfall mit älterem Python Exit 2, `SQLITE_WAL_FIX_NOT_EVIDENCED (version=3.49.1)` ([studio-ed4e94c-verify.json](evidence/studio-ed4e94c-verify.json), [studio-ed4e94c.txt](evidence/studio-ed4e94c.txt), [reject-ed4e94c-verify.json](evidence/reject-ed4e94c-verify.json), [reject-ed4e94c.txt](evidence/reject-ed4e94c.txt)).
- **UI-Zusatzprobe 201 Kandidaten (Quell-App):** Deferred-Filter, Tastatur A/D/S mit Warnbestätigung, 201er-Bulk und Undo (201/201), Auftragstabelle über 202 Einträge, Markdown-Übernahme, manuelle Zuordnung, Namensvorschau über 201 Einträge mit Sperrstatus ([ui-review-requests-ed4e94c.json](evidence/ui-review-requests-ed4e94c.json), [Log](evidence/ui-review-requests-ed4e94c.txt)).
- **Ordner-Recovery (Quell-App):** Auflösen eines gültigen Endstands und eines fehlenden Endstands; neu mit Staging-Recovery: simulierter Absturz vor Veröffentlichung, `DELIVERY_PENDING`, Auflösen veröffentlicht das Staging („Unterbrochener Export abgeschlossen (1 Eintrag)“), Ziel enthält den finalen Export, Staging entfernt, anschließender Voll-Export erfolgreich ([Bericht](evidence/staging-recovery-ui-ed4e94c.json), [Log](evidence/staging-recovery-ui-ed4e94c.txt)).
- **Managed-Recovery:** Engine-Tests für Abschluss und Zurückrollen ([export-tests-ed4e94c.txt](evidence/export-tests-ed4e94c.txt)); UI-Probe aus der Vorrunde bleibt historisch ([Bericht](evidence/ui-managed-recovery-8c0b054.json)).
- **Installierter 201-Varianten-Export:** Exit 0; Vorschau 137,20 s, Export 258,17 s, Erfolg „… 201 Datei(en) · verifiziert“, 201 WAVs rekursiv, 403 Dateien; auf Paket `20261216-163129` ([Bericht](evidence/ui-export201-installed-ed4e94c.json)).

## Reproduktion

```powershell
# Im Produkt-Repo D:\Projects\FoleyCutter\foley-sound-studio
# Wichtig: Der Harness-Prozess darf ELECTRON_RUN_AS_NODE nicht gesetzt lassen.
Remove-Item Env:ELECTRON_RUN_AS_NODE -ErrorAction Ignore
$node = 'C:\Users\user\AppData\Roaming\fnm\node-versions\v22.23.4\installation\node.exe'

# Python gesamt (Exit 0)
$env:PYTHONPATH="$pwd/engine"; $env:PYTHONUTF8='1'
.venv/Scripts/python -B -m pytest -p no:cacheprovider -o addopts="" -q --tb=short engine/tests scripts/test_toolchain.py scripts/test_win_metrics.py

# Export-Suiten (Exit 0, 25 passed)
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
$tag = '20261216-163129'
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
Push-Location 'D:\Projects\FoleyCutter\Studio-Test-20261216-163129\engine'
..\python.exe -B -m foley_engine verify --export 'D:\Projects\FoleyCutter\foley-sound-studio\.local\e2e-2026-12-16T15-33-03-567Z-403ba4d6\export\foley-export-20261216T153335Z-fc8fb603'
Pop-Location

# Doctor positive Installation (Exit 0, approved false)
pwsh -NoProfile -File scripts/doctor.ps1 -Config (Resolve-Path '../Studio-Test-20261216-163129/.local/tools.json').Path -Label studio-ed4e94c -NpmLock (Resolve-Path '../Studio-Test-20261216-163129/package-lock.json').Path

# Doctor Negativfall (Exit 2 erwartet)
pwsh -NoProfile -File scripts/doctor.ps1 -Config "$pwd/.local/negative35.json" -Label reject-ed4e94c

# Release-/Evidenzprüfung im Kit (Exit 2 erwartet, 109 offene Nachweise)
cd 'D:\Projects\FoleyCutter\Foley_Sound_Studio_Starter_Kit_V3_2'
python3.12 -B agent/release_evidence.py --root ../foley-sound-studio --record ../foley-sound-studio/docs/release_evidence.json
```

## Hinweise und nächste Schritte
- Der `ELECTRON_RUN_AS_NODE=1`-Wert des Harness-Prozesses ist kein Produktfehler; ohne Rücknahme startet Electron als Node. Der Quell-E2E sollte nicht parallel zur vollen Python-Suite laufen; ein solcher Lauf blieb in einer Vorrunde unter Last an einer Warnungs-Checkbox hängen, die isolierten Läufe bestanden. Ursache nicht als Produktfehler bestätigt.
- 4 Kriterien bestanden, 5 blocked, 97 not_run. Die 109 offenen Pflichtbelege und die zurückgestellten T19/T46/T47 bleiben bestehen; es gibt keine Freigabe.
- Die bisherigen Belege unter den Suffixen `35`, `2a4cdb5`, `98d0766`, `6ebde74`, `7199e5d`, `40b60ed`, `0e718cc`, `48a017c`, `ae1a7ec`, `eee8df7`, `8470cf9`, `b2917a8`, `c84bfbf`, `d2d2a48`, `7855e69`, `dceafcc`, `d104e50`, `f1760fa`, `85da898`, `7db9fb4`, `14175c4`, `c55d000`, `4f90805`, `d5a1308`, `52cd8ab`, `1ddc539`, `9d08883`, `33c2da1`, `37cd937`, `3e98422`, `02eb2df` und `8c0b054` bleiben unverändert; neue Belege tragen Suffix `ed4e94c` und den Laufzeit-Commit `ed4e94c…`.
- Weitere UI-Pfade wurden auf vorangehenden Laufzeitständen ohne Befund geprüft: ZIP-/verwalteter Export und Loop-Vorschlag ([Exportlog](evidence/ui-export-formats-40b60ed.txt), [Looplog](evidence/ui-loop-propose-40b60ed.txt)), Pfeiltasten-/Modal-/Vorschlagsproben ([Pfeilprobe](evidence/ui-arrow-source-0e718cc.txt), [Modalprobe](evidence/ui-modal-shortcut-48a017c.txt), [Vorschlagsprobe](evidence/ui-revision-probe-0e718cc.txt)), Escape-Probe ([Log](evidence/ui-escape-dialogs-d2d2a48.txt)), Stapel-Reopen-Probe ([Log](evidence/ui-batch-reopen-7855e69.txt)), Abbruch-Probe ([Log](evidence/ui-batch-cancel-retry-dceafcc.txt)), Ende-Probe ([Log](evidence/ui-space-after-end-d104e50.txt)), Sequenzproben ([Seiten](evidence/ui-sequence-pages-b2917a8.txt), [Gesamt](evidence/ui-sequence-allpages-b2917a8.txt), [Runden](evidence/ui-sequence-rounds-b2917a8.txt)), Close-Failure-Probe ([Log](evidence/ui-close-failure-after-9d08883.txt)), Batch-Pause ([Bericht](evidence/ui-batch-pause-33c2da1.json)), Recovery mit alten Schaltflächen ([Abschluss](evidence/ui-export-recovery-finish-full-02eb2df.json), [Zurückrollen](evidence/ui-export-recovery-rollback-full-02eb2df.json)).
- P0a bleibt offen: Lizenzinventar und Paketentscheidung sind nicht freigegeben. G0 bleibt ohne Hörtest, G1 ohne vollständige Crash-Matrix, G3/G2/G4 bleiben zurückgestellt.
- **Offene Grenzen:** Der Guard gegen veraltete Autorisierung (`AUTHORIZATION_STALE`) ist implementiert, aber noch nicht mit einem Fixture belegt. Die Oberfläche bietet für Ordner/ZIP weiterhin nur **Unterbrochenen Export auflösen**; ein expliziter Abbruch eines gültigen Stagings ist derzeit nur über den Engine-Aufruf `export.recover` mit `action=rollback` möglich. Bei veralteter Autorisierung meldet die UI den Fehler und lässt das Staging unverändert.
- Der 201er-Export, die UI-Zusatzproben und die 35-Schritt-E2E-Abdeckung ersetzen keine vollständigen Abnahmetests der jeweiligen T-IDs.
- Das Paket wurde aus Laufzeit-Commit `ed4e94c…` gebaut; spätere Dokumentation und Evidenz sind nicht im Paket.
