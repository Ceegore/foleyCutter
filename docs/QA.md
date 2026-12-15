# Foley Sound Studio – QA-Bericht (Stand 2026-12-15)

**Umgebung:** Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM. Kein Release, kein Gate bestanden, keine Abnahme.
**Laufzeit-Commit:** `2a4cdb5b3e27a4152d76226e4286c66729ea240c`
**Paket:** `out/Studio-Windows-x64-20261215-221717/manifest.json`, SHA256 `2c270b295810d8e55231083d748aaa18519dabfab0c657347c4ced3491539afc`; 5480 Dateien inkl. Manifest und Installer, 1169119134 Bytes ([package-2a4cdb5.txt](evidence/package-2a4cdb5.txt)).
**Privates Testziel:** `../Studio-Test-20261215-221717` ([install-2a4cdb5.txt](evidence/install-2a4cdb5.txt)). Die bestehende Installation `../Foley Sound Studio` (Build r2) bleibt unverändert.

## Ergebnisübersicht
- **4 bestandene Kriterien:** T01 (101 identische Kopien in verschachteltem Ordner, Reimport dedupliziert), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-2a4cdb5.txt](evidence/target-2a4cdb5.txt), [studio-2a4cdb5-verify.json](evidence/studio-2a4cdb5-verify.json), [wal-2a4cdb5.txt](evidence/wal-2a4cdb5.txt)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- **P0a:** `in_progress`; Inventory erneuert, Lizenz-/Paketprüfung aber weiter `approved false` ([inventory-2a4cdb5.txt](evidence/inventory-2a4cdb5.txt)); übrige Karten blocked durch das P0a-Gate. Kein Gate-Approval.
- **Release-Check (Kit):** Exit 2 erwartet; 109 offene Nachweise (99 Tests + 10 Zusatzprüfungen), zurückgestellt T19, T46, T47 ([release-check-2a4cdb5.json](evidence/release-check-2a4cdb5.json)).
- **Zurückgestellt vom Nutzer:** Hörtest, G2, nicht geprüftes ML-Modell.
- **Performance 100/500 Videos:** keine vollständige Gesamtmessung; der 500er-UI-Lauf misst Bedienung und Seitenwechsel, nicht Import/Stapel/Gesamtsystem ([scale500-2a4cdb5.txt](evidence/scale500-2a4cdb5.txt)).

## Behebung der Prüfbefunde
Die Prüfbefunde B01–B23 aus dem vorangehenden Audit wurden am Quellstand bestätigt und behoben; dabei wurde B24 (Namensvorschau über 200 Varianten) zusätzlich gefunden und mit Pagination behoben. Enthalten sind unter anderem der fehlende Zeitgeber-Import im Worker, Stapelstatus mit exakter Kandidatenzahl, seitenweise Stapelhistorie, Ressourcen-Admission für Analyse und Render, kanalrichtige Render-Schätzung, ZIP-Namensübergabe, vertragsgemäße Export-/Recovery-Ergebnisse, Request-Preview-Hash, Loop-DTO, Crossfade-Grenze, Markdown-Übernahme, Auftrags-/Namenspagination, Sammelbewertung oberhalb von 200 und gesperrte Umbenennungen. Einzelheiten und Testprotokolle stehen im [Projektstand](../../PROJEKTSTAND.md).

## Test- und Laufzeitprotokolle
- **Python gesamt:** 241 gesammelt, 237 bestanden, 4 übersprungen, Exit 0, 484,98 s ([full-2a4cdb5.txt](evidence/full-2a4cdb5.txt)); die 4 Skips sind POSIX-/Symlink-Portabilitätsfälle in `scripts/test_toolchain.py`.
- **Ziel-Suite:** 28 passed, Exit 0, 48,51 s ([target-2a4cdb5.txt](evidence/target-2a4cdb5.txt)).
- **SQLite-/WAL-Gate:** 19 passed, 50 deselected, Exit 0 ([wal-2a4cdb5.txt](evidence/wal-2a4cdb5.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 31/31 Node-Tests, Exit 0 ([desktop-2a4cdb5.txt](evidence/desktop-2a4cdb5.txt)).
- **Quell-E2E:** Exit 0; 11 Schritte, echte Wiedergabe, WAV-Export, 0 Renderer-Fehler ([e2e-source-2a4cdb5.txt](evidence/e2e-source-2a4cdb5.txt)).
- **Skalen-E2E:** Exit 0; 500 Quellen, 20 Seitenwechsel, p50 112 ms/p95 203 ms ([scale500-2a4cdb5.txt](evidence/scale500-2a4cdb5.txt)). Die Werte sind lokale Stichproben, kein 16-GB-Garantiewert.
- **Installierter E2E:** Exit 0; 11 Schritte, Wiedergabe 0 → 0,074411 s, 1 Export, 0 Page-Errors ([installed-2a4cdb5.txt](evidence/installed-2a4cdb5.txt)).
- **Installierter Export:** `foley_engine verify --export` Exit 0, `status ok`, 1 Eintrag, keine Issues ([verify-2a4cdb5.txt](evidence/verify-2a4cdb5.txt)).
- **Doctor:** positive Installation Exit 0, `verified true`, `approved false`; Negativfall mit älterem Python Exit 2, `SQLITE_WAL_FIX_NOT_EVIDENCED (version=3.49.1)` ([studio-2a4cdb5-verify.json](evidence/studio-2a4cdb5-verify.json), [reject-2a4cdb5-verify.json](evidence/reject-2a4cdb5-verify.json)).

## Reproduktion

```powershell
# Im Produkt-Repo D:\Projects\FoleyCutter\foley-sound-studio
# Wichtig: Der Harness-Prozess darf ELECTRON_RUN_AS_NODE nicht gesetzt lassen.
Remove-Item Env:ELECTRON_RUN_AS_NODE -ErrorAction Ignore
$node = 'C:\Users\user\AppData\Roaming\fnm\node-versions\v22.23.4\installation\node.exe'

# Python gesamt (Exit 0)
$env:PYTHONPATH="$pwd/engine"; $env:PYTHONUTF8='1'
.venv/Scripts/python -B -m pytest -p no:cacheprovider -o addopts="" -vv --tb=short engine/tests scripts/test_toolchain.py scripts/test_win_metrics.py

# Ziel-Suite (Exit 0, 28 passed)
.venv/Scripts/python -B -m pytest -p no:cacheprovider -o addopts="" -vv --tb=short engine/tests/test_scale.py engine/tests/test_pcm.py engine/tests/test_formats.py

# SQLite-/WAL-Gate (Exit 0, 19 passed, 50 deselected)
.venv/Scripts/python -B -m pytest -p no:cacheprovider -o addopts="" -vv --tb=short engine/tests/test_store.py scripts/test_toolchain.py -k 'sqlite or wal'

# Desktop (Typprüfung, Renderer-Build, 31 Node-Tests, Exit 0)
$env:Path = "$(Split-Path $node);$env:Path"
pwsh -NoProfile -File scripts/test.ps1 -Suite desktop

# Quell-E2E (Exit 0)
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
$tag = '20261215-221717'
$paket = "out/Studio-Windows-x64-$tag"
$ziel = "D:\Projects\FoleyCutter\Studio-Test-$tag"
npm run renderer:build
.venv/Scripts/python -B scripts/inventory.py
.venv/Scripts/python -B scripts/package.py build --output $paket
$hash = (Get-FileHash "$paket/manifest.json" -Algorithm SHA256).Hash.ToLower()
pwsh -NoProfile -File "$paket/Install.ps1" -ManifestSha256 $hash -Destination $ziel

# Installierter E2E (Exit 0)
$env:FOLEY_E2E_INSTALLED = $ziel
$env:FOLEY_E2E_MULTI = '1'
& $node apps/desktop/tests/product.e2e.mjs
Remove-Item Env:FOLEY_E2E_INSTALLED,Env:FOLEY_E2E_MULTI -ErrorAction Ignore
```

```powershell
# Export-Verifikation mit der installierten Engine (Exit 0)
Push-Location 'D:\Projects\FoleyCutter\Studio-Test-20261215-221717\engine'
..\python.exe -B -m foley_engine verify --export 'D:\Projects\FoleyCutter\foley-sound-studio\.local\e2e-2026-12-15T21-19-31-246Z-8ec90e33\export\foley-export-20261215T212004Z-68c3e961'
Pop-Location

# Doctor positive Installation (Exit 0, approved false)
pwsh -NoProfile -File scripts/doctor.ps1 -Config (Resolve-Path '../Studio-Test-20261215-221717/.local/tools.json').Path -Label resume-r3 -NpmLock (Resolve-Path '../Studio-Test-20261215-221717/package-lock.json').Path

# Doctor Negativfall (Exit 2 erwartet)
pwsh -NoProfile -File scripts/doctor.ps1 -Config "$pwd/.local/negative35.json" -Label reject-r3

# Release-/Evidenzprüfung im Kit (Exit 2 erwartet, 109 offene Nachweise)
cd 'D:\Projects\FoleyCutter\Foley_Sound_Studio_Starter_Kit_V3_2'
python3.12 -B agent/release_evidence.py --root ../foley-sound-studio --record ../foley-sound-studio/docs/release_evidence.json
```

## Hinweise und nächste Schritte
- Der `ELECTRON_RUN_AS_NODE=1`-Wert des Harness-Prozesses ist kein Produktfehler; ohne Rücknahme startet Electron als Node. Die gepinnte Node-Version 22.23.4 und die lokale `.venv` sind zu verwenden.
- 4 Kriterien bestanden, 5 blocked, 97 not_run. Die 109 offenen Pflichtbelege und die zurückgestellten T19/T46/T47 bleiben bestehen; es gibt keine Freigabe.
- Die bisherigen r2-Belege unter Suffix `35` bleiben unverändert; neue Belege tragen Suffix `2a4cdb5` und den Laufzeit-Commit `2a4cdb5…`.
- P0a bleibt offen: Lizenzinventar und Paketentscheidung sind nicht freigegeben. G0 bleibt ohne Hörtest, G1 ohne vollständige Crash-Matrix, G3/G2/G4 bleiben zurückgestellt.
