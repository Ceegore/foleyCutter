# Foley Sound Studio – QA-Bericht (Stand 2026-12-16)

**Umgebung:** Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM. Kein Release, kein Gate bestanden, keine Abnahme.
**Laufzeit-Commit:** `d2d2a48818561a9054e0c11cf122fdddf767c470`
**Paket:** `out/Studio-Windows-x64-20261216-050442/manifest.json`, SHA256 `228e363aeb65d357a3fc95260983056b6acf725943ca88cc8956d25302f6aa2f`; 5480 Dateien inkl. Manifest und Installer, 1169124926 Bytes ([package-d2d2a48.txt](evidence/package-d2d2a48.txt), [Paketinfo](evidence/package-d2d2a48-info.json)).
**Privates Testziel:** `../Studio-Test-20261216-050442` ([install-d2d2a48.txt](evidence/install-d2d2a48.txt)). Die bestehenden Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.

## Ergebnisübersicht
- **4 bestandene Kriterien:** T01 (101 identische Kopien in verschachteltem Ordner, Reimport dedupliziert), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-d2d2a48.txt](evidence/target-d2d2a48.txt), [studio-d2d2a48-verify.json](evidence/studio-d2d2a48-verify.json), [wal-d2d2a48.txt](evidence/wal-d2d2a48.txt)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- **P0a:** `in_progress`; Inventory erneuert, Lizenz-/Paketprüfung aber weiter `approved false` ([inventory-d2d2a48.txt](evidence/inventory-d2d2a48.txt)); übrige Karten blocked durch das P0a-Gate. Kein Gate-Approval.
- **Release-Check (Kit):** Exit 2 erwartet; 109 offene Nachweise (99 Tests + 10 Zusatzprüfungen), zurückgestellt T19, T46, T47 ([release-check-d2d2a48.json](evidence/release-check-d2d2a48.json)).
- **Zurückgestellt vom Nutzer:** Hörtest, G2, nicht geprüftes ML-Modell.
- **Performance 100/500 Videos:** keine vollständige Gesamtmessung; der 500er-UI-Lauf misst Bedienung und Seitenwechsel, nicht Import/Stapel/Gesamtsystem ([scale500-d2d2a48.txt](evidence/scale500-d2d2a48.txt)).

## Behebung der Prüfbefunde
Die Befunde B01–B51 aus den vorangehenden Runden wurden bestätigt und behoben. In dieser Runde kam B52 hinzu: Der Plan verlangt „Esc Stop/Schließen gemäß Fokus“, aber nur der Exportdialog hatte einen Escape-Handler; die globale Dialog-Sperre verwarf Escape in allen anderen Dialogen. Dadurch ließen sich Vorschläge, Loop, Stapel, Aufträge und die Bulk-Bestätigung nicht mit Escape schließen. Behoben durch den gemeinsamen Hook `useEscapeClose`: Aktive Dialoge schließen per Escape; gesperrte Dialoge (laufende Vorschlags-, Loop-, Auftrags- oder Bulk-Aktion) ignorieren Escape. Batch und Export bleiben wie ihre Schließen-Schaltflächen schließbar. Die Anleitung nennt Escape jetzt auch als Dialog-Schließen. Die UI-Probe schließt alle fünf Dialoge per Escape ([Log](evidence/ui-escape-dialogs-d2d2a48.txt)); der E2E nutzt Escape für Batch- und Bulk-Dialog und prüft das Schließen des Vorschlagsdialogs als eigenen Schritt `escape-closes-dialog`.

Die in B49–B51 korrigierten Punkte bleiben gültig: Engine-Suche nach Namen mit Unterstrichen sowie Quellenname/-alias (durch den fortbestehenden Engine-Test abgedeckt), Anleitung 500 Quellen pro Stapel statt 32, „Verwerfen“ markiert den Vorschlag als verworfen und lässt ihn sichtbar.

## Test- und Laufzeitprotokolle
- **Python gesamt:** 243 gesammelt, 239 bestanden, 4 übersprungen, Exit 0, 275,82 s ([full-d2d2a48.txt](evidence/full-d2d2a48.txt)); die 4 Skips sind POSIX-/Symlink-Portabilitätsfälle in `scripts/test_toolchain.py`.
- **Ziel-Suite:** 28 passed, Exit 0, 27,06 s ([target-d2d2a48.txt](evidence/target-d2d2a48.txt)).
- **SQLite-/WAL-Gate:** 19 passed, 50 deselected, Exit 0 ([wal-d2d2a48.txt](evidence/wal-d2d2a48.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests, Exit 0 ([desktop-d2d2a48.txt](evidence/desktop-d2d2a48.txt)).
- **Quell-E2E:** Exit 0; 25 Schritte, echte Wiedergabe, WAV-Export, 0 Renderer-Fehler; Wiedergabefortschritt 0 → 0,123489 s; Dauer 96,00 s ([e2e-source-d2d2a48.txt](evidence/e2e-source-d2d2a48.txt)). Enthält `modal-shortcut-guard`, `bulk-confirm-shortcut-guard`, `playback-revision-stop`, `playback-reject-stop`, `sequence-start-active`, `endless-round-recompute`, `search-name-and-source` und `escape-closes-dialog`.
- **Skalen-E2E:** Exit 0; 500 Quellen, 20 Seitenwechsel, p50 70 ms/p95 117 ms ([scale500-d2d2a48.txt](evidence/scale500-d2d2a48.txt)). Die Werte sind lokale Stichproben, kein 16-GB-Garantiewert.
- **Installierter E2E:** Exit 0; 25 Schritte, Wiedergabe 0 → 0,114215 s, 1 Export, 0 Page-Errors; Dauer 100,81 s ([installed-d2d2a48.txt](evidence/installed-d2d2a48.txt)).
- **Installierter Export:** `foley_engine verify --export` Exit 0, `status ok`, 1 Eintrag, keine Issues ([verify-d2d2a48.txt](evidence/verify-d2d2a48.txt)).
- **Doctor:** positive Installation Exit 0, `verified true`, `approved false`; Negativfall mit älterem Python Exit 2, `SQLITE_WAL_FIX_NOT_EVIDENCED (version=3.49.1)` ([studio-d2d2a48-verify.json](evidence/studio-d2d2a48-verify.json), [studio-d2d2a48.txt](evidence/studio-d2d2a48.txt), [reject-d2d2a48-verify.json](evidence/reject-d2d2a48-verify.json), [reject-d2d2a48.txt](evidence/reject-d2d2a48.txt)).
- **UI-Zusatzprobe 201 Kandidaten (Quell-App):** Deferred-Filter, Tastatur A/D/S mit Warnbestätigung, 201er-Bulk und Undo (201/201), Auftragstabelle über 202 Einträge, Markdown-Übernahme, manuelle Zuordnung, Namensvorschau über 201 Einträge mit Sperrstatus ([ui-review-requests-d2d2a48.json](evidence/ui-review-requests-d2d2a48.json), [Log](evidence/ui-review-requests-d2d2a48.txt)).
- **Escape-Probe (Quell-App):** Vorschläge, Loop, Stapel, Aufträge und Bulk-Bestätigung schließen per Escape; 0 Renderer-Fehler ([Log](evidence/ui-escape-dialogs-d2d2a48.txt)).
- **Installierter 201-Varianten-Export:** Exit 0; Vorschau 86,82 s, Export 164,27 s, Erfolg „… 201 Datei(en) · verifiziert“, 201 WAVs rekursiv, 403 Dateien; auf Paket `20261216-050442` ([Bericht](evidence/ui-export201-installed-d2d2a48.json)).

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

# Quell-E2E (Exit 0, Mehrquellen-Modus mit 25 Schritten)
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
$tag = '20261216-050442'
$paket = "out/Studio-Windows-x64-$tag"
$ziel = "D:\Projects\FoleyCutter\Studio-Test-$tag"
npm run renderer:build
.venv/Scripts/python -B scripts/inventory.py
.venv/Scripts/python -B scripts/package.py build --output $paket
$hash = (Get-FileHash "$paket/manifest.json" -Algorithm SHA256).Hash.ToLower()
pwsh -NoProfile -File "$paket/Install.ps1" -ManifestSha256 $hash -Destination $ziel

# Installierter E2E (Exit 0, 25 Schritte)
$env:FOLEY_E2E_INSTALLED = $ziel
$env:FOLEY_E2E_MULTI = '1'
& $node apps/desktop/tests/product.e2e.mjs
Remove-Item Env:FOLEY_E2E_INSTALLED,Env:FOLEY_E2E_MULTI -ErrorAction Ignore
```

```powershell
# Export-Verifikation mit der installierten Engine (Exit 0)
Push-Location 'D:\Projects\FoleyCutter\Studio-Test-20261216-050442\engine'
..\python.exe -B -m foley_engine verify --export 'D:\Projects\FoleyCutter\foley-sound-studio\.local\e2e-2026-12-16T04-05-47-626Z-56c3bb63\export\foley-export-20261216T040608Z-6f241cd6'
Pop-Location

# Doctor positive Installation (Exit 0, approved false)
pwsh -NoProfile -File scripts/doctor.ps1 -Config (Resolve-Path '../Studio-Test-20261216-050442/.local/tools.json').Path -Label studio-d2d2a48 -NpmLock (Resolve-Path '../Studio-Test-20261216-050442/package-lock.json').Path

# Doctor Negativfall (Exit 2 erwartet)
pwsh -NoProfile -File scripts/doctor.ps1 -Config "$pwd/.local/negative35.json" -Label reject-d2d2a48

# Release-/Evidenzprüfung im Kit (Exit 2 erwartet, 109 offene Nachweise)
cd 'D:\Projects\FoleyCutter\Foley_Sound_Studio_Starter_Kit_V3_2'
python3.12 -B agent/release_evidence.py --root ../foley-sound-studio --record ../foley-sound-studio/docs/release_evidence.json
```

## Hinweise und nächste Schritte
- Der `ELECTRON_RUN_AS_NODE=1`-Wert des Harness-Prozesses ist kein Produktfehler; ohne Rücknahme startet Electron als Node. Die gepinnte Node-Version 22.23.4 und die lokale `.venv` sind zu verwenden.
- 4 Kriterien bestanden, 5 blocked, 97 not_run. Die 109 offenen Pflichtbelege und die zurückgestellten T19/T46/T47 bleiben bestehen; es gibt keine Freigabe.
- Die bisherigen Belege unter den Suffixen `35`, `2a4cdb5`, `98d0766`, `6ebde74`, `7199e5d`, `40b60ed`, `0e718cc`, `48a017c`, `ae1a7ec`, `eee8df7`, `8470cf9`, `b2917a8` und `c84bfbf` bleiben unverändert; neue Belege tragen Suffix `d2d2a48` und den Laufzeit-Commit `d2d2a48…`.
- Weitere UI-Pfade wurden auf vorangehenden Laufzeitständen ohne Befund geprüft: ZIP-/verwalteter Export und Loop-Vorschlag ([Exportlog](evidence/ui-export-formats-40b60ed.txt), [Looplog](evidence/ui-loop-propose-40b60ed.txt)), Pfeiltasten-/Modal-/Vorschlagsproben ([Pfeilprobe](evidence/ui-arrow-source-0e718cc.txt), [Modalprobe](evidence/ui-modal-shortcut-48a017c.txt), [Vorschlagsprobe](evidence/ui-revision-probe-0e718cc.txt)) sowie die Sequenzproben ([Seiten](evidence/ui-sequence-pages-b2917a8.txt), [Gesamt](evidence/ui-sequence-allpages-b2917a8.txt), [Runden](evidence/ui-sequence-rounds-b2917a8.txt)).
- P0a bleibt offen: Lizenzinventar und Paketentscheidung sind nicht freigegeben. G0 bleibt ohne Hörtest, G1 ohne vollständige Crash-Matrix, G3/G2/G4 bleiben zurückgestellt.
- Der 201er-Export, die UI-Zusatzproben und die 25-Schritt-E2E-Abdeckung ersetzen keine vollständigen Abnahmetests der jeweiligen T-IDs.
- Das Paket wurde vor dieser Dokumentationsänderung aus Laufzeit-Commit `d2d2a48…` gebaut; spätere reine Dokumentations- und Evidenzänderungen sind nicht rückwirkend im Paket.
