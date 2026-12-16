# Foley Sound Studio – QA-Bericht (Stand 2026-12-16)

**Umgebung:** Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM. Kein Release, kein Gate bestanden, keine Abnahme.
**Laufzeit-Commit:** `40b60ed5b09b04e09c09fe57b1586809a0928edb`
**Paket:** `out/Studio-Windows-x64-20261216-012509/manifest.json`, SHA256 `d2111ed56d91c755b5f99107e4cd0d9706436749bd04d4e6c471f0baa89add6b`; 5480 Dateien inkl. Manifest und Installer, 1169122509 Bytes ([package-40b60ed.txt](evidence/package-40b60ed.txt), [Paketinfo](evidence/package-40b60ed-info.json)).
**Privates Testziel:** `../Studio-Test-20261216-012509` ([install-40b60ed.txt](evidence/install-40b60ed.txt)). Die bestehenden Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.

## Ergebnisübersicht
- **4 bestandene Kriterien:** T01 (101 identische Kopien in verschachteltem Ordner, Reimport dedupliziert), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-40b60ed.txt](evidence/target-40b60ed.txt), [studio-40b60ed-verify.json](evidence/studio-40b60ed-verify.json), [wal-40b60ed.txt](evidence/wal-40b60ed.txt)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- **P0a:** `in_progress`; Inventory erneuert, Lizenz-/Paketprüfung aber weiter `approved false` ([inventory-40b60ed.txt](evidence/inventory-40b60ed.txt)); übrige Karten blocked durch das P0a-Gate. Kein Gate-Approval.
- **Release-Check (Kit):** Exit 2 erwartet; 109 offene Nachweise (99 Tests + 10 Zusatzprüfungen), zurückgestellt T19, T46, T47 ([release-check-40b60ed.json](evidence/release-check-40b60ed.json)).
- **Zurückgestellt vom Nutzer:** Hörtest, G2, nicht geprüftes ML-Modell.
- **Performance 100/500 Videos:** keine vollständige Gesamtmessung; der 500er-UI-Lauf misst Bedienung und Seitenwechsel, nicht Import/Stapel/Gesamtsystem ([scale500-40b60ed.txt](evidence/scale500-40b60ed.txt)).

## Behebung der Prüfbefunde
Die Befunde B01–B41 aus den vorangehenden Runden wurden bestätigt und behoben. In dieser Runde kam B42 hinzu: `candidates.detail` wies gültige Revisionen mit dem Status `deferred` wegen einer Lücke im Ergebnisschema (`revisions[].decision`) zurück. Die UI ruft den Aufruf u. a. vor `review.undo` auf. Der Vertrag erlaubt `deferred` jetzt; der RPC-Test `test_bulk_review_on_two_rendered_candidates_and_undo` prüft Zurückstellen, Antwortsemantik und Detailabruf ([gezieltes Protokoll](evidence/b42-regression-40b60ed.txt)). Einzelheiten und Verlauf stehen im [Projektstand](../../PROJEKTSTAND.md).

## Test- und Laufzeitprotokolle
- **Python gesamt:** 242 gesammelt, 238 bestanden, 4 übersprungen, Exit 0, 270,28 s ([full-40b60ed.txt](evidence/full-40b60ed.txt)); die 4 Skips sind POSIX-/Symlink-Portabilitätsfälle in `scripts/test_toolchain.py`.
- **Ziel-Suite:** 28 passed, Exit 0, 23,46 s ([target-40b60ed.txt](evidence/target-40b60ed.txt)).
- **SQLite-/WAL-Gate:** 19 passed, 50 deselected, Exit 0 ([wal-40b60ed.txt](evidence/wal-40b60ed.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests, Exit 0 ([desktop-40b60ed.txt](evidence/desktop-40b60ed.txt)).
- **Quell-E2E:** Exit 0; 16 Schritte, echte Wiedergabe, WAV-Export, 0 Renderer-Fehler; Wiedergabefortschritt 0 → 0,13073 s; Dauer 81,89 s ([e2e-source-40b60ed.txt](evidence/e2e-source-40b60ed.txt)).
- **Skalen-E2E:** Exit 0; 500 Quellen, 20 Seitenwechsel, p50 70 ms/p95 109 ms ([scale500-40b60ed.txt](evidence/scale500-40b60ed.txt)). Die Werte sind lokale Stichproben, kein 16-GB-Garantiewert.
- **Installierter E2E:** Exit 0; 16 Schritte, Wiedergabe 0 → 0,126059 s, 1 Export, 0 Page-Errors; Dauer 90,58 s ([installed-40b60ed.txt](evidence/installed-40b60ed.txt)).
- **Installierter Export:** `foley_engine verify --export` Exit 0, `status ok`, 1 Eintrag, keine Issues ([verify-40b60ed.txt](evidence/verify-40b60ed.txt)).
- **Doctor:** positive Installation Exit 0, `verified true`, `approved false`; Negativfall mit älterem Python Exit 2, `SQLITE_WAL_FIX_NOT_EVIDENCED (version=3.49.1)` ([studio-40b60ed-verify.json](evidence/studio-40b60ed-verify.json), [studio-40b60ed.txt](evidence/studio-40b60ed.txt), [reject-40b60ed-verify.json](evidence/reject-40b60ed-verify.json), [reject-40b60ed.txt](evidence/reject-40b60ed.txt)).
- **UI-Zusatzprobe 201 Kandidaten (Quell-App):** Deferred-Filter, Tastatur A/D/S mit Warnbestätigung, 201er-Bulk und Undo (201/201), Auftragstabelle über 202 Einträge, Markdown-Übernahme, manuelle Zuordnung, Namensvorschau über 201 Einträge mit Sperrstatus ([ui-review-requests-40b60ed.json](evidence/ui-review-requests-40b60ed.json), [Log](evidence/ui-review-requests-40b60ed.txt)).
- **Loop-Vorschlag und Render (Quell-App):** Vorschlag über 8.704–9.728 Frames, danach Render über 9.120–14.944 Frames; aktive Quelle und Editorbereich bleiben 9.120–14.944 ([Log](evidence/ui-loop-propose-40b60ed.txt)).
- **Export UI (Quell-App):** ZIP erzeugte `formats-probe.zip` mit 1 Datei, „verifiziert“; verwalteter Export erzeugte `event_batch_aba303a4_v095.wav`, Provenance-Sidecar und `manifest.json`, „verifiziert“; jeweils mit genau einer akzeptierten Variante ([Log](evidence/ui-export-formats-40b60ed.txt)).
- **Installierter 201-Varianten-Export:** Exit 0; Vorschau 85,86 s, Export 160,52 s, Erfolg „… 201 Datei(en) · verifiziert“, 201 WAVs rekursiv, 403 Dateien; auf Paket `20261216-012509` ([Bericht](evidence/ui-export201-installed-40b60ed.json)).
- **Batch-Start und Loop-Render:** im 16-Schritt-Produkt-E2E beider Läufe enthalten; Quellen-/Editorzustand bleibt erhalten.

## Reproduktion

```powershell
# Im Produkt-Repo D:\Projects\FoleyCutter\foley-sound-studio
# Wichtig: Der Harness-Prozess darf ELECTRON_RUN_AS_NODE nicht gesetzt lassen.
Remove-Item Env:ELECTRON_RUN_AS_NODE -ErrorAction Ignore
$node = 'C:\Users\user\AppData\Roaming\fnm\node-versions\v22.23.4\installation\node.exe'

# Python gesamt (Exit 0)
$env:PYTHONPATH="$pwd/engine"; $env:PYTHONUTF8='1'
.venv/Scripts/python -B -m pytest -p no:cacheprovider -o addopts="" -q --tb=short engine/tests scripts/test_toolchain.py scripts/test_win_metrics.py

# Gezielte B42-Regression (Exit 0)
.venv/Scripts/python -B -m pytest -p no:cacheprovider -o addopts="" -q --tb=short engine/tests/test_rpc_workflows.py::test_bulk_review_on_two_rendered_candidates_and_undo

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
$tag = '20261216-012509'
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
Push-Location 'D:\Projects\FoleyCutter\Studio-Test-20261216-012509\engine'
..\python.exe -B -m foley_engine verify --export 'D:\Projects\FoleyCutter\foley-sound-studio\.local\e2e-2026-12-16T00-26-20-560Z-000a58dc\export\foley-export-20261216T002641Z-7d085e8b'
Pop-Location

# Doctor positive Installation (Exit 0, approved false)
pwsh -NoProfile -File scripts/doctor.ps1 -Config (Resolve-Path '../Studio-Test-20261216-012509/.local/tools.json').Path -Label studio-40b60ed -NpmLock (Resolve-Path '../Studio-Test-20261216-012509/package-lock.json').Path

# Doctor Negativfall (Exit 2 erwartet)
pwsh -NoProfile -File scripts/doctor.ps1 -Config "$pwd/.local/negative35.json" -Label reject-40b60ed

# Release-/Evidenzprüfung im Kit (Exit 2 erwartet, 109 offene Nachweise)
cd 'D:\Projects\FoleyCutter\Foley_Sound_Studio_Starter_Kit_V3_2'
python3.12 -B agent/release_evidence.py --root ../foley-sound-studio --record ../foley-sound-studio/docs/release_evidence.json
```

## Hinweise und nächste Schritte
- Der `ELECTRON_RUN_AS_NODE=1`-Wert des Harness-Prozesses ist kein Produktfehler; ohne Rücknahme startet Electron als Node. Die gepinnte Node-Version 22.23.4 und die lokale `.venv` sind zu verwenden.
- 4 Kriterien bestanden, 5 blocked, 97 not_run. Die 109 offenen Pflichtbelege und die zurückgestellten T19/T46/T47 bleiben bestehen; es gibt keine Freigabe.
- Die bisherigen Belege unter den Suffixen `35`, `2a4cdb5`, `98d0766`, `6ebde74` und `7199e5d` bleiben unverändert; neue Belege tragen Suffix `40b60ed` und den Laufzeit-Commit `40b60ed…`.
- P0a bleibt offen: Lizenzinventar und Paketentscheidung sind nicht freigegeben. G0 bleibt ohne Hörtest, G1 ohne vollständige Crash-Matrix, G3/G2/G4 bleiben zurückgestellt.
- Der 201er-Export und die UI-Zusatzproben ersetzen keine vollständigen Abnahmetests der jeweiligen T-IDs; die 16-Schritt-E2E-Abdeckung ist keine Kartenfreigabe.
- Das Paket wurde vor dieser Dokumentationsänderung aus Laufzeit-Commit `40b60ed…` gebaut; spätere reine Dokumentations- und Evidenzänderungen sind nicht rückwirkend im Paket.
