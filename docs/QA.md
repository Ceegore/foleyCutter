# Foley Sound Studio – QA-Bericht (Stand 2026-12-16)

**Umgebung:** Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM. Kein Release, kein Gate bestanden, keine Abnahme.
**Laufzeit-Commit:** `7855e6919baf954bd72f51f38664142db0810c60`
**Paket:** `out/Studio-Windows-x64-20261216-052720/manifest.json`, SHA256 `d8b60308b2e2fb9de70dfe8e009292d719a1670ea4c23a7d0618577a3f926fbf`; 5480 Dateien inkl. Manifest und Installer, 1169125187 Bytes ([package-7855e69.txt](evidence/package-7855e69.txt), [Paketinfo](evidence/package-7855e69-info.json)).
**Privates Testziel:** `../Studio-Test-20261216-052720` ([install-7855e69.txt](evidence/install-7855e69.txt)). Die bestehenden Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.

## Ergebnisübersicht
- **4 bestandene Kriterien:** T01 (101 identische Kopien in verschachteltem Ordner, Reimport dedupliziert), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-7855e69.txt](evidence/target-7855e69.txt), [studio-7855e69-verify.json](evidence/studio-7855e69-verify.json), [wal-7855e69.txt](evidence/wal-7855e69.txt)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- **P0a:** `in_progress`; Inventory erneuert, Lizenz-/Paketprüfung aber weiter `approved false` ([inventory-7855e69.txt](evidence/inventory-7855e69.txt)); übrige Karten blocked durch das P0a-Gate. Kein Gate-Approval.
- **Release-Check (Kit):** Exit 2 erwartet; 109 offene Nachweise (99 Tests + 10 Zusatzprüfungen), zurückgestellt T19, T46, T47 ([release-check-7855e69.json](evidence/release-check-7855e69.json)).
- **Zurückgestellt vom Nutzer:** Hörtest, G2, nicht geprüftes ML-Modell.
- **Performance 100/500 Videos:** keine vollständige Gesamtmessung; der 500er-UI-Lauf misst Bedienung und Seitenwechsel, nicht Import/Stapel/Gesamtsystem ([scale500-7855e69.txt](evidence/scale500-7855e69.txt)).

## Behebung der Prüfbefunde
Die Befunde B01–B52 aus den vorangehenden Runden wurden bestätigt und behoben. In dieser Runde kam B53 hinzu: Der Stapel-Dialog beendet beim Schließen das Polling. Beim Wiederöffnen wurden nur Quellen und Stapelliste geladen, der aktive Stapel aber nicht neu verbunden. Reproduziert: Der Stapel mit 2 Quellen war in der Engine auf `completed` (2/2 erfolgreich), die Anzeige nach dem Wiederöffnen blieb aber auf „LÄUFT“, 0/2, ohne Abschlussmeldung. Behoben durch erneutes Verbinden des aktiven, noch nicht terminalen Stapels beim Öffnen. `selectBatch` stellt für abgeschlossene Stapel die Abschlussmeldung wieder her und entfernt alte Meldungen bei anderen terminalen Ständen. Die Anleitung beschreibt Schließen und Wiederöffnen. Die Reopen-Probe zeigt nach dem Wiederöffnen „ABGESCHLOSSEN“, 2/2 erfolgreich und die Abschlussmeldung ([Log](evidence/ui-batch-reopen-7855e69.txt)); der Produkt-E2E schließt den Batch-Dialog während des Laufs und öffnet ihn wieder.

Die in B49–B52 korrigierten Punkte bleiben gültig: Engine-Suche nach Unterstrichen sowie Quellenname/-alias, Anleitung 500 Quellen pro Stapel und die korrigierte „Verwerfen“-Beschreibung; Escape schließt Dialoge (mit Berücksichtigung gesperrter Dialoge).

## Test- und Laufzeitprotokolle
- **Python gesamt:** 243 gesammelt, 239 bestanden, 4 übersprungen, Exit 0, 276,93 s ([full-7855e69.txt](evidence/full-7855e69.txt)); die 4 Skips sind POSIX-/Symlink-Portabilitätsfälle in `scripts/test_toolchain.py`.
- **Ziel-Suite:** 28 passed, Exit 0, 24,41 s ([target-7855e69.txt](evidence/target-7855e69.txt)).
- **SQLite-/WAL-Gate:** 19 passed, 50 deselected, Exit 0 ([wal-7855e69.txt](evidence/wal-7855e69.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests, Exit 0 ([desktop-7855e69.txt](evidence/desktop-7855e69.txt)).
- **Quell-E2E:** Exit 0; 25 Schritte, echte Wiedergabe, WAV-Export, 0 Renderer-Fehler; Wiedergabefortschritt 0 → 0,124467 s; Dauer 94,95 s ([e2e-source-7855e69.txt](evidence/e2e-source-7855e69.txt)). Der Batch-Schritt schließt den Dialog während des Laufs, öffnet ihn wieder und wartet auf „abgeschlossen“; der Lauf enthält weiterhin Modal-/Bestätigungs-/Escape-, Wiedergabestopp-, Sequenz-, Endlos- und Suchschritte.
- **Skalen-E2E:** Exit 0; 500 Quellen, 20 Seitenwechsel, p50 76 ms/p95 123 ms ([scale500-7855e69.txt](evidence/scale500-7855e69.txt)). Die Werte sind lokale Stichproben, kein 16-GB-Garantiewert.
- **Installierter E2E:** Exit 0; 25 Schritte, Wiedergabe 0 → 0,119849 s, 1 Export, 0 Page-Errors; Dauer 93,79 s ([installed-7855e69.txt](evidence/installed-7855e69.txt)).
- **Installierter Export:** `foley_engine verify --export` Exit 0, `status ok`, 1 Eintrag, keine Issues ([verify-7855e69.txt](evidence/verify-7855e69.txt)).
- **Doctor:** positive Installation Exit 0, `verified true`, `approved false`; Negativfall mit älterem Python Exit 2, `SQLITE_WAL_FIX_NOT_EVIDENCED (version=3.49.1)` ([studio-7855e69-verify.json](evidence/studio-7855e69-verify.json), [studio-7855e69.txt](evidence/studio-7855e69.txt), [reject-7855e69-verify.json](evidence/reject-7855e69-verify.json), [reject-7855e69.txt](evidence/reject-7855e69.txt)).
- **UI-Zusatzprobe 201 Kandidaten (Quell-App):** Deferred-Filter, Tastatur A/D/S mit Warnbestätigung, 201er-Bulk und Undo (201/201), Auftragstabelle über 202 Einträge, Markdown-Übernahme, manuelle Zuordnung, Namensvorschau über 201 Einträge mit Sperrstatus ([ui-review-requests-7855e69.json](evidence/ui-review-requests-7855e69.json), [Log](evidence/ui-review-requests-7855e69.txt)).
- **Stapel-Reopen-Probe (Quell-App):** Stapel mit 2 Quellen, Dialog während „LÄUFT“ geschlossen; Engine endet `completed` 2/2; nach dem Wiederöffnen zeigt die Anzeige „ABGESCHLOSSEN“, 2/2 und die Abschlussmeldung ([Log](evidence/ui-batch-reopen-7855e69.txt)).
- **Installierter 201-Varianten-Export:** Exit 0; Vorschau 88,00 s, Export 161,06 s, Erfolg „… 201 Datei(en) · verifiziert“, 201 WAVs rekursiv, 403 Dateien; auf Paket `20261216-052720` ([Bericht](evidence/ui-export201-installed-7855e69.json)).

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
$tag = '20261216-052720'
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
Push-Location 'D:\Projects\FoleyCutter\Studio-Test-20261216-052720\engine'
..\python.exe -B -m foley_engine verify --export 'D:\Projects\FoleyCutter\foley-sound-studio\.local\e2e-2026-12-16T04-28-23-123Z-6f4b7294\export\foley-export-20261216T042844Z-ae579b5d'
Pop-Location

# Doctor positive Installation (Exit 0, approved false)
pwsh -NoProfile -File scripts/doctor.ps1 -Config (Resolve-Path '../Studio-Test-20261216-052720/.local/tools.json').Path -Label studio-7855e69 -NpmLock (Resolve-Path '../Studio-Test-20261216-052720/package-lock.json').Path

# Doctor Negativfall (Exit 2 erwartet)
pwsh -NoProfile -File scripts/doctor.ps1 -Config "$pwd/.local/negative35.json" -Label reject-7855e69

# Release-/Evidenzprüfung im Kit (Exit 2 erwartet, 109 offene Nachweise)
cd 'D:\Projects\FoleyCutter\Foley_Sound_Studio_Starter_Kit_V3_2'
python3.12 -B agent/release_evidence.py --root ../foley-sound-studio --record ../foley-sound-studio/docs/release_evidence.json
```

## Hinweise und nächste Schritte
- Der `ELECTRON_RUN_AS_NODE=1`-Wert des Harness-Prozesses ist kein Produktfehler; ohne Rücknahme startet Electron als Node. Die gepinnte Node-Version 22.23.4 und die lokale `.venv` sind zu verwenden.
- 4 Kriterien bestanden, 5 blocked, 97 not_run. Die 109 offenen Pflichtbelege und die zurückgestellten T19/T46/T47 bleiben bestehen; es gibt keine Freigabe.
- Die bisherigen Belege unter den Suffixen `35`, `2a4cdb5`, `98d0766`, `6ebde74`, `7199e5d`, `40b60ed`, `0e718cc`, `48a017c`, `ae1a7ec`, `eee8df7`, `8470cf9`, `b2917a8`, `c84bfbf` und `d2d2a48` bleiben unverändert; neue Belege tragen Suffix `7855e69` und den Laufzeit-Commit `7855e69…`.
- Weitere UI-Pfade wurden auf vorangehenden Laufzeitständen ohne Befund geprüft: ZIP-/verwalteter Export und Loop-Vorschlag ([Exportlog](evidence/ui-export-formats-40b60ed.txt), [Looplog](evidence/ui-loop-propose-40b60ed.txt)), Pfeiltasten-/Modal-/Vorschlagsproben ([Pfeilprobe](evidence/ui-arrow-source-0e718cc.txt), [Modalprobe](evidence/ui-modal-shortcut-48a017c.txt), [Vorschlagsprobe](evidence/ui-revision-probe-0e718cc.txt)), Escape-Probe ([Log](evidence/ui-escape-dialogs-d2d2a48.txt)) sowie die Sequenzproben ([Seiten](evidence/ui-sequence-pages-b2917a8.txt), [Gesamt](evidence/ui-sequence-allpages-b2917a8.txt), [Runden](evidence/ui-sequence-rounds-b2917a8.txt)).
- P0a bleibt offen: Lizenzinventar und Paketentscheidung sind nicht freigegeben. G0 bleibt ohne Hörtest, G1 ohne vollständige Crash-Matrix, G3/G2/G4 bleiben zurückgestellt.
- Der 201er-Export, die UI-Zusatzproben und die 25-Schritt-E2E-Abdeckung ersetzen keine vollständigen Abnahmetests der jeweiligen T-IDs.
- Das Paket wurde vor dieser Dokumentationsänderung aus Laufzeit-Commit `7855e69…` gebaut; spätere reine Dokumentations- und Evidenzänderungen sind nicht rückwirkend im Paket.
