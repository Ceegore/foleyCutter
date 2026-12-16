# Foley Sound Studio – QA-Bericht (Stand 2026-12-16)

**Umgebung:** Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM. Kein Release, kein Gate bestanden, keine Abnahme.
**Laufzeit-Commit:** `f1760fab90960f247933c9314e6f5d7b493b9d75`
**Paket:** `out/Studio-Windows-x64-20261216-063542/manifest.json`, SHA256 `d7934d7f3c68f150ace075caa1041dd474de31fdec463d13973b6c49b5d38eef`; 5480 Dateien inkl. Manifest und Installer, 1169125207 Bytes ([package-f1760fa.txt](evidence/package-f1760fa.txt), [Paketinfo](evidence/package-f1760fa-info.json)).
**Privates Testziel:** `../Studio-Test-20261216-063542` ([install-f1760fa.txt](evidence/install-f1760fa.txt)). Die bestehenden Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.

## Ergebnisübersicht
- **4 bestandene Kriterien:** T01 (101 identische Kopien in verschachteltem Ordner, Reimport dedupliziert), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-f1760fa.txt](evidence/target-f1760fa.txt), [studio-f1760fa-verify.json](evidence/studio-f1760fa-verify.json), [wal-f1760fa.txt](evidence/wal-f1760fa.txt)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- **P0a:** `in_progress`; Inventory erneuert, Lizenz-/Paketprüfung aber weiter `approved false` ([inventory-f1760fa.txt](evidence/inventory-f1760fa.txt)); übrige Karten blocked durch das P0a-Gate. Kein Gate-Approval.
- **Release-Check (Kit):** Exit 2 erwartet; 109 offene Nachweise (99 Tests + 10 Zusatzprüfungen), zurückgestellt T19, T46, T47 ([release-check-f1760fa.json](evidence/release-check-f1760fa.json)).
- **Zurückgestellt vom Nutzer:** Hörtest, G2, nicht geprüftes ML-Modell.
- **Performance 100/500 Videos:** keine vollständige Gesamtmessung; der 500er-UI-Lauf misst Bedienung und Seitenwechsel, nicht Import/Stapel/Gesamtsystem ([scale500-f1760fa.txt](evidence/scale500-f1760fa.txt)).

## Behebung der Prüfbefunde
Die Befunde B01–B55 aus den vorangehenden Runden wurden bestätigt und behoben. In dieser Runde kam B56 hinzu: Im Auftragseditor blieben nach einer Textänderung die alte Vorschau, die alte Warnungsbestätigung und ein aktiver „Übernehmen“-Button stehen. Die Engine verhindert einen stillen Alt-Commit (Neuparsing mit altem Preview-Hash → `STALE_REQUEST_CATALOG` bzw. fehlende Warnungsbestätigung), die UI zeigte aber eine veraltete Prüfung an. Jede Textänderung löscht jetzt Vorschau, Warnungsbestätigung, Commit-Meldung und Fehler; die Anleitung stellt klar, dass nach Änderungen erneut geprüft werden muss. Der neue E2E-Schritt `request-preview-invalidated-on-edit` besteht am Quellstand ([Quelllauf](evidence/e2e-source-f1760fa.txt)); gegen das zuvor installierte Paket `20261216-061259` scheitert er nach 27 bestandenen Schritten ([Negativlauf](evidence/e2e-oldinstall-f1760fa.txt)).

Die in B49–B55 korrigierten Punkte bleiben gültig: Engine-Suche nach Unterstrichen und Quellenangaben, Anleitung 500 Quellen pro Stapel, korrigierte „Verwerfen“-Beschreibung, Escape schließt Dialoge, Stapel-Dialog wird beim Wiederöffnen weiterverfolgt, abgebrochene Stapel erlauben keinen Retry, Wiedergabeende ohne Leertasten-Neustart.

## Test- und Laufzeitprotokolle
- **Python gesamt:** 243 gesammelt, 239 bestanden, 4 übersprungen, Exit 0, 284,19 s ([full-f1760fa.txt](evidence/full-f1760fa.txt)); die 4 Skips sind POSIX-/Symlink-Portabilitätsfälle in `scripts/test_toolchain.py`.
- **Ziel-Suite:** 28 passed, Exit 0, 26,13 s ([target-f1760fa.txt](evidence/target-f1760fa.txt)).
- **SQLite-/WAL-Gate:** 19 passed, 50 deselected, Exit 0 ([wal-f1760fa.txt](evidence/wal-f1760fa.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests, Exit 0 ([desktop-f1760fa.txt](evidence/desktop-f1760fa.txt)).
- **Quell-E2E:** Exit 0; 28 Schritte, echte Wiedergabe, WAV-Export, 0 Renderer-Fehler; Wiedergabefortschritt 0 → 0,100683 s; Dauer 101,21 s ([e2e-source-f1760fa.txt](evidence/e2e-source-f1760fa.txt)). Enthält `request-preview-invalidated-on-edit` sowie weiterhin Batch-Reopen, Batch-Abbruch, Modal-/Bestätigungs-/Escape-, Wiedergabestopp-, Sequenz-, Endlos-, Such- und Wiedergabeende-Schritte.
- **Skalen-E2E:** Exit 0; 500 Quellen, 20 Seitenwechsel, p50 73 ms/p95 122 ms ([scale500-f1760fa.txt](evidence/scale500-f1760fa.txt)). Die Werte sind lokale Stichproben, kein 16-GB-Garantiewert.
- **Installierter E2E:** Exit 0; 28 Schritte, Wiedergabe 0 → 0,118534 s, 1 Export, 0 Page-Errors; Dauer 104,98 s ([installed-f1760fa.txt](evidence/installed-f1760fa.txt)).
- **Negativlauf gegen Altpaket:** Der neue 28-Schritt-E2E gegen `Studio-Test-20261216-061259` besteht 27 Schritte und scheitert am Schritt `request-preview-invalidated-on-edit` (`Übernehmen nach Textänderung deaktiviert Zeitüberschreitung`, Exit 1) ([Log](evidence/e2e-oldinstall-f1760fa.txt)).
- **Installierter Export:** `foley_engine verify --export` Exit 0, `status ok`, 1 Eintrag, keine Issues ([verify-f1760fa.txt](evidence/verify-f1760fa.txt)).
- **Doctor:** positive Installation Exit 0, `verified true`, `approved false`; Negativfall mit älterem Python Exit 2, `SQLITE_WAL_FIX_NOT_EVIDENCED (version=3.49.1)` ([studio-f1760fa-verify.json](evidence/studio-f1760fa-verify.json), [studio-f1760fa.txt](evidence/studio-f1760fa.txt), [reject-f1760fa-verify.json](evidence/reject-f1760fa-verify.json), [reject-f1760fa.txt](evidence/reject-f1760fa.txt)).
- **UI-Zusatzprobe 201 Kandidaten (Quell-App):** Deferred-Filter, Tastatur A/D/S mit Warnbestätigung, 201er-Bulk und Undo (201/201), Auftragstabelle über 202 Einträge, Markdown-Übernahme, manuelle Zuordnung, Namensvorschau über 201 Einträge mit Sperrstatus ([ui-review-requests-f1760fa.json](evidence/ui-review-requests-f1760fa.json), [Log](evidence/ui-review-requests-f1760fa.txt)).
- **Installierter 201-Varianten-Export:** Exit 0; Vorschau 88,77 s, Export 168,74 s, Erfolg „… 201 Datei(en) · verifiziert“, 201 WAVs rekursiv, 403 Dateien; auf Paket `20261216-063542` ([Bericht](evidence/ui-export201-installed-f1760fa.json)).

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

# Quell-E2E (Exit 0, Mehrquellen-Modus mit 28 Schritten)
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
$tag = '20261216-063542'
$paket = "out/Studio-Windows-x64-$tag"
$ziel = "D:\Projects\FoleyCutter\Studio-Test-$tag"
npm run renderer:build
.venv/Scripts/python -B scripts/inventory.py
.venv/Scripts/python -B scripts/package.py build --output $paket
$hash = (Get-FileHash "$paket/manifest.json" -Algorithm SHA256).Hash.ToLower()
pwsh -NoProfile -File "$paket/Install.ps1" -ManifestSha256 $hash -Destination $ziel

# Installierter E2E (Exit 0, 28 Schritte)
$env:FOLEY_E2E_INSTALLED = $ziel
$env:FOLEY_E2E_MULTI = '1'
& $node apps/desktop/tests/product.e2e.mjs
Remove-Item Env:FOLEY_E2E_INSTALLED,Env:FOLEY_E2E_MULTI -ErrorAction Ignore
```

```powershell
# Export-Verifikation mit der installierten Engine (Exit 0)
Push-Location 'D:\Projects\FoleyCutter\Studio-Test-20261216-063542\engine'
..\python.exe -B -m foley_engine verify --export 'D:\Projects\FoleyCutter\foley-sound-studio\.local\e2e-2026-12-16T05-36-48-457Z-d2fc9e5c\export\foley-export-20261216T053710Z-0270ea3c'
Pop-Location

# Doctor positive Installation (Exit 0, approved false)
pwsh -NoProfile -File scripts/doctor.ps1 -Config (Resolve-Path '../Studio-Test-20261216-063542/.local/tools.json').Path -Label studio-f1760fa -NpmLock (Resolve-Path '../Studio-Test-20261216-063542/package-lock.json').Path

# Doctor Negativfall (Exit 2 erwartet)
pwsh -NoProfile -File scripts/doctor.ps1 -Config "$pwd/.local/negative35.json" -Label reject-f1760fa

# Release-/Evidenzprüfung im Kit (Exit 2 erwartet, 109 offene Nachweise)
cd 'D:\Projects\FoleyCutter\Foley_Sound_Studio_Starter_Kit_V3_2'
python3.12 -B agent/release_evidence.py --root ../foley-sound-studio --record ../foley-sound-studio/docs/release_evidence.json
```

## Hinweise und nächste Schritte
- Der `ELECTRON_RUN_AS_NODE=1`-Wert des Harness-Prozesses ist kein Produktfehler; ohne Rücknahme startet Electron als Node. Die gepinnte Node-Version 22.23.4 und die lokale `.venv` sind zu verwenden.
- 4 Kriterien bestanden, 5 blocked, 97 not_run. Die 109 offenen Pflichtbelege und die zurückgestellten T19/T46/T47 bleiben bestehen; es gibt keine Freigabe.
- Die bisherigen Belege unter den Suffixen `35`, `2a4cdb5`, `98d0766`, `6ebde74`, `7199e5d`, `40b60ed`, `0e718cc`, `48a017c`, `ae1a7ec`, `eee8df7`, `8470cf9`, `b2917a8`, `c84bfbf`, `d2d2a48`, `7855e69`, `dceafcc` und `d104e50` bleiben unverändert; neue Belege tragen Suffix `f1760fa` und den Laufzeit-Commit `f1760fa…`.
- Weitere UI-Pfade wurden auf vorangehenden Laufzeitständen ohne Befund geprüft: ZIP-/verwalteter Export und Loop-Vorschlag ([Exportlog](evidence/ui-export-formats-40b60ed.txt), [Looplog](evidence/ui-loop-propose-40b60ed.txt)), Pfeiltasten-/Modal-/Vorschlagsproben ([Pfeilprobe](evidence/ui-arrow-source-0e718cc.txt), [Modalprobe](evidence/ui-modal-shortcut-48a017c.txt), [Vorschlagsprobe](evidence/ui-revision-probe-0e718cc.txt)), Escape-Probe ([Log](evidence/ui-escape-dialogs-d2d2a48.txt)), Stapel-Reopen-Probe ([Log](evidence/ui-batch-reopen-7855e69.txt)), Abbruch-Probe ([Log](evidence/ui-batch-cancel-retry-dceafcc.txt)), Ende-Probe ([Log](evidence/ui-space-after-end-d104e50.txt)) sowie die Sequenzproben ([Seiten](evidence/ui-sequence-pages-b2917a8.txt), [Gesamt](evidence/ui-sequence-allpages-b2917a8.txt), [Runden](evidence/ui-sequence-rounds-b2917a8.txt)).
- P0a bleibt offen: Lizenzinventar und Paketentscheidung sind nicht freigegeben. G0 bleibt ohne Hörtest, G1 ohne vollständige Crash-Matrix, G3/G2/G4 bleiben zurückgestellt.
- Der 201er-Export, die UI-Zusatzproben und die 28-Schritt-E2E-Abdeckung ersetzen keine vollständigen Abnahmetests der jeweiligen T-IDs.
- Das Paket wurde vor dieser Dokumentationsänderung aus Laufzeit-Commit `f1760fa…` gebaut; spätere reine Dokumentations- und Evidenzänderungen sind nicht rückwirkend im Paket.
