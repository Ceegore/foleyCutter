# Foley Sound Studio – QA-Bericht (Stand 2026-12-16)

**Umgebung:** Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM. Kein Release, kein Gate bestanden, keine Abnahme.
**Laufzeit-Commit:** `8c0b05472defed972b1d8fe798e3077fdaecb26e`
**Paket:** `out/Studio-Windows-x64-20261216-155348/manifest.json`, SHA256 `42fc3e12a3ab82b201b8f7271dd7df40450e5cd21b67c3b649b67e35de1f03c9`; 5480 Dateien inkl. Manifest und Installer, 1169130382 Bytes ([package-8c0b054.txt](evidence/package-8c0b054.txt), [Paketinfo](evidence/package-8c0b054-info.json)).
**Privates Testziel:** `../Studio-Test-20261216-155348` ([install-8c0b054.txt](evidence/install-8c0b054.txt)). Die bestehenden Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.

## Ergebnisübersicht
- **4 bestandene Kriterien:** T01 (101 identische Kopien in verschachteltem Ordner, Reimport dedupliziert), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-8c0b054.txt](evidence/target-8c0b054.txt), [studio-8c0b054-verify.json](evidence/studio-8c0b054-verify.json), [wal-8c0b054.txt](evidence/wal-8c0b054.txt)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- **P0a:** `in_progress`; Inventory erneuert, Lizenz-/Paketprüfung aber weiter `approved false` ([inventory-8c0b054.txt](evidence/inventory-8c0b054.txt)); übrige Karten blocked durch das P0a-Gate. Kein Gate-Approval.
- **Release-Check (Kit):** Exit 2 erwartet; 109 offene Nachweise (99 Tests + 10 Zusatzprüfungen), zurückgestellt T19, T46, T47 ([release-check-8c0b054.json](evidence/release-check-8c0b054.json)).
- **Zurückgestellt vom Nutzer:** Hörtest, G2, nicht geprüftes ML-Modell.
- **Performance 500 Videos:** keine vollständige Gesamtmessung; der 500er-UI-Lauf misst Bedienung und Seitenwechsel, nicht Import/Stapel/Gesamtsystem ([scale500-8c0b054.txt](evidence/scale500-8c0b054.txt)).

## Behebung der Prüfbefunde
Die Befunde B01–B69 aus den vorangehenden Runden wurden bestätigt und behoben.

**B70 (Niedrig) in dieser Runde behoben: Irreführende Recovery-Auswahl bei Ordner/ZIP.** Der Dialog bot nach `DELIVERY_PENDING` für Ordner und ZIP wie bei Managed **Unterbrochenen Export abschließen** und **Unterbrochenen Export zurückrollen** an. Die Engine entscheidet bei Ordner/ZIP jedoch nach dem tatsächlichen Zustand: Ein gültiger Endstand wird immer übernommen, ein fehlender Endstand immer verworfen; der angeforderte `action`-Wert ändert das Ergebnis nicht. Ein Klick auf „zurückrollen“ bei gültigem Endstand hätte deshalb „abgeschlossen“ gemeldet. Behoben: Bei Ordnern und ZIP gibt es nur noch **Unterbrochenen Export auflösen**; die Anwendung zeigt das tatsächliche Ergebnis (übernommen oder zurückgerollt). Bei Managed bleiben die beiden echten Entscheidungen. Die Anleitung (Abschnitte 10 und 14) wurde korrigiert. Belege: Ordner-Probe mit gültigem Endstand → „Unterbrochener Export abgeschlossen (1 Eintrag)“, anschließend erfolgreicher Voll-Export ([Bericht](evidence/ui-recovery-finish-8c0b054.json), [Log](evidence/ui-recovery-finish-8c0b054.txt)); Ordner-Probe mit fehlendem Endstand → „Unterbrochener Export zurückgerollt“, anschließend erfolgreicher Voll-Export ([Bericht](evidence/ui-recovery-rollback-8c0b054.json), [Log](evidence/ui-recovery-rollback-8c0b054.txt)).

**Managed-Recovery.** Die bislang fehlende End-to-End-Prüfung ist nachgeholt: Zwei Engine-Tests simulieren einen Managed-Absturz nach der Intent-/Staging-Vorbereitung (über einen vor `_publish` unterbrochenen Lauf) und prüfen **Abschließen** sowie **Zurückrollen** ([Log](evidence/managed-recovery-tests-8c0b054.txt)). Die Managed-UI-Probe bestätigt mit einem solchen Fixture den Weg über Ziel- und Arbeitsverzeichnis-Token bis zur Wiederherstellung und zu einem erneuten Voll-Export („keine Änderungen“) ([Bericht](evidence/ui-managed-recovery-8c0b054.json), [Log](evidence/ui-managed-recovery-8c0b054.txt)).

**B68/B69 aus den Vorrunden.** Die Recovery-Aktionen (B68) und der vollständige Folder-/ZIP-Voll-Export nach Baseline (B69) bleiben gültig; die aktuelle Ordner-Probe verwendet den neuen Auflösen-Button und den Voll-Export. Die Vorgängerbelege mit den zwei alten Schaltflächen bleiben historisch erhalten.

## Test- und Laufzeitprotokolle
- **Python gesamt:** 249 gesammelt, 245 bestanden, 4 übersprungen, Exit 0, 455,13 s ([full-8c0b054.txt](evidence/full-8c0b054.txt)); die 4 Skips sind POSIX-/Symlink-Portabilitätsfälle in `scripts/test_toolchain.py`.
- **Ziel-Suite:** 28 passed, Exit 0, 38,67 s ([target-8c0b054.txt](evidence/target-8c0b054.txt)).
- **SQLite-/WAL-Gate:** 19 passed, 50 deselected, Exit 0 ([wal-8c0b054.txt](evidence/wal-8c0b054.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests, Exit 0 ([desktop-8c0b054.txt](evidence/desktop-8c0b054.txt)).
- **Quell-E2E:** Exit 0; 35 Schritte, echte Wiedergabe, WAV-Export, 0 Renderer-Fehler; Wiedergabefortschritt 0 → 0,137703 s; Dauer 118,19 s ([e2e-source-8c0b054.txt](evidence/e2e-source-8c0b054.txt)).
- **Skalen-E2E:** Exit 0; 500 Quellen, 20 Seitenwechsel, p50 103 ms/p95 198 ms ([scale500-8c0b054.txt](evidence/scale500-8c0b054.txt)).
- **Installierter E2E:** Exit 0; 35 Schritte, Wiedergabe 0 → 0,0657 s, 1 Export, 0 Page-Errors; Dauer 132,10 s ([installed-8c0b054.txt](evidence/installed-8c0b054.txt)).
- **Installierter Export:** `foley_engine verify --export` Exit 0, `status ok`, 1 Eintrag, keine Issues ([verify-8c0b054.txt](evidence/verify-8c0b054.txt)).
- **Doctor:** positive Installation Exit 0, `verified true`, `approved false`; Negativfall mit älterem Python Exit 2, `SQLITE_WAL_FIX_NOT_EVIDENCED (version=3.49.1)` ([studio-8c0b054-verify.json](evidence/studio-8c0b054-verify.json), [studio-8c0b054.txt](evidence/studio-8c0b054.txt), [reject-8c0b054-verify.json](evidence/reject-8c0b054-verify.json), [reject-8c0b054.txt](evidence/reject-8c0b054.txt)).
- **UI-Zusatzprobe 201 Kandidaten (Quell-App):** Deferred-Filter, Tastatur A/D/S mit Warnbestätigung, 201er-Bulk und Undo (201/201), Auftragstabelle über 202 Einträge, Markdown-Übernahme, manuelle Zuordnung, Namensvorschau über 201 Einträge mit Sperrstatus ([ui-review-requests-8c0b054.json](evidence/ui-review-requests-8c0b054.json), [Log](evidence/ui-review-requests-8c0b054.txt)).
- **Ordner-Recovery-Proben (Quell-App, Fixture mit einem akzeptierten Kandidaten):** Auflösen eines gültigen Endstands und eines fehlenden Endstands, jeweils mit anschließendem Voll-Export ([Abschluss](evidence/ui-recovery-finish-8c0b054.json), [Zurückrollen](evidence/ui-recovery-rollback-8c0b054.json)).
- **Managed-Recovery:** Engine-Tests für Abschluss und Zurückrollen ([Log](evidence/managed-recovery-tests-8c0b054.txt)); UI-Probe mit Ziel-/Arbeitsverzeichnis-Token, abgeschlossenem Lauf und erneutem Voll-Export ([Bericht](evidence/ui-managed-recovery-8c0b054.json)).
- **Installierter 201-Varianten-Export:** Exit 0; Vorschau 142,23 s, Export 265,97 s, Erfolg „… 201 Datei(en) · verifiziert“, 201 WAVs rekursiv, 403 Dateien; auf Paket `20261216-155348` ([Bericht](evidence/ui-export201-installed-8c0b054.json)).

## Reproduktion

```powershell
# Im Produkt-Repo D:\Projects\FoleyCutter\foley-sound-studio
# Wichtig: Der Harness-Prozess darf ELECTRON_RUN_AS_NODE nicht gesetzt lassen.
Remove-Item Env:ELECTRON_RUN_AS_NODE -ErrorAction Ignore
$node = 'C:\Users\user\AppData\Roaming\fnm\node-versions\v22.23.4\installation\node.exe'

# Python gesamt (Exit 0)
$env:PYTHONPATH="$pwd/engine"; $env:PYTHONUTF8='1'
.venv/Scripts/python -B -m pytest -p no:cacheprovider -o addopts="" -q --tb=short engine/tests scripts/test_toolchain.py scripts/test_win_metrics.py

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
$tag = '20261216-155348'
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
Push-Location 'D:\Projects\FoleyCutter\Studio-Test-20261216-155348\engine'
..\python.exe -B -m foley_engine verify --export 'D:\Projects\FoleyCutter\foley-sound-studio\.local\e2e-2026-12-16T14-55-22-603Z-b408d938\export\foley-export-20261216T145554Z-10f27f4c'
Pop-Location

# Doctor positive Installation (Exit 0, approved false)
pwsh -NoProfile -File scripts/doctor.ps1 -Config (Resolve-Path '../Studio-Test-20261216-155348/.local/tools.json').Path -Label studio-8c0b054 -NpmLock (Resolve-Path '../Studio-Test-20261216-155348/package-lock.json').Path

# Doctor Negativfall (Exit 2 erwartet)
pwsh -NoProfile -File scripts/doctor.ps1 -Config "$pwd/.local/negative35.json" -Label reject-8c0b054

# Release-/Evidenzprüfung im Kit (Exit 2 erwartet, 109 offene Nachweise)
cd 'D:\Projects\FoleyCutter\Foley_Sound_Studio_Starter_Kit_V3_2'
python3.12 -B agent/release_evidence.py --root ../foley-sound-studio --record ../foley-sound-studio/docs/release_evidence.json
```

## Hinweise und nächste Schritte
- Der `ELECTRON_RUN_AS_NODE=1`-Wert des Harness-Prozesses ist kein Produktfehler; ohne Rücknahme startet Electron als Node. Der Quell-E2E sollte nicht parallel zur vollen Python-Suite laufen; ein solcher Lauf blieb in einer Vorrunde unter Last an einer Warnungs-Checkbox hängen, die isolierten Läufe bestanden. Ursache nicht als Produktfehler bestätigt.
- 4 Kriterien bestanden, 5 blocked, 97 not_run. Die 109 offenen Pflichtbelege und die zurückgestellten T19/T46/T47 bleiben bestehen; es gibt keine Freigabe.
- Die bisherigen Belege unter den Suffixen `35`, `2a4cdb5`, `98d0766`, `6ebde74`, `7199e5d`, `40b60ed`, `0e718cc`, `48a017c`, `ae1a7ec`, `eee8df7`, `8470cf9`, `b2917a8`, `c84bfbf`, `d2d2a48`, `7855e69`, `dceafcc`, `d104e50`, `f1760fa`, `85da898`, `7db9fb4`, `14175c4`, `c55d000`, `4f90805`, `d5a1308`, `52cd8ab`, `1ddc539`, `9d08883`, `33c2da1`, `37cd937`, `3e98422` und `02eb2df` bleiben unverändert; neue Belege tragen Suffix `8c0b054` und den Laufzeit-Commit `8c0b054…`.
- Weitere UI-Pfade wurden auf vorangehenden Laufzeitständen ohne Befund geprüft: ZIP-/verwalteter Export und Loop-Vorschlag ([Exportlog](evidence/ui-export-formats-40b60ed.txt), [Looplog](evidence/ui-loop-propose-40b60ed.txt)), Pfeiltasten-/Modal-/Vorschlagsproben ([Pfeilprobe](evidence/ui-arrow-source-0e718cc.txt), [Modalprobe](evidence/ui-modal-shortcut-48a017c.txt), [Vorschlagsprobe](evidence/ui-revision-probe-0e718cc.txt)), Escape-Probe ([Log](evidence/ui-escape-dialogs-d2d2a48.txt)), Stapel-Reopen-Probe ([Log](evidence/ui-batch-reopen-7855e69.txt)), Abbruch-Probe ([Log](evidence/ui-batch-cancel-retry-dceafcc.txt)), Ende-Probe ([Log](evidence/ui-space-after-end-d104e50.txt)), Sequenzproben ([Seiten](evidence/ui-sequence-pages-b2917a8.txt), [Gesamt](evidence/ui-sequence-allpages-b2917a8.txt), [Runden](evidence/ui-sequence-rounds-b2917a8.txt)), Close-Failure-Probe ([Log](evidence/ui-close-failure-after-9d08883.txt)), Batch-Pause ([Bericht](evidence/ui-batch-pause-33c2da1.json)), Recovery mit alten Schaltflächen ([Abschluss](evidence/ui-export-recovery-finish-full-02eb2df.json), [Zurückrollen](evidence/ui-export-recovery-rollback-full-02eb2df.json)).
- P0a bleibt offen: Lizenzinventar und Paketentscheidung sind nicht freigegeben. G0 bleibt ohne Hörtest, G1 ohne vollständige Crash-Matrix, G3/G2/G4 bleiben zurückgestellt.
- **Offener Prüfpunkt:** Für Ordner/ZIP mit gültigem Staging und fehlendem Endstand liefert `recover_target` die Aktion `publish_after_guard`; der öffentliche Recovery-Aufruf normalisiert diesen Zwischenzustand aber zu `invalid` und bietet kein kontrolliertes Veröffentlichen/Abbrechen. Der Sachverhalt ist aus dem Code abgeleitet und noch nicht mit einem Fixture belegt.
- Der 201er-Export, die UI-Zusatzproben und die 35-Schritt-E2E-Abdeckung ersetzen keine vollständigen Abnahmetests der jeweiligen T-IDs.
- Das Paket wurde aus Laufzeit-Commit `8c0b054…` gebaut; spätere Dokumentation und Evidenz sind nicht im Paket.
