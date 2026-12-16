# Foley Sound Studio – QA-Bericht (Stand 2026-12-16)

**Umgebung:** Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM. Kein Release, kein Gate bestanden, keine Abnahme.
**Laufzeit-Commit:** `eee8df72a0413d1b9133ef80a3fbb0e8cb24213a`
**Paket:** `out/Studio-Windows-x64-20261216-032327/manifest.json`, SHA256 `1d006ecc7dd0a36e4f69cc0c72aba390ef013f390dfabf538f98b2dba2b6dad0`; 5480 Dateien inkl. Manifest und Installer, 1169122923 Bytes ([package-eee8df7.txt](evidence/package-eee8df7.txt), [Paketinfo](evidence/package-eee8df7-info.json)).
**Privates Testziel:** `../Studio-Test-20261216-032327` ([install-eee8df7.txt](evidence/install-eee8df7.txt)). Die bestehenden Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.

## Ergebnisübersicht
- **4 bestandene Kriterien:** T01 (101 identische Kopien in verschachteltem Ordner, Reimport dedupliziert), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-eee8df7.txt](evidence/target-eee8df7.txt), [studio-eee8df7-verify.json](evidence/studio-eee8df7-verify.json), [wal-eee8df7.txt](evidence/wal-eee8df7.txt)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- **P0a:** `in_progress`; Inventory erneuert, Lizenz-/Paketprüfung aber weiter `approved false` ([inventory-eee8df7.txt](evidence/inventory-eee8df7.txt)); übrige Karten blocked durch das P0a-Gate. Kein Gate-Approval.
- **Release-Check (Kit):** Exit 2 erwartet; 109 offene Nachweise (99 Tests + 10 Zusatzprüfungen), zurückgestellt T19, T46, T47 ([release-check-eee8df7.json](evidence/release-check-eee8df7.json)).
- **Zurückgestellt vom Nutzer:** Hörtest, G2, nicht geprüftes ML-Modell.
- **Performance 100/500 Videos:** keine vollständige Gesamtmessung; der 500er-UI-Lauf misst Bedienung und Seitenwechsel, nicht Import/Stapel/Gesamtsystem ([scale500-eee8df7.txt](evidence/scale500-eee8df7.txt)).

## Behebung der Prüfbefunde
Die Befunde B01–B45 aus den vorangehenden Runden wurden bestätigt und behoben. In dieser Runde kam B46 hinzu: Sequenz/Endlos starteten immer bei der ersten sichtbaren Variante. Der Plan verlangt als Start die aktuell ausgewählte oder erste gefilterte Variante. Reproduziert mit ausgewähltem `uibench_v002.wav` (0,5 s): Die Sequenz spielte zuerst die erste Variante mit 0,121 s. Behoben durch Rotation der Spielliste auf die aktive Variante, sofern sie enthalten ist; die relative Reihenfolge bleibt stabil und `sequence_once` spielt alle Einträge einmal. Die Nachprobe bestätigt 0,5 s als ersten Clip ([Sequenzprobe](evidence/ui-sequence-start-eee8df7.txt)). Die Bedienungsanleitung beschreibt den Start.

## Test- und Laufzeitprotokolle
- **Python gesamt:** 242 gesammelt, 238 bestanden, 4 übersprungen, Exit 0, 273,12 s ([full-eee8df7.txt](evidence/full-eee8df7.txt)); die 4 Skips sind POSIX-/Symlink-Portabilitätsfälle in `scripts/test_toolchain.py`.
- **Ziel-Suite:** 28 passed, Exit 0, 24,94 s ([target-eee8df7.txt](evidence/target-eee8df7.txt)).
- **SQLite-/WAL-Gate:** 19 passed, 50 deselected, Exit 0 ([wal-eee8df7.txt](evidence/wal-eee8df7.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests, Exit 0 ([desktop-eee8df7.txt](evidence/desktop-eee8df7.txt)).
- **Quell-E2E:** Exit 0; 21 Schritte, echte Wiedergabe, WAV-Export, 0 Renderer-Fehler; Wiedergabefortschritt 0 → 0,115434 s; Dauer 86,20 s ([e2e-source-eee8df7.txt](evidence/e2e-source-eee8df7.txt)). Enthält `sequence-start-active`, `playback-revision-stop` und `playback-reject-stop`.
- **Skalen-E2E:** Exit 0; 500 Quellen, 20 Seitenwechsel, p50 71 ms/p95 127 ms ([scale500-eee8df7.txt](evidence/scale500-eee8df7.txt)). Die Werte sind lokale Stichproben, kein 16-GB-Garantiewert.
- **Installierter E2E:** Exit 0; 21 Schritte, Wiedergabe 0 → 0,105919 s, 1 Export, 0 Page-Errors; Dauer 92,14 s ([installed-eee8df7.txt](evidence/installed-eee8df7.txt)).
- **Installierter Export:** `foley_engine verify --export` Exit 0, `status ok`, 1 Eintrag, keine Issues ([verify-eee8df7.txt](evidence/verify-eee8df7.txt)).
- **Doctor:** positive Installation Exit 0, `verified true`, `approved false`; Negativfall mit älterem Python Exit 2, `SQLITE_WAL_FIX_NOT_EVIDENCED (version=3.49.1)` ([studio-eee8df7-verify.json](evidence/studio-eee8df7-verify.json), [studio-eee8df7.txt](evidence/studio-eee8df7.txt), [reject-eee8df7-verify.json](evidence/reject-eee8df7-verify.json), [reject-eee8df7.txt](evidence/reject-eee8df7.txt)).
- **UI-Zusatzprobe 201 Kandidaten (Quell-App):** Deferred-Filter, Tastatur A/D/S mit Warnbestätigung, 201er-Bulk und Undo (201/201), Auftragstabelle über 202 Einträge, Markdown-Übernahme, manuelle Zuordnung, Namensvorschau über 201 Einträge mit Sperrstatus ([ui-review-requests-eee8df7.json](evidence/ui-review-requests-eee8df7.json), [Log](evidence/ui-review-requests-eee8df7.txt)).
- **Sequenzstart-Probe (Quell-App):** Gewählt `uibench_v002.wav` (0,5 s), Sequenz gestartet; erster Clip hat 0,5 s, nicht 0,121 s des ersten sichtbaren Kandidaten ([Log](evidence/ui-sequence-start-eee8df7.txt)).
- **Installierter 201-Varianten-Export:** Exit 0; Vorschau 84,00 s, Export 164,25 s, Erfolg „… 201 Datei(en) · verifiziert“, 201 WAVs rekursiv, 403 Dateien; auf Paket `20261216-032327` ([Bericht](evidence/ui-export201-installed-eee8df7.json)).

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

# Quell-E2E (Exit 0, Mehrquellen-Modus mit 21 Schritten)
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
$tag = '20261216-032327'
$paket = "out/Studio-Windows-x64-$tag"
$ziel = "D:\Projects\FoleyCutter\Studio-Test-$tag"
npm run renderer:build
.venv/Scripts/python -B scripts/inventory.py
.venv/Scripts/python -B scripts/package.py build --output $paket
$hash = (Get-FileHash "$paket/manifest.json" -Algorithm SHA256).Hash.ToLower()
pwsh -NoProfile -File "$paket/Install.ps1" -ManifestSha256 $hash -Destination $ziel

# Installierter E2E (Exit 0, 21 Schritte)
$env:FOLEY_E2E_INSTALLED = $ziel
$env:FOLEY_E2E_MULTI = '1'
& $node apps/desktop/tests/product.e2e.mjs
Remove-Item Env:FOLEY_E2E_INSTALLED,Env:FOLEY_E2E_MULTI -ErrorAction Ignore
```

```powershell
# Export-Verifikation mit der installierten Engine (Exit 0)
Push-Location 'D:\Projects\FoleyCutter\Studio-Test-20261216-032327\engine'
..\python.exe -B -m foley_engine verify --export 'D:\Projects\FoleyCutter\foley-sound-studio\.local\e2e-2026-12-16T02-24-27-955Z-a2a443f9\export\foley-export-20261216T022448Z-598ed674'
Pop-Location

# Doctor positive Installation (Exit 0, approved false)
pwsh -NoProfile -File scripts/doctor.ps1 -Config (Resolve-Path '../Studio-Test-20261216-032327/.local/tools.json').Path -Label studio-eee8df7 -NpmLock (Resolve-Path '../Studio-Test-20261216-032327/package-lock.json').Path

# Doctor Negativfall (Exit 2 erwartet)
pwsh -NoProfile -File scripts/doctor.ps1 -Config "$pwd/.local/negative35.json" -Label reject-eee8df7

# Release-/Evidenzprüfung im Kit (Exit 2 erwartet, 109 offene Nachweise)
cd 'D:\Projects\FoleyCutter\Foley_Sound_Studio_Starter_Kit_V3_2'
python3.12 -B agent/release_evidence.py --root ../foley-sound-studio --record ../foley-sound-studio/docs/release_evidence.json
```

## Hinweise und nächste Schritte
- Der `ELECTRON_RUN_AS_NODE=1`-Wert des Harness-Prozesses ist kein Produktfehler; ohne Rücknahme startet Electron als Node. Die gepinnte Node-Version 22.23.4 und die lokale `.venv` sind zu verwenden.
- 4 Kriterien bestanden, 5 blocked, 97 not_run. Die 109 offenen Pflichtbelege und die zurückgestellten T19/T46/T47 bleiben bestehen; es gibt keine Freigabe.
- Die bisherigen Belege unter den Suffixen `35`, `2a4cdb5`, `98d0766`, `6ebde74`, `7199e5d`, `40b60ed`, `0e718cc`, `48a017c` und `ae1a7ec` bleiben unverändert; neue Belege tragen Suffix `eee8df7` und den Laufzeit-Commit `eee8df7…`.
- Weitere UI-Pfade wurden auf vorangehenden Laufzeitständen ohne Befund geprüft: ZIP-/verwalteter Export und Loop-Vorschlag ([Exportlog](evidence/ui-export-formats-40b60ed.txt), [Looplog](evidence/ui-loop-propose-40b60ed.txt)), Pfeiltasten-/Modal-/Vorschlagsproben ([Pfeilprobe](evidence/ui-arrow-source-0e718cc.txt), [Modalprobe](evidence/ui-modal-shortcut-48a017c.txt), [Vorschlagsprobe](evidence/ui-revision-probe-0e718cc.txt)) sowie Wiedergabestopp-Proben ([Ablehnungsprobe](evidence/ui-playback-reject-ae1a7ec.txt), [Revisionsprobe](evidence/ui-playback-revision-ae1a7ec.txt)). Der aktuelle 21-Schritt-E2E enthält deren Regressionen.
- P0a bleibt offen: Lizenzinventar und Paketentscheidung sind nicht freigegeben. G0 bleibt ohne Hörtest, G1 ohne vollständige Crash-Matrix, G3/G2/G4 bleiben zurückgestellt.
- Der 201er-Export, die UI-Zusatzproben und die 21-Schritt-E2E-Abdeckung ersetzen keine vollständigen Abnahmetests der jeweiligen T-IDs.
- Das Paket wurde vor dieser Dokumentationsänderung aus Laufzeit-Commit `eee8df7…` gebaut; spätere reine Dokumentations- und Evidenzänderungen sind nicht rückwirkend im Paket.
