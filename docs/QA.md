# Foley Sound Studio – QA-Bericht (Stand 2026-12-16)

**Umgebung:** Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM. Kein Release, kein Gate bestanden, keine Abnahme.
**Laufzeit-Commit:** `48a017c27fc1d36b393ebf506ab4619ff2353a74`
**Paket:** `out/Studio-Windows-x64-20261216-022157/manifest.json`, SHA256 `3556be5d32be06b49269ff862bb568e8d789fabad2bc4812cf8601d80d20888a`; 5480 Dateien inkl. Manifest und Installer, 1169122767 Bytes ([package-48a017c.txt](evidence/package-48a017c.txt), [Paketinfo](evidence/package-48a017c-info.json)).
**Privates Testziel:** `../Studio-Test-20261216-022157` ([install-48a017c.txt](evidence/install-48a017c.txt)). Die bestehenden Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.

## Ergebnisübersicht
- **4 bestandene Kriterien:** T01 (101 identische Kopien in verschachteltem Ordner, Reimport dedupliziert), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-48a017c.txt](evidence/target-48a017c.txt), [studio-48a017c-verify.json](evidence/studio-48a017c-verify.json), [wal-48a017c.txt](evidence/wal-48a017c.txt)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- **P0a:** `in_progress`; Inventory erneuert, Lizenz-/Paketprüfung aber weiter `approved false` ([inventory-48a017c.txt](evidence/inventory-48a017c.txt)); übrige Karten blocked durch das P0a-Gate. Kein Gate-Approval.
- **Release-Check (Kit):** Exit 2 erwartet; 109 offene Nachweise (99 Tests + 10 Zusatzprüfungen), zurückgestellt T19, T46, T47 ([release-check-48a017c.json](evidence/release-check-48a017c.json)).
- **Zurückgestellt vom Nutzer:** Hörtest, G2, nicht geprüftes ML-Modell.
- **Performance 100/500 Videos:** keine vollständige Gesamtmessung; der 500er-UI-Lauf misst Bedienung und Seitenwechsel, nicht Import/Stapel/Gesamtsystem ([scale500-48a017c.txt](evidence/scale500-48a017c.txt)).

## Behebung der Prüfbefunde
Die Befunde B01–B43 aus den vorangehenden Runden wurden bestätigt und behoben. In dieser Runde kam B44 hinzu: Bei geöffnetem Modal (u. a. Vorschläge, Loop, Stapel, Aufträge) blieb der Fokus auf dem Auslöser außerhalb des Dialogs. Der globale Review-Handler prüfte nur den Fokus, nicht die Existenz eines offenen Modals; A/D/S änderten dadurch Bewertungen im Hintergrund. Behoben durch eine globale Modalsperre im CenterView; die Bedienungsanleitung beschreibt das Verhalten. Der Produkt-E2E prüft den Fall als Schritt `modal-shortcut-guard` ([E2E-Log](evidence/e2e-source-48a017c.txt), [UI-Probe](evidence/ui-modal-shortcut-48a017c.txt)). Einzelheiten und Verlauf stehen im [Projektstand](../../PROJEKTSTAND.md).

## Test- und Laufzeitprotokolle
- **Python gesamt:** 242 gesammelt, 238 bestanden, 4 übersprungen, Exit 0, 270,50 s ([full-48a017c.txt](evidence/full-48a017c.txt)); die 4 Skips sind POSIX-/Symlink-Portabilitätsfälle in `scripts/test_toolchain.py`.
- **Ziel-Suite:** 28 passed, Exit 0, 20,11 s ([target-48a017c.txt](evidence/target-48a017c.txt)).
- **SQLite-/WAL-Gate:** 19 passed, 50 deselected, Exit 0 ([wal-48a017c.txt](evidence/wal-48a017c.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests, Exit 0 ([desktop-48a017c.txt](evidence/desktop-48a017c.txt)).
- **Quell-E2E:** Exit 0; 18 Schritte, echte Wiedergabe, WAV-Export, 0 Renderer-Fehler; Wiedergabefortschritt 0 → 0,122445 s; Dauer 88,61 s ([e2e-source-48a017c.txt](evidence/e2e-source-48a017c.txt)). Enthält `arrow-cross-source` und `modal-shortcut-guard`.
- **Skalen-E2E:** Exit 0; 500 Quellen, 20 Seitenwechsel, p50 79 ms/p95 154 ms ([scale500-48a017c.txt](evidence/scale500-48a017c.txt)). Die Werte sind lokale Stichproben, kein 16-GB-Garantiewert.
- **Installierter E2E:** Exit 0; 18 Schritte, Wiedergabe 0 → 0,086568 s, 1 Export, 0 Page-Errors; Dauer 91,70 s ([installed-48a017c.txt](evidence/installed-48a017c.txt)).
- **Installierter Export:** `foley_engine verify --export` Exit 0, `status ok`, 1 Eintrag, keine Issues ([verify-48a017c.txt](evidence/verify-48a017c.txt)).
- **Doctor:** positive Installation Exit 0, `verified true`, `approved false`; Negativfall mit älterem Python Exit 2, `SQLITE_WAL_FIX_NOT_EVIDENCED (version=3.49.1)` ([studio-48a017c-verify.json](evidence/studio-48a017c-verify.json), [studio-48a017c.txt](evidence/studio-48a017c.txt), [reject-48a017c-verify.json](evidence/reject-48a017c-verify.json), [reject-48a017c.txt](evidence/reject-48a017c.txt)).
- **UI-Zusatzprobe 201 Kandidaten (Quell-App):** Deferred-Filter, Tastatur A/D/S mit Warnbestätigung, 201er-Bulk und Undo (201/201), Auftragstabelle über 202 Einträge, Markdown-Übernahme, manuelle Zuordnung, Namensvorschau über 201 Einträge mit Sperrstatus. Die Tastatur A/D/S wirkt ohne offenes Modal weiterhin ([ui-review-requests-48a017c.json](evidence/ui-review-requests-48a017c.json), [Log](evidence/ui-review-requests-48a017c.txt)).
- **Modal-Tastensperre (Quell-App):** Vorschlagsdialog geöffnet, Fokus auf `revision-tools-trigger` außerhalb des Dialogs; `D` änderte die Bewertung nicht, Dialog blieb offen ([Log](evidence/ui-modal-shortcut-48a017c.txt)).
- **Installierter 201-Varianten-Export:** Exit 0; Vorschau 85,09 s, Export 169,26 s, Erfolg „… 201 Datei(en) · verifiziert“, 201 WAVs rekursiv, 403 Dateien; auf Paket `20261216-022157` ([Bericht](evidence/ui-export201-installed-48a017c.json)).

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

# Quell-E2E (Exit 0, Mehrquellen-Modus mit 18 Schritten)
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
$tag = '20261216-022157'
$paket = "out/Studio-Windows-x64-$tag"
$ziel = "D:\Projects\FoleyCutter\Studio-Test-$tag"
npm run renderer:build
.venv/Scripts/python -B scripts/inventory.py
.venv/Scripts/python -B scripts/package.py build --output $paket
$hash = (Get-FileHash "$paket/manifest.json" -Algorithm SHA256).Hash.ToLower()
pwsh -NoProfile -File "$paket/Install.ps1" -ManifestSha256 $hash -Destination $ziel

# Installierter E2E (Exit 0, 18 Schritte)
$env:FOLEY_E2E_INSTALLED = $ziel
$env:FOLEY_E2E_MULTI = '1'
& $node apps/desktop/tests/product.e2e.mjs
Remove-Item Env:FOLEY_E2E_INSTALLED,Env:FOLEY_E2E_MULTI -ErrorAction Ignore
```

```powershell
# Export-Verifikation mit der installierten Engine (Exit 0)
Push-Location 'D:\Projects\FoleyCutter\Studio-Test-20261216-022157\engine'
..\python.exe -B -m foley_engine verify --export 'D:\Projects\FoleyCutter\foley-sound-studio\.local\e2e-2026-12-16T01-22-59-108Z-b1775971\export\foley-export-20261216T012320Z-020b997f'
Pop-Location

# Doctor positive Installation (Exit 0, approved false)
pwsh -NoProfile -File scripts/doctor.ps1 -Config (Resolve-Path '../Studio-Test-20261216-022157/.local/tools.json').Path -Label studio-48a017c -NpmLock (Resolve-Path '../Studio-Test-20261216-022157/package-lock.json').Path

# Doctor Negativfall (Exit 2 erwartet)
pwsh -NoProfile -File scripts/doctor.ps1 -Config "$pwd/.local/negative35.json" -Label reject-48a017c

# Release-/Evidenzprüfung im Kit (Exit 2 erwartet, 109 offene Nachweise)
cd 'D:\Projects\FoleyCutter\Foley_Sound_Studio_Starter_Kit_V3_2'
python3.12 -B agent/release_evidence.py --root ../foley-sound-studio --record ../foley-sound-studio/docs/release_evidence.json
```

## Hinweise und nächste Schritte
- Der `ELECTRON_RUN_AS_NODE=1`-Wert des Harness-Prozesses ist kein Produktfehler; ohne Rücknahme startet Electron als Node. Die gepinnte Node-Version 22.23.4 und die lokale `.venv` sind zu verwenden.
- 4 Kriterien bestanden, 5 blocked, 97 not_run. Die 109 offenen Pflichtbelege und die zurückgestellten T19/T46/T47 bleiben bestehen; es gibt keine Freigabe.
- Die bisherigen Belege unter den Suffixen `35`, `2a4cdb5`, `98d0766`, `6ebde74`, `7199e5d`, `40b60ed` und `0e718cc` bleiben unverändert; neue Belege tragen Suffix `48a017c` und den Laufzeit-Commit `48a017c…`.
- Weitere UI-Pfade wurden auf vorangehenden Laufzeitständen ohne Befund geprüft: ZIP-/verwalteter Export und Loop-Vorschlag ([Exportlog](evidence/ui-export-formats-40b60ed.txt), [Looplog](evidence/ui-loop-propose-40b60ed.txt)) sowie Pfeiltasten- und Vorschlagsproben ([Pfeilprobe](evidence/ui-arrow-source-0e718cc.txt), [Vorschlagsprobe](evidence/ui-revision-probe-0e718cc.txt)). Der aktuelle 18-Schritt-E2E enthält Quellenwechsel, Pfeiltasten und Modal-Sperre.
- P0a bleibt offen: Lizenzinventar und Paketentscheidung sind nicht freigegeben. G0 bleibt ohne Hörtest, G1 ohne vollständige Crash-Matrix, G3/G2/G4 bleiben zurückgestellt.
- Der 201er-Export, die UI-Zusatzproben und die 18-Schritt-E2E-Abdeckung ersetzen keine vollständigen Abnahmetests der jeweiligen T-IDs.
- Die Tastatursperre bei Modalen ist in der [Bedienungsanleitung](USER_GUIDE.md) beschrieben; eine vollständige Fokusfalle oder automatische Fokussierung aller Dialoge ist nicht umgesetzt.
- Das Paket wurde vor dieser Dokumentationsänderung aus Laufzeit-Commit `48a017c…` gebaut; spätere reine Dokumentations- und Evidenzänderungen sind nicht rückwirkend im Paket.
