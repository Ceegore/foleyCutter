# Foley Sound Studio – QA-Bericht (Stand 2026-12-16)

**Umgebung:** Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM. Kein Release, kein Gate bestanden, keine Abnahme.
**Laufzeit-Commit:** `8470cf90e0678b7b58bef15d4db9024e2c34b755`
**Paket:** `out/Studio-Windows-x64-20261216-034405/manifest.json`, SHA256 `0c7d1ebb27a661c60da1c24010e6fd86e2003d60d945d3b567e2b021ae294c25`; 5480 Dateien inkl. Manifest und Installer, 1169122925 Bytes ([package-8470cf9.txt](evidence/package-8470cf9.txt), [Paketinfo](evidence/package-8470cf9-info.json)).
**Privates Testziel:** `../Studio-Test-20261216-034405` ([install-8470cf9.txt](evidence/install-8470cf9.txt)). Die bestehenden Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.

## Ergebnisübersicht
- **4 bestandene Kriterien:** T01 (101 identische Kopien in verschachteltem Ordner, Reimport dedupliziert), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-8470cf9.txt](evidence/target-8470cf9.txt), [studio-8470cf9-verify.json](evidence/studio-8470cf9-verify.json), [wal-8470cf9.txt](evidence/wal-8470cf9.txt)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- **P0a:** `in_progress`; Inventory erneuert, Lizenz-/Paketprüfung aber weiter `approved false` ([inventory-8470cf9.txt](evidence/inventory-8470cf9.txt)); übrige Karten blocked durch das P0a-Gate. Kein Gate-Approval.
- **Release-Check (Kit):** Exit 2 erwartet; 109 offene Nachweise (99 Tests + 10 Zusatzprüfungen), zurückgestellt T19, T46, T47 ([release-check-8470cf9.json](evidence/release-check-8470cf9.json)).
- **Zurückgestellt vom Nutzer:** Hörtest, G2, nicht geprüftes ML-Modell.
- **Performance 100/500 Videos:** keine vollständige Gesamtmessung; der 500er-UI-Lauf misst Bedienung und Seitenwechsel, nicht Import/Stapel/Gesamtsystem ([scale500-8470cf9.txt](evidence/scale500-8470cf9.txt)).

## Behebung der Prüfbefunde
Die Befunde B01–B46 aus den vorangehenden Runden wurden bestätigt und behoben. In dieser Runde kam B47 hinzu: Die nicht-modale Bulk-Bestätigung (`role="dialog"`, `aria-modal="false"`) übernahm keinen Fokus; die B44-Sperre prüfte nur `aria-modal="true"`. Bei offener Bestätigung und Fokus auf dem Bulk-Button lehnte `D` die aktive Variante ab, während die Bestätigung offenblieb. Behoben durch Erweiterung der CenterView-Sperre auf jeden `role="dialog"` bzw. jedes `aria-modal="true"`-Element. Die Nachprobe bestätigt die unveränderte Bewertung ([Bulk-Probe](evidence/ui-bulk-confirm-8470cf9.txt)). Die Bedienungsanleitung nennt bereits jeden geöffneten Dialog als Sperre.

## Test- und Laufzeitprotokolle
- **Python gesamt:** 242 gesammelt, 238 bestanden, 4 übersprungen, Exit 0, 268,37 s ([full-8470cf9.txt](evidence/full-8470cf9.txt)); die 4 Skips sind POSIX-/Symlink-Portabilitätsfälle in `scripts/test_toolchain.py`.
- **Ziel-Suite:** 28 passed, Exit 0, 24,02 s ([target-8470cf9.txt](evidence/target-8470cf9.txt)).
- **SQLite-/WAL-Gate:** 19 passed, 50 deselected, Exit 0 ([wal-8470cf9.txt](evidence/wal-8470cf9.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests, Exit 0 ([desktop-8470cf9.txt](evidence/desktop-8470cf9.txt)).
- **Quell-E2E:** Exit 0; 22 Schritte, echte Wiedergabe, WAV-Export, 0 Renderer-Fehler; Wiedergabefortschritt 0 → 0,114675 s; Dauer 95,94 s ([e2e-source-8470cf9.txt](evidence/e2e-source-8470cf9.txt)). Enthält `modal-shortcut-guard`, `bulk-confirm-shortcut-guard`, `playback-revision-stop`, `playback-reject-stop` und `sequence-start-active`.
- **Skalen-E2E:** Exit 0; 500 Quellen, 20 Seitenwechsel, p50 73 ms/p95 106 ms ([scale500-8470cf9.txt](evidence/scale500-8470cf9.txt)). Die Werte sind lokale Stichproben, kein 16-GB-Garantiewert.
- **Installierter E2E:** Exit 0; 22 Schritte, Wiedergabe 0 → 0,122271 s, 1 Export, 0 Page-Errors; Dauer 94,77 s ([installed-8470cf9.txt](evidence/installed-8470cf9.txt)).
- **Installierter Export:** `foley_engine verify --export` Exit 0, `status ok`, 1 Eintrag, keine Issues ([verify-8470cf9.txt](evidence/verify-8470cf9.txt)).
- **Doctor:** positive Installation Exit 0, `verified true`, `approved false`; Negativfall mit älterem Python Exit 2, `SQLITE_WAL_FIX_NOT_EVIDENCED (version=3.49.1)` ([studio-8470cf9-verify.json](evidence/studio-8470cf9-verify.json), [studio-8470cf9.txt](evidence/studio-8470cf9.txt), [reject-8470cf9-verify.json](evidence/reject-8470cf9-verify.json), [reject-8470cf9.txt](evidence/reject-8470cf9.txt)).
- **UI-Zusatzprobe 201 Kandidaten (Quell-App):** Deferred-Filter, Tastatur A/D/S mit Warnbestätigung, 201er-Bulk und Undo (201/201), Auftragstabelle über 202 Einträge, Markdown-Übernahme, manuelle Zuordnung, Namensvorschau über 201 Einträge mit Sperrstatus ([ui-review-requests-8470cf9.json](evidence/ui-review-requests-8470cf9.json), [Log](evidence/ui-review-requests-8470cf9.txt)).
- **Bulk-Bestätigungs-Probe (Quell-App):** Aktive Variante markiert, „Ablehnen (1)“ geöffnet, Fokus außerhalb der Bestätigung; `D` änderte die Bewertung nicht, die Bestätigung blieb offen ([Log](evidence/ui-bulk-confirm-8470cf9.txt)).
- **Installierter 201-Varianten-Export:** Exit 0; Vorschau 84,39 s, Export 159,99 s, Erfolg „… 201 Datei(en) · verifiziert“, 201 WAVs rekursiv, 403 Dateien; auf Paket `20261216-034405` ([Bericht](evidence/ui-export201-installed-8470cf9.json)).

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

# Quell-E2E (Exit 0, Mehrquellen-Modus mit 22 Schritten)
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
$tag = '20261216-034405'
$paket = "out/Studio-Windows-x64-$tag"
$ziel = "D:\Projects\FoleyCutter\Studio-Test-$tag"
npm run renderer:build
.venv/Scripts/python -B scripts/inventory.py
.venv/Scripts/python -B scripts/package.py build --output $paket
$hash = (Get-FileHash "$paket/manifest.json" -Algorithm SHA256).Hash.ToLower()
pwsh -NoProfile -File "$paket/Install.ps1" -ManifestSha256 $hash -Destination $ziel

# Installierter E2E (Exit 0, 22 Schritte)
$env:FOLEY_E2E_INSTALLED = $ziel
$env:FOLEY_E2E_MULTI = '1'
& $node apps/desktop/tests/product.e2e.mjs
Remove-Item Env:FOLEY_E2E_INSTALLED,Env:FOLEY_E2E_MULTI -ErrorAction Ignore
```

```powershell
# Export-Verifikation mit der installierten Engine (Exit 0)
Push-Location 'D:\Projects\FoleyCutter\Studio-Test-20261216-034405\engine'
..\python.exe -B -m foley_engine verify --export 'D:\Projects\FoleyCutter\foley-sound-studio\.local\e2e-2026-12-16T02-45-08-460Z-33affcdf\export\foley-export-20261216T024529Z-98cc52e6'
Pop-Location

# Doctor positive Installation (Exit 0, approved false)
pwsh -NoProfile -File scripts/doctor.ps1 -Config (Resolve-Path '../Studio-Test-20261216-034405/.local/tools.json').Path -Label studio-8470cf9 -NpmLock (Resolve-Path '../Studio-Test-20261216-034405/package-lock.json').Path

# Doctor Negativfall (Exit 2 erwartet)
pwsh -NoProfile -File scripts/doctor.ps1 -Config "$pwd/.local/negative35.json" -Label reject-8470cf9

# Release-/Evidenzprüfung im Kit (Exit 2 erwartet, 109 offene Nachweise)
cd 'D:\Projects\FoleyCutter\Foley_Sound_Studio_Starter_Kit_V3_2'
python3.12 -B agent/release_evidence.py --root ../foley-sound-studio --record ../foley-sound-studio/docs/release_evidence.json
```

## Hinweise und nächste Schritte
- Der `ELECTRON_RUN_AS_NODE=1`-Wert des Harness-Prozesses ist kein Produktfehler; ohne Rücknahme startet Electron als Node. Die gepinnte Node-Version 22.23.4 und die lokale `.venv` sind zu verwenden.
- 4 Kriterien bestanden, 5 blocked, 97 not_run. Die 109 offenen Pflichtbelege und die zurückgestellten T19/T46/T47 bleiben bestehen; es gibt keine Freigabe.
- Die bisherigen Belege unter den Suffixen `35`, `2a4cdb5`, `98d0766`, `6ebde74`, `7199e5d`, `40b60ed`, `0e718cc`, `48a017c`, `ae1a7ec` und `eee8df7` bleiben unverändert; neue Belege tragen Suffix `8470cf9` und den Laufzeit-Commit `8470cf9…`.
- Weitere UI-Pfade wurden auf vorangehenden Laufzeitständen ohne Befund geprüft: ZIP-/verwalteter Export und Loop-Vorschlag ([Exportlog](evidence/ui-export-formats-40b60ed.txt), [Looplog](evidence/ui-loop-propose-40b60ed.txt)), Pfeiltasten-/Modal-/Vorschlags-/Wiedergabestopp-/Sequenzproben ([Pfeilprobe](evidence/ui-arrow-source-0e718cc.txt), [Modalprobe](evidence/ui-modal-shortcut-48a017c.txt), [Vorschlagsprobe](evidence/ui-revision-probe-0e718cc.txt), [Ablehnungsprobe](evidence/ui-playback-reject-ae1a7ec.txt), [Revisionsprobe](evidence/ui-playback-revision-ae1a7ec.txt), [Sequenzprobe](evidence/ui-sequence-start-eee8df7.txt)). Der aktuelle 22-Schritt-E2E enthält deren Regressionen.
- P0a bleibt offen: Lizenzinventar und Paketentscheidung sind nicht freigegeben. G0 bleibt ohne Hörtest, G1 ohne vollständige Crash-Matrix, G3/G2/G4 bleiben zurückgestellt.
- Der 201er-Export, die UI-Zusatzproben und die 22-Schritt-E2E-Abdeckung ersetzen keine vollständigen Abnahmetests der jeweiligen T-IDs.
- Das Paket wurde vor dieser Dokumentationsänderung aus Laufzeit-Commit `8470cf9…` gebaut; spätere reine Dokumentations- und Evidenzänderungen sind nicht rückwirkend im Paket.
