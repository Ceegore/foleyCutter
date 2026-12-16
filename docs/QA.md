# Foley Sound Studio – QA-Bericht (Stand 2026-12-16)

**Umgebung:** Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM. Kein Release, kein Gate bestanden, keine Abnahme.
**Laufzeit-Commit:** `7199e5d003d26fe1675769e7880bdba374023581`
**Paket:** `out/Studio-Windows-x64-20261216-010346/manifest.json`, SHA256 `7076e1a526a23b3948f069249757c9eeaf1676a7bbbbb5dc595ad66f03b5fa44`; 5480 Dateien inkl. Manifest und Installer, 1169122456 Bytes ([package-7199e5d.txt](evidence/package-7199e5d.txt), [Paketinfo](evidence/package-7199e5d-info.json)).
**Privates Testziel:** `../Studio-Test-20261216-010346` ([install-7199e5d.txt](evidence/install-7199e5d.txt)). Die bestehenden Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.

## Ergebnisübersicht
- **4 bestandene Kriterien:** T01 (101 identische Kopien in verschachteltem Ordner, Reimport dedupliziert), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-7199e5d.txt](evidence/target-7199e5d.txt), [studio-7199e5d-verify.json](evidence/studio-7199e5d-verify.json), [wal-7199e5d.txt](evidence/wal-7199e5d.txt)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- **P0a:** `in_progress`; Inventory erneuert, Lizenz-/Paketprüfung aber weiter `approved false` ([inventory-7199e5d.txt](evidence/inventory-7199e5d.txt)); übrige Karten blocked durch das P0a-Gate. Kein Gate-Approval.
- **Release-Check (Kit):** Exit 2 erwartet; 109 offene Nachweise (99 Tests + 10 Zusatzprüfungen), zurückgestellt T19, T46, T47 ([release-check-7199e5d.json](evidence/release-check-7199e5d.json)).
- **Zurückgestellt vom Nutzer:** Hörtest, G2, nicht geprüftes ML-Modell.
- **Performance 100/500 Videos:** keine vollständige Gesamtmessung; der 500er-UI-Lauf misst Bedienung und Seitenwechsel, nicht Import/Stapel/Gesamtsystem ([scale500-7199e5d.txt](evidence/scale500-7199e5d.txt)).

## Behebung der Prüfbefunde
Die Prüfbefunde B01–B39 aus den vorangehenden Runden wurden bestätigt und behoben. In dieser Runde kamen B40 und B41 hinzu: Loop-Render setzte den Editorbereich auf die volle Quelle zurück; Batch-Start/-Ende setzte die aktive Quelle zurück. Der Produkt-E2E prüft beide Abläufe jetzt zusätzlich. Einzelheiten und Testprotokolle stehen im [Projektstand](../../PROJEKTSTAND.md).

## Test- und Laufzeitprotokolle
- **Python gesamt:** 242 gesammelt, 238 bestanden, 4 übersprungen, Exit 0, 265,74 s ([full-7199e5d.txt](evidence/full-7199e5d.txt)); die 4 Skips sind POSIX-/Symlink-Portabilitätsfälle in `scripts/test_toolchain.py`.
- **Ziel-Suite:** 28 passed, Exit 0, 19,26 s ([target-7199e5d.txt](evidence/target-7199e5d.txt)).
- **SQLite-/WAL-Gate:** 19 passed, 50 deselected, Exit 0 ([wal-7199e5d.txt](evidence/wal-7199e5d.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests, Exit 0 ([desktop-7199e5d.txt](evidence/desktop-7199e5d.txt)).
- **Quell-E2E:** Exit 0; 16 Schritte, echte Wiedergabe, WAV-Export, 0 Renderer-Fehler; Wiedergabefortschritt 0 → 0,110496 s; Dauer 86,49 s ([e2e-source-7199e5d.txt](evidence/e2e-source-7199e5d.txt)).
- **Skalen-E2E:** Exit 0; 500 Quellen, 20 Seitenwechsel, p50 75 ms/p95 119 ms ([scale500-7199e5d.txt](evidence/scale500-7199e5d.txt)). Die Werte sind lokale Stichproben, kein 16-GB-Garantiewert.
- **Installierter E2E:** Exit 0; 16 Schritte, Wiedergabe 0 → 0,128227 s, 1 Export, 0 Page-Errors; Dauer 95,37 s ([installed-7199e5d.txt](evidence/installed-7199e5d.txt)).
- **Installierter Export:** `foley_engine verify --export` Exit 0, `status ok`, 1 Eintrag, keine Issues ([verify-7199e5d.txt](evidence/verify-7199e5d.txt)).
- **Doctor:** positive Installation Exit 0, `verified true`, `approved false`; Negativfall mit älterem Python Exit 2, `SQLITE_WAL_FIX_NOT_EVIDENCED (version=3.49.1)` ([studio-7199e5d-verify.json](evidence/studio-7199e5d-verify.json), [studio-7199e5d.txt](evidence/studio-7199e5d.txt), [reject-7199e5d-verify.json](evidence/reject-7199e5d-verify.json), [reject-7199e5d.txt](evidence/reject-7199e5d.txt)).
- **UI-Zusatzproben (Quell-App, 201 echte Kandidaten):** Deferred-Filter, Tastatur A/D/S mit Warnbestätigung, 201er-Bulk und Undo (201/201), Auftragstabelle über 202 Einträge, Markdown-Übernahme, manuelle Zuordnung, Namensvorschau über 201 Einträge mit Sperrstatus ([ui-review-requests-7199e5d.json](evidence/ui-review-requests-7199e5d.json), [Log](evidence/ui-review-requests-7199e5d.txt)).
- **Loop-Render (Quell-App):** Variante über 9.120–14.944 Frames erstellt; aktive Quelle und Editorbereich bleiben 9.120–14.944 ([Log](evidence/ui-loop-7199e5d.txt)).
- **Batch-Start (Quell-App):** Quelle `010.mkv` bleibt vor Start, direkt nach Start und nach Abschluss eines 2/2-Stapels aktiv ([Log](evidence/ui-batch-start-7199e5d.txt)).
- **Installierter 201-Varianten-Export:** Exit 0; Vorschau 92,45 s, Export 182,66 s (deutlich über der alten 120-s-Grenze), 201 WAVs rekursiv, 403 Dateien; auf Paket `20261216-010346` ([Bericht](evidence/ui-export201-installed-7199e5d.json)).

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

# Quell-E2E (Exit 0, Mehrquellen-Modus mit 16 Schritten)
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
$tag = '20261216-010346'
$paket = "out/Studio-Windows-x64-$tag"
$ziel = "D:\Projects\FoleyCutter\Studio-Test-$tag"
npm run renderer:build
.venv/Scripts/python -B scripts/inventory.py
.venv/Scripts/python -B scripts/package.py build --output $paket
$hash = (Get-FileHash "$paket/manifest.json" -Algorithm SHA256).Hash.ToLower()
pwsh -NoProfile -File "$paket/Install.ps1" -ManifestSha256 $hash -Destination $ziel

# Installierter E2E (Exit 0, 16 Schritte)
$env:FOLEY_E2E_INSTALLED = $ziel
$env:FOLEY_E2E_MULTI = '1'
& $node apps/desktop/tests/product.e2e.mjs
Remove-Item Env:FOLEY_E2E_INSTALLED,Env:FOLEY_E2E_MULTI -ErrorAction Ignore
```

```powershell
# Export-Verifikation mit der installierten Engine (Exit 0)
Push-Location 'D:\Projects\FoleyCutter\Studio-Test-20261216-010346\engine'
..\python.exe -B -m foley_engine verify --export 'D:\Projects\FoleyCutter\foley-sound-studio\.local\e2e-2026-12-16T00-05-05-586Z-b6fc22cf\export\foley-export-20261216T000525Z-1bd3b68f'
Pop-Location

# Doctor positive Installation (Exit 0, approved false)
pwsh -NoProfile -File scripts/doctor.ps1 -Config (Resolve-Path '../Studio-Test-20261216-010346/.local/tools.json').Path -Label studio-7199e5d -NpmLock (Resolve-Path '../Studio-Test-20261216-010346/package-lock.json').Path

# Doctor Negativfall (Exit 2 erwartet)
pwsh -NoProfile -File scripts/doctor.ps1 -Config "$pwd/.local/negative35.json" -Label reject-7199e5d

# Release-/Evidenzprüfung im Kit (Exit 2 erwartet, 109 offene Nachweise)
cd 'D:\Projects\FoleyCutter\Foley_Sound_Studio_Starter_Kit_V3_2'
python3.12 -B agent/release_evidence.py --root ../foley-sound-studio --record ../foley-sound-studio/docs/release_evidence.json
```

## Hinweise und nächste Schritte
- Der `ELECTRON_RUN_AS_NODE=1`-Wert des Harness-Prozesses ist kein Produktfehler; ohne Rücknahme startet Electron als Node. Die gepinnte Node-Version 22.23.4 und die lokale `.venv` sind zu verwenden.
- 4 Kriterien bestanden, 5 blocked, 97 not_run. Die 109 offenen Pflichtbelege und die zurückgestellten T19/T46/T47 bleiben bestehen; es gibt keine Freigabe.
- Die bisherigen Belege unter den Suffixen `35`, `2a4cdb5`, `98d0766` und `6ebde74` bleiben unverändert; neue Belege tragen Suffix `7199e5d` und den Laufzeit-Commit `7199e5d…`.
- P0a bleibt offen: Lizenzinventar und Paketentscheidung sind nicht freigegeben. G0 bleibt ohne Hörtest, G1 ohne vollständige Crash-Matrix, G3/G2/G4 bleiben zurückgestellt.
- Die UI-Zusatzproben und die neuen Produkt-E2E-Schritte ersetzen keine vollständigen Abnahmetests der jeweiligen T-IDs.
- Das Paket wurde vor dieser Dokumentationsänderung aus Laufzeit-Commit `7199e5d…` gebaut; spätere reine Dokumentations- und Evidenzänderungen sind nicht rückwirkend im Paket.
