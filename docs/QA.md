# Foley Sound Studio – QA-Bericht (Stand 2026-12-16)

**Umgebung:** Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM. Kein Release, kein Gate bestanden, keine Abnahme.
**Laufzeit-Commit:** `00dfd6e8cb7022d0c2a6e4d7697e1af485789ff8`
**Paket:** `out/Studio-Windows-x64-20261216-195727/manifest.json`, SHA256 `1d33f4788f9a0799e8c39abe3c9cd77bbe55e8b64544a8cd47270ba778381fb2`; 5480 Dateien inkl. Manifest und Installer, 1169150621 Bytes ([package-00dfd6e.txt](evidence/package-00dfd6e.txt), [Paketinfo](evidence/package-00dfd6e-info.json)).
**Privates Testziel:** `../Studio-Test-20261216-195727` ([install-00dfd6e.txt](evidence/install-00dfd6e.txt)). Die bestehenden Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.

## Ergebnisübersicht
- **4 bestandene Kriterien:** T01 (101 identische Kopien in verschachteltem Ordner, Reimport dedupliziert), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-00dfd6e.txt](evidence/target-00dfd6e.txt), [studio-00dfd6e-verify.json](evidence/studio-00dfd6e-verify.json), [wal-00dfd6e.txt](evidence/wal-00dfd6e.txt)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- **P0a:** `in_progress`; Inventory erneuert, Lizenz-/Paketprüfung aber weiter `approved false` ([inventory-00dfd6e.txt](evidence/inventory-00dfd6e.txt)); übrige Karten blocked durch das P0a-Gate. Kein Gate-Approval.
- **Release-Check (Kit):** Exit 2 erwartet; 109 offene Nachweise (99 Tests + 10 Zusatzprüfungen), zurückgestellt T19, T46, T47 ([release-check-00dfd6e.json](evidence/release-check-00dfd6e.json)).
- **Zurückgestellt vom Nutzer:** Hörtest, G2, nicht geprüftes ML-Modell.
- **Performance 500 Videos:** keine vollständige Gesamtmessung; der 500er-UI-Lauf misst Bedienung und Seitenwechsel, nicht Import/Stapel/Gesamtsystem ([scale500-00dfd6e.txt](evidence/scale500-00dfd6e.txt)).

## Behebung der Prüfbefunde
Die Befunde B01–B77 aus den vorangehenden Runden wurden bestätigt und behoben.

**B78 (Mittel) in dieser Runde behoben: Managed-Rollback blockierte bei fehlendem Baseline-Paar.** Ein Managed-Ziel hatte eine Baseline, deren Paar extern entfernt worden war (Zustand `missing`). Ein Reparaturlauf wurde gestartet und vor der ersten sichtbaren Änderung unterbrochen. Der Rollback wollte das alte Paar aus einer Sicherung wiederherstellen; eine solche existierte nicht, weil `_backup_old` fehlende Dateien bewusst überspringt. Der Lauf endete mit `BACKUP_MISSING` ([Fehlerlauf](evidence/managed-rollback-missing-before-00dfd6e.txt)). Behoben: Bei `before.state == "missing"` werden nach dem Entfernen neuer Bytes keine Sicherungen erwartet; der Rollback lässt das Paar fehlen und stellt wie bisher das alte Manifest wieder her. Für vorhandene Altpaare bleibt `BACKUP_MISSING` die korrekte harte Meldung. Der Regressionstest `test_rollback_keeps_missing_baseline_pair_missing` besteht ([Log](evidence/managed-rollback-missing-after-00dfd6e.txt)).

**Vorrunden B70–B77.** Zustandsbasierte Recovery-Aktion für Ordner/ZIP, Staging-Recovery, Stale-Abbruch, lesender `export.status` mit **Wiederherstellung**-Einstieg ohne akzeptierte Varianten (B70–B73); Managed-Rollback restauriert das alte Manifest und überspringt korrekte Altpaare (B74/B75); Managed-Finish verarbeitet geänderte Altpaare vor/nach der Veröffentlichung und prüft die Freigabe über einen zielunabhängigen Kandidaten-Snapshot (B76/B77). Der Folder-Vollpreview wird dafür im Managed-Preview wiederverwendet.

## Test- und Laufzeitprotokolle
- **Python gesamt:** 260 gesammelt, 256 bestanden, 4 übersprungen, Exit 0, 864,76 s ([full-00dfd6e.txt](evidence/full-00dfd6e.txt)); die 4 Skips sind POSIX-/Symlink-Portabilitätsfälle in `scripts/test_toolchain.py`.
- **Export-Suiten:** 33 passed, Exit 0, 154,36 s ([export-tests-00dfd6e.txt](evidence/export-tests-00dfd6e.txt)).
- **Ziel-Suite:** 28 passed, Exit 0, 52,48 s ([target-00dfd6e.txt](evidence/target-00dfd6e.txt)).
- **SQLite-/WAL-Gate:** 19 passed, 50 deselected, Exit 0, 0,43 s ([wal-00dfd6e.txt](evidence/wal-00dfd6e.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests, Exit 0 ([desktop-00dfd6e.txt](evidence/desktop-00dfd6e.txt)).
- **Quell-E2E:** Exit 0; 35 Schritte, echte Wiedergabe, WAV-Export, 0 Renderer-Fehler; Wiedergabefortschritt 0 → 0,136453 s; Dauer 129,33 s ([e2e-source-00dfd6e.txt](evidence/e2e-source-00dfd6e.txt)).
- **Skalen-E2E:** Exit 0; 500 Quellen, 20 Seitenwechsel, p50 149 ms/p95 322 ms ([scale500-00dfd6e.txt](evidence/scale500-00dfd6e.txt)).
- **Installierter E2E:** Exit 0; 35 Schritte, Wiedergabe 0 → 0,1154 s, 1 Export, 0 Page-Errors; Dauer 160,75 s ([installed-00dfd6e.txt](evidence/installed-00dfd6e.txt)).
- **Installierter Export:** `foley_engine verify --export` Exit 0, `status ok`, 1 Eintrag, keine Issues ([verify-00dfd6e.txt](evidence/verify-00dfd6e.txt)).
- **Doctor:** positive Installation Exit 0, `verified true`, `approved false`; Negativfall mit älterem Python Exit 2, `SQLITE_WAL_FIX_NOT_EVIDENCED (version=3.49.1)` ([studio-00dfd6e-verify.json](evidence/studio-00dfd6e-verify.json), [studio-00dfd6e.txt](evidence/studio-00dfd6e.txt), [reject-00dfd6e-verify.json](evidence/reject-00dfd6e-verify.json), [reject-00dfd6e.txt](evidence/reject-00dfd6e.txt)).
- **UI-Zusatzprobe 201 Kandidaten (Quell-App):** Deferred-Filter, Tastatur A/D/S mit Warnbestätigung, 201er-Bulk und Undo (201/201), Auftragstabelle über 202 Einträge, Markdown-Übernahme, manuelle Zuordnung, Namensvorschau über 201 Einträge mit Sperrstatus ([ui-review-requests-00dfd6e.json](evidence/ui-review-requests-00dfd6e.json), [Log](evidence/ui-review-requests-00dfd6e.txt)).
- **Installierter 201-Varianten-Export:** Exit 0; Vorschau 276,37 s, Export 381,73 s, Erfolg „… 201 Datei(en) · verifiziert“, 201 WAVs rekursiv, 403 Dateien; auf Paket `20261216-195727` ([Bericht](evidence/ui-export201-installed-00dfd6e.json)). Beide Aufrufe liegen unter der 15-Minuten-Grenze.

## Reproduktion

```powershell
# Im Produkt-Repo D:\Projects\FoleyCutter\foley-sound-studio
# Wichtig: Der Harness-Prozess darf ELECTRON_RUN_AS_NODE nicht gesetzt lassen.
Remove-Item Env:ELECTRON_RUN_AS_NODE -ErrorAction Ignore
$node = 'C:\Users\user\AppData\Roaming\fnm\node-versions\v22.23.4\installation\node.exe'

# Python gesamt (Exit 0)
$env:PYTHONPATH="$pwd/engine"; $env:PYTHONUTF8='1'
.venv/Scripts/python -B -m pytest -p no:cacheprovider -o addopts="" -q --tb=short engine/tests scripts/test_toolchain.py scripts/test_win_metrics.py

# Export-Suiten (Exit 0, 33 passed)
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
$tag = '20261216-195727'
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
Push-Location 'D:\Projects\FoleyCutter\Studio-Test-20261216-195727\engine'
..\python.exe -B -m foley_engine verify --export 'D:\Projects\FoleyCutter\foley-sound-studio\.local\e2e-2026-12-16T18-59-43-847Z-c3f4b245\export\foley-export-20261216T190031Z-c9cc21b7'
Pop-Location

# Doctor positive Installation (Exit 0, approved false)
pwsh -NoProfile -File scripts/doctor.ps1 -Config (Resolve-Path '../Studio-Test-20261216-195727/.local/tools.json').Path -Label studio-00dfd6e -NpmLock (Resolve-Path '../Studio-Test-20261216-195727/package-lock.json').Path

# Doctor Negativfall (Exit 2 erwartet)
pwsh -NoProfile -File scripts/doctor.ps1 -Config "$pwd/.local/negative35.json" -Label reject-00dfd6e

# Release-/Evidenzprüfung im Kit (Exit 2 erwartet, 109 offene Nachweise)
cd 'D:\Projects\FoleyCutter\Foley_Sound_Studio_Starter_Kit_V3_2'
python3.12 -B agent/release_evidence.py --root ../foley-sound-studio --record ../foley-sound-studio/docs/release_evidence.json
```

## Hinweise und nächste Schritte
- Der `ELECTRON_RUN_AS_NODE=1`-Wert des Harness-Prozesses ist kein Produktfehler; ohne Rücknahme startet Electron als Node. Der Quell-E2E sollte nicht parallel zur vollen Python-Suite laufen; ein solcher Lauf blieb in einer Vorrunde unter Last an einer Warnungs-Checkbox hängen, die isolierten Läufe bestanden. Ursache nicht als Produktfehler bestätigt.
- 4 Kriterien bestanden, 5 blocked, 97 not_run. Die 109 offenen Pflichtbelege und die zurückgestellten T19/T46/T47 bleiben bestehen; es gibt keine Freigabe.
- Die bisherigen Belege unter den Suffixen `35` bis `ba8cc04` bleiben unverändert; neue Belege tragen Suffix `00dfd6e` und den Laufzeit-Commit `00dfd6e…`.
- Weitere UI-Pfade wurden auf vorangehenden Laufzeitständen ohne Befund geprüft: ZIP-/verwalteter Export und Loop-Vorschlag ([Exportlog](evidence/ui-export-formats-40b60ed.txt), [Looplog](evidence/ui-loop-propose-40b60ed.txt)), Pfeiltasten-/Modal-/Vorschlagsproben ([Pfeilprobe](evidence/ui-arrow-source-0e718cc.txt), [Modalprobe](evidence/ui-modal-shortcut-48a017c.txt), [Vorschlagsprobe](evidence/ui-revision-probe-0e718cc.txt)), Escape-Probe ([Log](evidence/ui-escape-dialogs-d2d2a48.txt)), Stapel-Reopen-Probe ([Log](evidence/ui-batch-reopen-7855e69.txt)), Abbruch-Probe ([Log](evidence/ui-batch-cancel-retry-dceafcc.txt)), Ende-Probe ([Log](evidence/ui-space-after-end-d104e50.txt)), Sequenzproben ([Seiten](evidence/ui-sequence-pages-b2917a8.txt), [Gesamt](evidence/ui-sequence-allpages-b2917a8.txt), [Runden](evidence/ui-sequence-rounds-b2917a8.txt)), Close-Failure-Probe ([Log](evidence/ui-close-failure-after-9d08883.txt)), Batch-Pause ([Bericht](evidence/ui-batch-pause-33c2da1.json)), Recovery mit alten Schaltflächen ([Abschluss](evidence/ui-export-recovery-finish-full-02eb2df.json), [Zurückrollen](evidence/ui-export-recovery-rollback-full-02eb2df.json)).
- P0a bleibt offen: Lizenzinventar und Paketentscheidung sind nicht freigegeben. G0 bleibt ohne Hörtest, G1 ohne vollständige Crash-Matrix, G3/G2/G4 bleiben zurückgestellt.
- **Offene Grenzen:** Der Pending-Einstieg ist im UI für Ordner/ZIP belegt; der Managed-Einstieg bei 0 akzeptierten Varianten ist auf Engine-/Vertragsebene getestet, aber nicht per UI-Probe. Für Ordner/ZIP ist ein freiwilliger Abbruch eines gültigen Stagings bei weiterhin gültiger Freigabe derzeit nur über den Engine-Aufruf `export.recover` mit `action=rollback` möglich.
- Der 201er-Export, die UI-Zusatzproben und die 35-Schritt-E2E-Abdeckung ersetzen keine vollständigen Abnahmetests der jeweiligen T-IDs.
- Das Paket wurde aus Laufzeit-Commit `00dfd6e…` gebaut; spätere Dokumentation und Evidenz sind nicht im Paket.
