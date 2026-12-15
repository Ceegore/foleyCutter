# Foley Sound Studio – QA-Bericht (Stand 2026-12-15)

**Umgebung:** Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM. Kein Release, kein Gate bestanden, keine Abnahme.
**Laufzeit-Commit:** `98d0766781462db0f5f3dd2f13eca5ce2a27caa5`
**Paket:** `out/Studio-Windows-x64-20261215-234820/manifest.json`, SHA256 `2204c9f00e0ab72128eb7d8b92f6d425804f91b35f67f4af6035743297462e81`; 5480 Dateien inkl. Manifest und Installer, 1169121824 Bytes ([package-98d0766.txt](evidence/package-98d0766.txt), [Paketinfo](evidence/package-98d0766-info.json)).
**Privates Testziel:** `../Studio-Test-20261215-234820` ([install-98d0766.txt](evidence/install-98d0766.txt)). Die bestehende Installation `../Foley Sound Studio` (Build r2) und der frühere Entwicklungsbuild `../Studio-Test-20261215-221717` bleiben unverändert.

## Ergebnisübersicht
- **4 bestandene Kriterien:** T01 (101 identische Kopien in verschachteltem Ordner, Reimport dedupliziert), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-98d0766.txt](evidence/target-98d0766.txt), [studio-98d0766-verify.json](evidence/studio-98d0766-verify.json), [wal-98d0766.txt](evidence/wal-98d0766.txt)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- **P0a:** `in_progress`; Inventory erneuert, Lizenz-/Paketprüfung aber weiter `approved false` ([inventory-98d0766.txt](evidence/inventory-98d0766.txt)); übrige Karten blocked durch das P0a-Gate. Kein Gate-Approval.
- **Release-Check (Kit):** Exit 2 erwartet; 109 offene Nachweise (99 Tests + 10 Zusatzprüfungen), zurückgestellt T19, T46, T47 ([release-check-98d0766.json](evidence/release-check-98d0766.json)).
- **Zurückgestellt vom Nutzer:** Hörtest, G2, nicht geprüftes ML-Modell.
- **Performance 100/500 Videos:** keine vollständige Gesamtmessung; der 500er-UI-Lauf misst Bedienung und Seitenwechsel, nicht Import/Stapel/Gesamtsystem ([scale500-98d0766.txt](evidence/scale500-98d0766.txt)).

## Behebung der Prüfbefunde
Die Prüfbefunde B01–B24 aus dem vorangehenden Audit wurden am Quellstand bestätigt und behoben. In dieser Runde kamen B25–B33 hinzu: manuelle Request-Zuordnung, Stapelverlauf-Pagination, Editor-Tastatur und Review-Aktualisierung, verlängerte Zeitfenster für lange Import-/Exportbefehle, Undo-Vertragswerte, Proposal-Übernahme mit Entscheidung, Wellenform nach Teilrender, Loop-Erfolgsanzeige und serverseitiger „Alle gefilterten“-Scope. Einzelheiten und Testprotokolle stehen im [Projektstand](../../PROJEKTSTAND.md).

## Test- und Laufzeitprotokolle
- **Python gesamt:** 242 gesammelt, 238 bestanden, 4 übersprungen, Exit 0, 266,63 s ([full-98d0766.txt](evidence/full-98d0766.txt)); die 4 Skips sind POSIX-/Symlink-Portabilitätsfälle in `scripts/test_toolchain.py`.
- **Ziel-Suite:** 28 passed, Exit 0, 20,88 s ([target-98d0766.txt](evidence/target-98d0766.txt)).
- **SQLite-/WAL-Gate:** 19 passed, 50 deselected, Exit 0 ([wal-98d0766.txt](evidence/wal-98d0766.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests, Exit 0 ([desktop-98d0766.txt](evidence/desktop-98d0766.txt)).
- **Quell-E2E:** Exit 0; 11 Schritte, echte Wiedergabe, WAV-Export, 0 Renderer-Fehler; Wiedergabefortschritt 0 → 0,081456 s ([e2e-source-98d0766.txt](evidence/e2e-source-98d0766.txt)).
- **Skalen-E2E:** Exit 0; 500 Quellen, 20 Seitenwechsel, p50 85 ms/p95 125 ms ([scale500-98d0766.txt](evidence/scale500-98d0766.txt)). Die Werte sind lokale Stichproben, kein 16-GB-Garantiewert.
- **Installierter E2E:** Exit 0; 11 Schritte, Wiedergabe 0 → 0,116897 s, 1 Export, 0 Page-Errors ([installed-98d0766.txt](evidence/installed-98d0766.txt)).
- **Installierter Export:** `foley_engine verify --export` Exit 0, `status ok`, 1 Eintrag, keine Issues ([verify-98d0766.txt](evidence/verify-98d0766.txt)).
- **Doctor:** positive Installation Exit 0, `verified true`, `approved false`; Negativfall mit älterem Python Exit 2, `SQLITE_WAL_FIX_NOT_EVIDENCED (version=3.49.1)` ([studio-98d0766-verify.json](evidence/studio-98d0766-verify.json), [studio-98d0766.txt](evidence/studio-98d0766.txt), [reject-98d0766-verify.json](evidence/reject-98d0766-verify.json), [reject-98d0766.txt](evidence/reject-98d0766.txt)).
- **UI-Zusatzproben (Quell-App, 201 echte Kandidaten):** Deferred-Filter, Tastatur A/D/S mit Warnbestätigung, 201er-Bulk und Undo (201/201), Auftragstabelle über 202 Einträge, Markdown-Übernahme, manuelle Zuordnung, Namensvorschau über 201 Einträge mit Sperrstatus ([ui-review-requests-98d0766.json](evidence/ui-review-requests-98d0766.json), [Log](evidence/ui-review-requests-98d0766.txt)).
- **Stapelverlauf:** 61 Stapelzeilen, Seite 1/2 mit 50 Zeilen, Seite 2/2 mit 11 Zeilen nach echtem Seitenwechsel ([ui-batch-history-98d0766.json](evidence/ui-batch-history-98d0766.json)).
- **Teilrender:** Quellspur 48.000 Frames, Ausschnitt 0–24.000 Frames, neue Variante 202, keine Wellenformfehler, Auswahl bleibt 24.000 ([ui-render-probe-98d0766.json](evidence/ui-render-probe-98d0766.json)).
- **Timeout-Probe:** `RpcClient` akzeptiert 900.000 ms und weist 900.001 ms mit `BAD_REQUEST` zurück ([rpc-timeout-98d0766.txt](evidence/rpc-timeout-98d0766.txt)).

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
$tag = '20261215-234820'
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
Push-Location 'D:\Projects\FoleyCutter\Studio-Test-20261215-234820\engine'
..\python.exe -B -m foley_engine verify --export 'D:\Projects\FoleyCutter\foley-sound-studio\.local\e2e-2026-12-15T22-49-36-654Z-5ba12611\export\foley-export-20261215T224957Z-4cfc10b3'
Pop-Location

# Doctor positive Installation (Exit 0, approved false)
pwsh -NoProfile -File scripts/doctor.ps1 -Config (Resolve-Path '../Studio-Test-20261215-234820/.local/tools.json').Path -Label studio-98d0766 -NpmLock (Resolve-Path '../Studio-Test-20261215-234820/package-lock.json').Path

# Doctor Negativfall (Exit 2 erwartet)
pwsh -NoProfile -File scripts/doctor.ps1 -Config "$pwd/.local/negative35.json" -Label reject-98d0766

# Release-/Evidenzprüfung im Kit (Exit 2 erwartet, 109 offene Nachweise)
cd 'D:\Projects\FoleyCutter\Foley_Sound_Studio_Starter_Kit_V3_2'
python3.12 -B agent/release_evidence.py --root ../foley-sound-studio --record ../foley-sound-studio/docs/release_evidence.json
```

## Hinweise und nächste Schritte
- Der `ELECTRON_RUN_AS_NODE=1`-Wert des Harness-Prozesses ist kein Produktfehler; ohne Rücknahme startet Electron als Node. Die gepinnte Node-Version 22.23.4 und die lokale `.venv` sind zu verwenden.
- 4 Kriterien bestanden, 5 blocked, 97 not_run. Die 109 offenen Pflichtbelege und die zurückgestellten T19/T46/T47 bleiben bestehen; es gibt keine Freigabe.
- Die bisherigen r2-Belege unter Suffix `35` und die früheren Belege unter `2a4cdb5` bleiben unverändert; neue Belege tragen Suffix `98d0766` und den Laufzeit-Commit `98d0766…`.
- P0a bleibt offen: Lizenzinventar und Paketentscheidung sind nicht freigegeben. G0 bleibt ohne Hörtest, G1 ohne vollständige Crash-Matrix, G3/G2/G4 bleiben zurückgestellt.
- Die UI-Zusatzproben sind lokale Quell-App-Proben und ersetzen keine vollständigen Abnahmetests der jeweiligen T-IDs.
- Das Paket wurde vor dieser Dokumentationsänderung aus Laufzeit-Commit `98d0766…` gebaut; spätere reine Dokumentations- und Evidenzänderungen sind nicht rückwirkend im Paket.
