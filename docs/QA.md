# Foley Sound Studio – QA-Bericht (Stand 2026-12-16)

**Umgebung:** Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM. Kein Release, kein Gate bestanden, keine Abnahme.
**Laufzeit-Commit:** `0e718cc9d7b84effaab626f25eea5941e9fc39a4`
**Paket:** `out/Studio-Windows-x64-20261216-015802/manifest.json`, SHA256 `87cdb290f65f9356fcb222996e74a37de0ebf1e05a952c9114f0f7529751209a`; 5480 Dateien inkl. Manifest und Installer, 1169122705 Bytes ([package-0e718cc.txt](evidence/package-0e718cc.txt), [Paketinfo](evidence/package-0e718cc-info.json)).
**Privates Testziel:** `../Studio-Test-20261216-015802` ([install-0e718cc.txt](evidence/install-0e718cc.txt)). Die bestehenden Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.

## Ergebnisübersicht
- **4 bestandene Kriterien:** T01 (101 identische Kopien in verschachteltem Ordner, Reimport dedupliziert), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-0e718cc.txt](evidence/target-0e718cc.txt), [studio-0e718cc-verify.json](evidence/studio-0e718cc-verify.json), [wal-0e718cc.txt](evidence/wal-0e718cc.txt)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- **P0a:** `in_progress`; Inventory erneuert, Lizenz-/Paketprüfung aber weiter `approved false` ([inventory-0e718cc.txt](evidence/inventory-0e718cc.txt)); übrige Karten blocked durch das P0a-Gate. Kein Gate-Approval.
- **Release-Check (Kit):** Exit 2 erwartet; 109 offene Nachweise (99 Tests + 10 Zusatzprüfungen), zurückgestellt T19, T46, T47 ([release-check-0e718cc.json](evidence/release-check-0e718cc.json)).
- **Zurückgestellt vom Nutzer:** Hörtest, G2, nicht geprüftes ML-Modell.
- **Performance 100/500 Videos:** keine vollständige Gesamtmessung; der 500er-UI-Lauf misst Bedienung und Seitenwechsel, nicht Import/Stapel/Gesamtsystem ([scale500-0e718cc.txt](evidence/scale500-0e718cc.txt)).

## Behebung der Prüfbefunde
Die Befunde B01–B42 aus den vorangehenden Runden wurden bestätigt und behoben. In dieser Runde kam B43 hinzu: Die Pfeiltasten im CenterView aktivierten die nächste/vorherige Variante aus dem projektweiten Bestand, ohne bei fremder Zuordnung die Quelle zu wechseln. Die UI arbeitete danach mit falscher Quelle, Zuordnung und falschem Track. Behoben durch Quellenwechsel vor der Kandidatenauswahl in beiden Pfeilrichtungen. Der Produkt-E2E prüft den Wechsel jetzt als eigenen Schritt `arrow-cross-source` ([E2E-Log](evidence/e2e-source-0e718cc.txt), [UI-Probe](evidence/ui-arrow-source-0e718cc.txt)). Einzelheiten und Verlauf stehen im [Projektstand](../../PROJEKTSTAND.md).

## Test- und Laufzeitprotokolle
- **Python gesamt:** 242 gesammelt, 238 bestanden, 4 übersprungen, Exit 0, 265,91 s ([full-0e718cc.txt](evidence/full-0e718cc.txt)); die 4 Skips sind POSIX-/Symlink-Portabilitätsfälle in `scripts/test_toolchain.py`.
- **Ziel-Suite:** 28 passed, Exit 0, 19,96 s ([target-0e718cc.txt](evidence/target-0e718cc.txt)).
- **SQLite-/WAL-Gate:** 19 passed, 50 deselected, Exit 0 ([wal-0e718cc.txt](evidence/wal-0e718cc.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests, Exit 0 ([desktop-0e718cc.txt](evidence/desktop-0e718cc.txt)).
- **Quell-E2E:** Exit 0; 17 Schritte, echte Wiedergabe, WAV-Export, 0 Renderer-Fehler; Wiedergabefortschritt 0 → 0,130112 s; Dauer 83,76 s ([e2e-source-0e718cc.txt](evidence/e2e-source-0e718cc.txt)).
- **Skalen-E2E:** Exit 0; 500 Quellen, 20 Seitenwechsel, p50 76 ms/p95 104 ms ([scale500-0e718cc.txt](evidence/scale500-0e718cc.txt)). Die Werte sind lokale Stichproben, kein 16-GB-Garantiewert.
- **Installierter E2E:** Exit 0; 17 Schritte, Wiedergabe 0 → 0,122016 s, 1 Export, 0 Page-Errors; Dauer 96,11 s ([installed-0e718cc.txt](evidence/installed-0e718cc.txt)).
- **Installierter Export:** `foley_engine verify --export` Exit 0, `status ok`, 1 Eintrag, keine Issues ([verify-0e718cc.txt](evidence/verify-0e718cc.txt)).
- **Doctor:** positive Installation Exit 0, `verified true`, `approved false`; Negativfall mit älterem Python Exit 2, `SQLITE_WAL_FIX_NOT_EVIDENCED (version=3.49.1)` ([studio-0e718cc-verify.json](evidence/studio-0e718cc-verify.json), [studio-0e718cc.txt](evidence/studio-0e718cc.txt), [reject-0e718cc-verify.json](evidence/reject-0e718cc-verify.json), [reject-0e718cc.txt](evidence/reject-0e718cc.txt)).
- **UI-Zusatzprobe 201 Kandidaten (Quell-App):** Deferred-Filter, Tastatur A/D/S mit Warnbestätigung, 201er-Bulk und Undo (201/201), Auftragstabelle über 202 Einträge, Markdown-Übernahme, manuelle Zuordnung, Namensvorschau über 201 Einträge mit Sperrstatus ([ui-review-requests-0e718cc.json](evidence/ui-review-requests-0e718cc.json), [Log](evidence/ui-review-requests-0e718cc.txt)).
- **Pfeiltasten-Quellenwechsel (Quell-App):** Start bei `094.mkv` / `event_batch_aba303a4_v095.wav`; `ArrowDown` aktiviert `event_batch_aba303a4_v073.wav` und wechselt die Quelle auf `072.mkv`; Editorüberschrift zeigt `072.MKV` ([Log](evidence/ui-arrow-source-0e718cc.txt)).
- **Vorschläge (Quell-App):** Ein neuer Vorschlag (Rev. 2) wird über „Nur übernehmen“ als `adopted` und „aktiv/unreviewed“ gelistet. „Neue Variante“ legt `mode_new_probe_v001.wav` mit eigenem `pending`-Vorschlag an; die Liste passt zum neuen Kandidaten ([Log](evidence/ui-revision-probe-0e718cc.txt)).
- **Installierter 201-Varianten-Export:** Exit 0; Vorschau 85,70 s, Export 160,53 s, Erfolg „… 201 Datei(en) · verifiziert“, 201 WAVs rekursiv, 403 Dateien; auf Paket `20261216-015802` ([Bericht](evidence/ui-export201-installed-0e718cc.json)).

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

# Quell-E2E (Exit 0, Mehrquellen-Modus mit 17 Schritten)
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
$tag = '20261216-015802'
$paket = "out/Studio-Windows-x64-$tag"
$ziel = "D:\Projects\FoleyCutter\Studio-Test-$tag"
npm run renderer:build
.venv/Scripts/python -B scripts/inventory.py
.venv/Scripts/python -B scripts/package.py build --output $paket
$hash = (Get-FileHash "$paket/manifest.json" -Algorithm SHA256).Hash.ToLower()
pwsh -NoProfile -File "$paket/Install.ps1" -ManifestSha256 $hash -Destination $ziel

# Installierter E2E (Exit 0, 17 Schritte)
$env:FOLEY_E2E_INSTALLED = $ziel
$env:FOLEY_E2E_MULTI = '1'
& $node apps/desktop/tests/product.e2e.mjs
Remove-Item Env:FOLEY_E2E_INSTALLED,Env:FOLEY_E2E_MULTI -ErrorAction Ignore
```

```powershell
# Export-Verifikation mit der installierten Engine (Exit 0)
Push-Location 'D:\Projects\FoleyCutter\Studio-Test-20261216-015802\engine'
..\python.exe -B -m foley_engine verify --export 'D:\Projects\FoleyCutter\foley-sound-studio\.local\e2e-2026-12-16T00-59-09-684Z-17e06de6\export\foley-export-20261216T005929Z-1c4c8f0f'
Pop-Location

# Doctor positive Installation (Exit 0, approved false)
pwsh -NoProfile -File scripts/doctor.ps1 -Config (Resolve-Path '../Studio-Test-20261216-015802/.local/tools.json').Path -Label studio-0e718cc -NpmLock (Resolve-Path '../Studio-Test-20261216-015802/package-lock.json').Path

# Doctor Negativfall (Exit 2 erwartet)
pwsh -NoProfile -File scripts/doctor.ps1 -Config "$pwd/.local/negative35.json" -Label reject-0e718cc

# Release-/Evidenzprüfung im Kit (Exit 2 erwartet, 109 offene Nachweise)
cd 'D:\Projects\FoleyCutter\Foley_Sound_Studio_Starter_Kit_V3_2'
python3.12 -B agent/release_evidence.py --root ../foley-sound-studio --record ../foley-sound-studio/docs/release_evidence.json
```

## Hinweise und nächste Schritte
- Der `ELECTRON_RUN_AS_NODE=1`-Wert des Harness-Prozesses ist kein Produktfehler; ohne Rücknahme startet Electron als Node. Die gepinnte Node-Version 22.23.4 und die lokale `.venv` sind zu verwenden.
- 4 Kriterien bestanden, 5 blocked, 97 not_run. Die 109 offenen Pflichtbelege und die zurückgestellten T19/T46/T47 bleiben bestehen; es gibt keine Freigabe.
- Die bisherigen Belege unter den Suffixen `35`, `2a4cdb5`, `98d0766`, `6ebde74`, `7199e5d` und `40b60ed` bleiben unverändert; neue Belege tragen Suffix `0e718cc` und den Laufzeit-Commit `0e718cc…`.
- Weitere UI-Pfade wurden auf dem vorangehenden Laufzeitstand `40b60ed` ohne Befund geprüft: ZIP- und verwalteter Export über den echten Dialog sowie Loop-Vorschlag und Render ([Exportlog](evidence/ui-export-formats-40b60ed.txt), [Looplog](evidence/ui-loop-propose-40b60ed.txt)). B43 ändert nur die Pfeiltastennavigation.
- P0a bleibt offen: Lizenzinventar und Paketentscheidung sind nicht freigegeben. G0 bleibt ohne Hörtest, G1 ohne vollständige Crash-Matrix, G3/G2/G4 bleiben zurückgestellt.
- Der 201er-Export, die UI-Zusatzproben und die 17-Schritt-E2E-Abdeckung ersetzen keine vollständigen Abnahmetests der jeweiligen T-IDs.
- Das Paket wurde vor dieser Dokumentationsänderung aus Laufzeit-Commit `0e718cc…` gebaut; spätere reine Dokumentations- und Evidenzänderungen sind nicht rückwirkend im Paket.
