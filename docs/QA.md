# Foley Sound Studio – QA-Bericht (Stand 2026-12-16)

**Umgebung:** Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM. Kein Release, kein Gate bestanden, keine Abnahme.
**Laufzeit-Commit:** `6309dade2a0d28b9af1ea4a1ea75af8c08c5a83a`
**Paket:** `out/Studio-Windows-x64-20261216-214157/manifest.json`, SHA256 `8466b4ad7018594718d99de008e324f3c63f71c28e168974c35c82b93a01972e`; 5480 Dateien inkl. Manifest und Installer, 1169151799 Bytes ([package-6309dad.txt](evidence/package-6309dad.txt), [Paketinfo](evidence/package-6309dad-info.json)).
**Privates Testziel:** `../Studio-Test-20261216-214157` ([install-6309dad.txt](evidence/install-6309dad.txt)). Die bestehenden Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.

## Ergebnisübersicht
- **4 bestandene Kriterien:** T01 (101 identische Kopien in verschachteltem Ordner, Reimport dedupliziert), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-6309dad.txt](evidence/target-6309dad.txt), [studio-6309dad-verify.json](evidence/studio-6309dad-verify.json), [wal-6309dad.txt](evidence/wal-6309dad.txt)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- **P0a:** `in_progress`; Inventory erneuert, Lizenz-/Paketprüfung aber weiter `approved false` ([inventory-6309dad.txt](evidence/inventory-6309dad.txt)); übrige Karten blocked durch das P0a-Gate. Kein Gate-Approval.
- **Release-Check (Kit):** Exit 2 erwartet; 109 offene Nachweise (99 Tests + 10 Zusatzprüfungen), zurückgestellt T19, T46, T47 ([release-check-6309dad.json](evidence/release-check-6309dad.json)).
- **Zurückgestellt vom Nutzer:** Hörtest, G2, nicht geprüftes ML-Modell.
- **Performance 500 Videos:** keine vollständige Gesamtmessung; der 500er-UI-Lauf misst Bedienung und Seitenwechsel, nicht Import/Stapel/Gesamtsystem ([scale500-6309dad.txt](evidence/scale500-6309dad.txt)).

## Behebung der Prüfbefunde
Die Befunde B01–B79 aus den vorangehenden Runden wurden bestätigt und behoben.

**B80 (Mittel) in dieser Runde behoben: Managed-Finish ersetzte still ein fremdes Ziel-Manifest.** Bei einem Managed-Update mit geänderter Revision wurde ein Absturz vor der Veröffentlichung simuliert. Danach wurde das sichtbare `manifest.json` im Ziel durch fremde Bytes ersetzt. Das Finish prüfte zwar Paare und Sicherungen, aber nicht das sichtbare Manifest; `_publish_resume` verschob es beiseite und veröffentlichte das neue Manifest. Der Lauf wurde als erfolgreich abgeschlossen, ohne den Konflikt zu melden ([Fehlerlauf](evidence/managed-finish-foreign-before-6309dad.txt)). Behoben: Bei neuen Intents mit `old_manifest_sha256` muss ein vorhandenes sichtbares Manifest vor jeder Änderung entweder exakt das bekannte alte oder das erwartete neue Manifest sein; sonst bricht das Finish mit `FOREIGN_BYTES` ab, ohne Dateien oder den Pending-Status zu ändern. Fehlt das Manifest, bleibt der normale Zwischenzustand möglich. Alte Intents ohne das Feld behalten das bisherige Verhalten. Der Regressionstest `test_finish_rejects_foreign_target_manifest` prüft Fehlercode, unveränderte fremde Bytes und weiterhin bestehendes Pending; nach dem Fix besteht er ([Log](evidence/managed-finish-foreign-after-6309dad.txt)).

**Teil-Publish-Abdeckung ergänzt.** Zwei neue Tests unterbrechen einen Managed-Publish nach halb veröffentlichter geänderter Variante und prüfen sowohl Finish als auch Rollback. Beide bestehen ohne Produktänderung ([Log](evidence/managed-partial-publish-tests-6309dad.txt)).

**Vorrunden B70–B79.** Zustandsbasierte Recovery-Aktion für Ordner/ZIP, Staging-Recovery, Stale-Abbruch, lesender `export.status` mit **Wiederherstellung**-Einstieg ohne akzeptierte Varianten (B70–B73); Managed-Rollback restauriert das alte Manifest, überspringt korrekte Altpaare und stört sich nicht an fehlenden Baseline-Paaren (B74/B75/B78); Managed-Finish verarbeitet geänderte Altpaare und unveränderte Baseline-Einträge (B76/B77/B79). Der Folder-Vollpreview wird für den Autorisierungssnapshot im Managed-Preview wiederverwendet.

## Test- und Laufzeitprotokolle
- **Python gesamt:** 264 gesammelt, 260 bestanden, 4 übersprungen, Exit 0, 932,78 s ([full-6309dad.txt](evidence/full-6309dad.txt)); die 4 Skips sind POSIX-/Symlink-Portabilitätsfälle in `scripts/test_toolchain.py`.
- **Export-Suiten:** 37 passed, Exit 0, 332,21 s ([export-tests-6309dad.txt](evidence/export-tests-6309dad.txt)).
- **Ziel-Suite:** 28 passed, Exit 0, 98,96 s ([target-6309dad.txt](evidence/target-6309dad.txt)).
- **SQLite-/WAL-Gate:** 19 passed, 50 deselected, Exit 0, 0,40 s ([wal-6309dad.txt](evidence/wal-6309dad.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests, Exit 0 ([desktop-6309dad.txt](evidence/desktop-6309dad.txt)).
- **Quell-E2E:** Exit 0; 35 Schritte, echte Wiedergabe, WAV-Export, 0 Renderer-Fehler; Wiedergabefortschritt 0 → 0,059388 s; Dauer 145,61 s ([e2e-source-6309dad.txt](evidence/e2e-source-6309dad.txt)).
- **Skalen-E2E:** Exit 0; 500 Quellen, 20 Seitenwechsel, p50 221 ms/p95 350 ms ([scale500-6309dad.txt](evidence/scale500-6309dad.txt)).
- **Installierter E2E:** Exit 0; 35 Schritte, Wiedergabe 0 → 0,1113 s, 1 Export, 0 Page-Errors; Dauer 254,56 s ([installed-6309dad.txt](evidence/installed-6309dad.txt)).
- **Installierter Export:** `foley_engine verify --export` Exit 0, `status ok`, 1 Eintrag, keine Issues ([verify-6309dad.txt](evidence/verify-6309dad.txt)).
- **Doctor:** positive Installation Exit 0, `verified true`, `approved false`; Negativfall mit älterem Python Exit 2, `SQLITE_WAL_FIX_NOT_EVIDENCED (version=3.49.1)` ([studio-6309dad-verify.json](evidence/studio-6309dad-verify.json), [studio-6309dad.txt](evidence/studio-6309dad.txt), [reject-6309dad-verify.json](evidence/reject-6309dad-verify.json), [reject-6309dad.txt](evidence/reject-6309dad.txt)).
- **UI-Zusatzprobe 201 Kandidaten (Quell-App):** Deferred-Filter, Tastatur A/D/S mit Warnbestätigung, 201er-Bulk und Undo (201/201), Auftragstabelle über 202 Einträge, Markdown-Übernahme, manuelle Zuordnung, Namensvorschau über 201 Einträge mit Sperrstatus ([ui-review-requests-6309dad.json](evidence/ui-review-requests-6309dad.json), [Log](evidence/ui-review-requests-6309dad.txt)).
- **Installierter 201-Varianten-Export:** Exit 0; Vorschau 141,94 s, Export 175,45 s, Erfolg „… 201 Datei(en) · verifiziert“, 201 WAVs rekursiv, 403 Dateien; auf Paket `20261216-214157` ([Bericht](evidence/ui-export201-installed-6309dad.json)). Beide RPC-Aufrufe liegen unter der 15-Minuten-Grenze.

## Reproduktion

```powershell
# Im Produkt-Repo D:\Projects\FoleyCutter\foley-sound-studio
# Wichtig: Der Harness-Prozess darf ELECTRON_RUN_AS_NODE nicht gesetzt lassen.
Remove-Item Env:ELECTRON_RUN_AS_NODE -ErrorAction Ignore
$node = 'C:\Users\user\AppData\Roaming\fnm\node-versions\v22.23.4\installation\node.exe'

# Python gesamt (Exit 0)
$env:PYTHONPATH="$pwd/engine"; $env:PYTHONUTF8='1'
.venv/Scripts/python -B -m pytest -p no:cacheprovider -o addopts="" -q --tb=short engine/tests scripts/test_toolchain.py scripts/test_win_metrics.py

# Export-Suiten (Exit 0, 37 passed)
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
$tag = '20261216-214157'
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
Push-Location 'D:\Projects\FoleyCutter\Studio-Test-20261216-214157\engine'
..\python.exe -B -m foley_engine verify --export 'D:\Projects\FoleyCutter\foley-sound-studio\.local\e2e-2026-12-16T20-44-09-941Z-bbc0f4d5\export\foley-export-20261216T204503Z-c02f8698'
Pop-Location

# Doctor positive Installation (Exit 0, approved false)
pwsh -NoProfile -File scripts/doctor.ps1 -Config (Resolve-Path '../Studio-Test-20261216-214157/.local/tools.json').Path -Label studio-6309dad -NpmLock (Resolve-Path '../Studio-Test-20261216-214157/package-lock.json').Path

# Doctor Negativfall (Exit 2 erwartet)
pwsh -NoProfile -File scripts/doctor.ps1 -Config "$pwd/.local/negative35.json" -Label reject-6309dad

# Release-/Evidenzprüfung im Kit (Exit 2 erwartet, 109 offene Nachweise)
cd 'D:\Projects\FoleyCutter\Foley_Sound_Studio_Starter_Kit_V3_2'
python3.12 -B agent/release_evidence.py --root ../foley-sound-studio --record ../foley-sound-studio/docs/release_evidence.json
```

## Hinweise und nächste Schritte
- Der `ELECTRON_RUN_AS_NODE=1`-Wert des Harness-Prozesses ist kein Produktfehler; ohne Rücknahme startet Electron als Node. Der Quell-E2E sollte nicht parallel zur vollen Python-Suite laufen; ein solcher Lauf blieb in einer Vorrunde unter Last an einer Warnungs-Checkbox hängen, die isolierten Läufe bestanden. Ursache nicht als Produktfehler bestätigt.
- 4 Kriterien bestanden, 5 blocked, 97 not_run. Die 109 offenen Pflichtbelege und die zurückgestellten T19/T46/T47 bleiben bestehen; es gibt keine Freigabe.
- Die bisherigen Belege unter den Suffixen `35` bis `a199ed6` bleiben unverändert; neue Belege tragen Suffix `6309dad` und den Laufzeit-Commit `6309dad…`.
- Weitere UI-Pfade wurden auf vorangehenden Laufzeitständen ohne Befund geprüft: ZIP-/verwalteter Export und Loop-Vorschlag ([Exportlog](evidence/ui-export-formats-40b60ed.txt), [Looplog](evidence/ui-loop-propose-40b60ed.txt)), Pfeiltasten-/Modal-/Vorschlagsproben ([Pfeilprobe](evidence/ui-arrow-source-0e718cc.txt), [Modalprobe](evidence/ui-modal-shortcut-48a017c.txt), [Vorschlagsprobe](evidence/ui-revision-probe-0e718cc.txt)), Escape-Probe ([Log](evidence/ui-escape-dialogs-d2d2a48.txt)), Stapel-Reopen-Probe ([Log](evidence/ui-batch-reopen-7855e69.txt)), Abbruch-Probe ([Log](evidence/ui-batch-cancel-retry-dceafcc.txt)), Ende-Probe ([Log](evidence/ui-space-after-end-d104e50.txt)), Sequenzproben ([Seiten](evidence/ui-sequence-pages-b2917a8.txt), [Gesamt](evidence/ui-sequence-allpages-b2917a8.txt), [Runden](evidence/ui-sequence-rounds-b2917a8.txt)), Close-Failure-Probe ([Log](evidence/ui-close-failure-after-9d08883.txt)), Batch-Pause ([Bericht](evidence/ui-batch-pause-33c2da1.json)), Recovery mit alten Schaltflächen ([Abschluss](evidence/ui-export-recovery-finish-full-02eb2df.json), [Zurückrollen](evidence/ui-export-recovery-rollback-full-02eb2df.json)).
- P0a bleibt offen: Lizenzinventar und Paketentscheidung sind nicht freigegeben. G0 bleibt ohne Hörtest, G1 ohne vollständige Crash-Matrix, G3/G2/G4 bleiben zurückgestellt.
- **Offene Grenzen:** Der Pending-Einstieg ist im UI für Ordner/ZIP belegt; der Managed-Einstieg bei 0 akzeptierten Varianten ist auf Engine-/Vertragsebene getestet, aber nicht per UI-Probe. Für Ordner/ZIP ist ein freiwilliger Abbruch eines gültigen Stagings bei weiterhin gültiger Freigabe derzeit nur über den Engine-Aufruf `export.recover` mit `action=rollback` möglich.
- Der 201er-Export, die UI-Zusatzproben und die 35-Schritt-E2E-Abdeckung ersetzen keine vollständigen Abnahmetests der jeweiligen T-IDs.
- Das Paket wurde aus Laufzeit-Commit `6309dad…` gebaut; spätere Dokumentation und Evidenz sind nicht im Paket.
