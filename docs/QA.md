# Foley Sound Studio – QA-Bericht (Stand 2026-12-16)

**Umgebung:** Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM. Kein Release, kein Gate bestanden, keine Abnahme.
**Laufzeit-Commit:** `51bd38d5c19c566d4b523523c37f465eef4adc51`
**Paket:** `out/Studio-Windows-x64-20261216-173745/manifest.json`, SHA256 `9ff2fc496ba779f1114c4f9122684ea1967acda35f696280c3780229b4bf394b`; 5480 Dateien inkl. Manifest und Installer, 1169145244 Bytes ([package-51bd38d.txt](evidence/package-51bd38d.txt), [Paketinfo](evidence/package-51bd38d-info.json)).
**Privates Testziel:** `../Studio-Test-20261216-173745` ([install-51bd38d.txt](evidence/install-51bd38d.txt)). Die bestehenden Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.

## Ergebnisübersicht
- **4 bestandene Kriterien:** T01 (101 identische Kopien in verschachteltem Ordner, Reimport dedupliziert), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-51bd38d.txt](evidence/target-51bd38d.txt), [studio-51bd38d-verify.json](evidence/studio-51bd38d-verify.json), [wal-51bd38d.txt](evidence/wal-51bd38d.txt)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- **P0a:** `in_progress`; Inventory erneuert, Lizenz-/Paketprüfung aber weiter `approved false` ([inventory-51bd38d.txt](evidence/inventory-51bd38d.txt)); übrige Karten blocked durch das P0a-Gate. Kein Gate-Approval.
- **Release-Check (Kit):** Exit 2 erwartet; 109 offene Nachweise (99 Tests + 10 Zusatzprüfungen), zurückgestellt T19, T46, T47 ([release-check-51bd38d.json](evidence/release-check-51bd38d.json)).
- **Zurückgestellt vom Nutzer:** Hörtest, G2, nicht geprüftes ML-Modell.
- **Performance 500 Videos:** keine vollständige Gesamtmessung; der 500er-UI-Lauf misst Bedienung und Seitenwechsel, nicht Import/Stapel/Gesamtsystem ([scale500-51bd38d.txt](evidence/scale500-51bd38d.txt)).

## Behebung der Prüfbefunde
Die Befunde B01–B72 aus den vorangehenden Runden wurden bestätigt und behoben.

**B70, B71, B72 (Vorrunden).** Bei Ordnern/ZIP gibt es für Recovery die zustandsbasierte Aktion **Unterbrochenen Export auflösen** (B70). Der Intent speichert Staging-Referenz, Auswahl und ZIP-Namen; die Recovery findet und veröffentlicht gültiges Staging nur bei unveränderter Autorisierung und bereinigt es, Rollback entfernt es kontrolliert (B71). Nach `AUTHORIZATION_STALE` zeigt die UI für Ordner/ZIP **Unterbrochenen Export verwerfen** an; Managed behält **Unterbrochenen Export zurückrollen** (B72). Belege: [Export-Suiten](evidence/export-tests-51bd38d.txt), [Staging-UI](evidence/staging-recovery-ui-ed4e94c.json), [Stale-UI](evidence/recovery-stale-ui-4ab10bd.json).

**B73 (Mittel) in dieser Runde behoben: Recovery war bei 0 akzeptierten Varianten aus der UI nicht erreichbar.** Der Export-Knopf ist deaktiviert, sobald `accepted === 0`; die Recovery-Oberfläche entstand bislang nur, wenn ein erneuter Export-Start mit `DELIVERY_PENDING` fehlschlug. Wurde nach einem Absturz die letzte akzeptierte Variante abgelehnt, blockierte der Pending-Lauf das Ziel, war aber weder sichtbar noch auflösbar. Behoben:

- Neue lesende Methode `export.status` in Vertrag, Controller und Engine (Folder/ZIP und Managed). Sie liefert ausschließlich `kind`, `pending`, `run_id`, `state` – keinen absoluten Zielpfad – und verändert weder Dateien noch Ledger. Die Bridge erlaubte und validierte die Methode bereits mit Ziel-Token und `kind`.
- Neue Schaltfläche **Wiederherstellung** im Aktionsbereich, die den Exportdialog unabhängig von akzeptierten Varianten öffnet. Im Dialog prüft **Unterbrochenen Export prüfen** lesend; bei Pending erscheinen die bestehenden Wiederherstellungsoptionen, sonst bleibt es bei einer Meldung. Der Einstieg ist in der Anleitung beschrieben.

**Belege.** Neue Tests: `test_export_status_reports_pending_folder_staging` (Folder-Pending `prepared`, anderes Ziel-Kind ohne Pending, kein Pending nach Rollback); Managed-Statusprüfung (`publishing` im Pending, kein Pending nach Abschluss) ([export-tests-51bd38d.txt](evidence/export-tests-51bd38d.txt), 27/27 in 99,51 s). UI-Probe mit 0 akzeptierten Varianten: Export-Knopf deaktiviert, **Wiederherstellung** aktiv; nach Zielauswahl ist die Vorschau deaktiviert, **Unterbrochenen Export prüfen** findet den Pending-Lauf (`.foley-staging-827456bdc644`); Auflösen endet erwartungsgemäß mit `AUTHORIZATION_STALE`, **Unterbrochenen Export verwerfen** erscheint, danach ist das Ziel leer ([Bericht](evidence/recovery-entry-ui-51bd38d.json), [Log](evidence/recovery-entry-ui-51bd38d.txt), [Fixture](evidence/recovery-entry-fixture-51bd38d.txt)).

## Test- und Laufzeitprotokolle
- **Python gesamt:** 254 gesammelt, 250 bestanden, 4 übersprungen, Exit 0, 516,97 s ([full-51bd38d.txt](evidence/full-51bd38d.txt)); die 4 Skips sind POSIX-/Symlink-Portabilitätsfälle in `scripts/test_toolchain.py`.
- **Export-Suiten:** 27 passed (inkl. Staging-, Guard- und Status-Tests), Exit 0, 99,51 s ([export-tests-51bd38d.txt](evidence/export-tests-51bd38d.txt)).
- **Ziel-Suite:** 28 passed, Exit 0, 41,03 s ([target-51bd38d.txt](evidence/target-51bd38d.txt)).
- **SQLite-/WAL-Gate:** 19 passed, 50 deselected, Exit 0, 0,28 s ([wal-51bd38d.txt](evidence/wal-51bd38d.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests, Exit 0 ([desktop-51bd38d.txt](evidence/desktop-51bd38d.txt)).
- **Quell-E2E:** Exit 0; 35 Schritte, echte Wiedergabe, WAV-Export, 0 Renderer-Fehler; Wiedergabefortschritt 0 → 0,130943 s; Dauer 120,66 s ([e2e-source-51bd38d.txt](evidence/e2e-source-51bd38d.txt)).
- **Skalen-E2E:** Exit 0; 500 Quellen, 20 Seitenwechsel, p50 121 ms/p95 209 ms ([scale500-51bd38d.txt](evidence/scale500-51bd38d.txt)).
- **Installierter E2E:** Exit 0; 35 Schritte, Wiedergabe 0 → 0,1348 s, 1 Export, 0 Page-Errors; Dauer 129,80 s ([installed-51bd38d.txt](evidence/installed-51bd38d.txt)).
- **Installierter Export:** `foley_engine verify --export` Exit 0, `status ok`, 1 Eintrag, keine Issues ([verify-51bd38d.txt](evidence/verify-51bd38d.txt)).
- **Doctor:** positive Installation Exit 0, `verified true`, `approved false`; Negativfall mit älterem Python Exit 2, `SQLITE_WAL_FIX_NOT_EVIDENCED (version=3.49.1)` ([studio-51bd38d-verify.json](evidence/studio-51bd38d-verify.json), [studio-51bd38d.txt](evidence/studio-51bd38d.txt), [reject-51bd38d-verify.json](evidence/reject-51bd38d-verify.json), [reject-51bd38d.txt](evidence/reject-51bd38d.txt)).
- **UI-Zusatzprobe 201 Kandidaten (Quell-App):** Deferred-Filter, Tastatur A/D/S mit Warnbestätigung, 201er-Bulk und Undo (201/201), Auftragstabelle über 202 Einträge, Markdown-Übernahme, manuelle Zuordnung, Namensvorschau über 201 Einträge mit Sperrstatus ([ui-review-requests-51bd38d.json](evidence/ui-review-requests-51bd38d.json), [Log](evidence/ui-review-requests-51bd38d.txt)).
- **Recovery-Einstieg ohne akzeptierte Varianten (Quell-App):** Export-Knopf deaktiviert, **Wiederherstellung** aktiv; Statusprüfung, Pending-Panel, Stale-Abbruch, Ziel bereinigt ([Bericht](evidence/recovery-entry-ui-51bd38d.json)).
- **Installierter 201-Varianten-Export:** Exit 0; Vorschau 142,11 s, Export 262,99 s, Erfolg „… 201 Datei(en) · verifiziert“, 201 WAVs rekursiv, 403 Dateien; auf Paket `20261216-173745` ([Bericht](evidence/ui-export201-installed-51bd38d.json)).

## Reproduktion

```powershell
# Im Produkt-Repo D:\Projects\FoleyCutter\foley-sound-studio
# Wichtig: Der Harness-Prozess darf ELECTRON_RUN_AS_NODE nicht gesetzt lassen.
Remove-Item Env:ELECTRON_RUN_AS_NODE -ErrorAction Ignore
$node = 'C:\Users\user\AppData\Roaming\fnm\node-versions\v22.23.4\installation\node.exe'

# Python gesamt (Exit 0)
$env:PYTHONPATH="$pwd/engine"; $env:PYTHONUTF8='1'
.venv/Scripts/python -B -m pytest -p no:cacheprovider -o addopts="" -q --tb=short engine/tests scripts/test_toolchain.py scripts/test_win_metrics.py

# Export-Suiten (Exit 0, 27 passed)
.venv/Scripts/python -B -m pytest -p no:cacheprovider -o addopts="" -q --tb=short engine/tests/test_export.py engine/tests/test_export_managed.py

# Ziel-Suite (Exit 0, 28 passed)
.venv/Scripts/python -B -m pytest -p no:cacheprovider -o addopts="" -q --tb=short engine/tests/test_scale.py engine/tests/test_pcm.py engine/tests/test_formats.py

# SQLite-/WAL-Gate (Exit 0, 19 passed, 50 deselected)
.venv/Scripts/python -B -m pytest -p no:cacheprovider -o addopts="" -q --tb=short engine/tests/test_store.py scripts/test_toolchain.py -k 'sqlite or wal'

# Desktop (Typprüfung, Renderer-Build, 32 Node-Tests, Exit 0)
$env:Path = "$(Split-Path $node);$env:Path"
pwsh -NoProfile -File scripts/test.ps1 -Suite desktop

# Quell-E2E (Exit 0, Mehrquellen-Modus mit 35 Schritten; nicht parallel zur vollen Python-Suite starten)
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
$tag = '20261216-173745'
$paket = "out/Studio-Windows-x64-$tag"
$ziel = "D:\Projects\FoleyCutter\Studio-Test-$tag"
npm run renderer:build
.venv/Scripts/python -B scripts/inventory.py
.venv/Scripts/python -B scripts/package.py build --output $paket
$hash = (Get-FileHash "$paket/manifest.json" -Algorithm SHA256).Hash.ToLower()
pwsh -NoProfile -File "$paket/Install.ps1" -ManifestSha256 $hash -Destination $ziel

# Installierter E2E (Exit 0, 35 Schritte)
$env:FOLEY_E2E_INSTALLED = $ziel
$env:FOLEY_E2E_MULTI = '1'
& $node apps/desktop/tests/product.e2e.mjs
Remove-Item Env:FOLEY_E2E_INSTALLED,Env:FOLEY_E2E_MULTI -ErrorAction Ignore
```

```powershell
# Export-Verifikation mit der installierten Engine (Exit 0)
Push-Location 'D:\Projects\FoleyCutter\Studio-Test-20261216-173745\engine'
..\python.exe -B -m foley_engine verify --export 'D:\Projects\FoleyCutter\foley-sound-studio\.local\e2e-2026-12-16T16-39-19-954Z-f3098b53\export\foley-export-20261216T163955Z-33803a35'
Pop-Location

# Doctor positive Installation (Exit 0, approved false)
pwsh -NoProfile -File scripts/doctor.ps1 -Config (Resolve-Path '../Studio-Test-20261216-173745/.local/tools.json').Path -Label studio-51bd38d -NpmLock (Resolve-Path '../Studio-Test-20261216-173745/package-lock.json').Path

# Doctor Negativfall (Exit 2 erwartet)
pwsh -NoProfile -File scripts/doctor.ps1 -Config "$pwd/.local/negative35.json" -Label reject-51bd38d

# Release-/Evidenzprüfung im Kit (Exit 2 erwartet, 109 offene Nachweise)
cd 'D:\Projects\FoleyCutter\Foley_Sound_Studio_Starter_Kit_V3_2'
python3.12 -B agent/release_evidence.py --root ../foley-sound-studio --record ../foley-sound-studio/docs/release_evidence.json
```

## Hinweise und nächste Schritte
- Der `ELECTRON_RUN_AS_NODE=1`-Wert des Harness-Prozesses ist kein Produktfehler; ohne Rücknahme startet Electron als Node. Der Quell-E2E sollte nicht parallel zur vollen Python-Suite laufen; ein solcher Lauf blieb in einer Vorrunde unter Last an einer Warnungs-Checkbox hängen, die isolierten Läufe bestanden. Ursache nicht als Produktfehler bestätigt.
- 4 Kriterien bestanden, 5 blocked, 97 not_run. Die 109 offenen Pflichtbelege und die zurückgestellten T19/T46/T47 bleiben bestehen; es gibt keine Freigabe.
- Die bisherigen Belege unter den Suffixen `35`, `2a4cdb5`, `98d0766`, `6ebde74`, `7199e5d`, `40b60ed`, `0e718cc`, `48a017c`, `ae1a7ec`, `eee8df7`, `8470cf9`, `b2917a8`, `c84bfbf`, `d2d2a48`, `7855e69`, `dceafcc`, `d104e50`, `f1760fa`, `85da898`, `7db9fb4`, `14175c4`, `c55d000`, `4f90805`, `d5a1308`, `52cd8ab`, `1ddc539`, `9d08883`, `33c2da1`, `37cd937`, `3e98422`, `02eb2df`, `8c0b054`, `ed4e94c` und `4ab10bd` bleiben unverändert; neue Belege tragen Suffix `51bd38d` und den Laufzeit-Commit `51bd38d…`.
- Weitere UI-Pfade wurden auf vorangehenden Laufzeitständen ohne Befund geprüft: ZIP-/verwalteter Export und Loop-Vorschlag ([Exportlog](evidence/ui-export-formats-40b60ed.txt), [Looplog](evidence/ui-loop-propose-40b60ed.txt)), Pfeiltasten-/Modal-/Vorschlagsproben ([Pfeilprobe](evidence/ui-arrow-source-0e718cc.txt), [Modalprobe](evidence/ui-modal-shortcut-48a017c.txt), [Vorschlagsprobe](evidence/ui-revision-probe-0e718cc.txt)), Escape-Probe ([Log](evidence/ui-escape-dialogs-d2d2a48.txt)), Stapel-Reopen-Probe ([Log](evidence/ui-batch-reopen-7855e69.txt)), Abbruch-Probe ([Log](evidence/ui-batch-cancel-retry-dceafcc.txt)), Ende-Probe ([Log](evidence/ui-space-after-end-d104e50.txt)), Sequenzproben ([Seiten](evidence/ui-sequence-pages-b2917a8.txt), [Gesamt](evidence/ui-sequence-allpages-b2917a8.txt), [Runden](evidence/ui-sequence-rounds-b2917a8.txt)), Close-Failure-Probe ([Log](evidence/ui-close-failure-after-9d08883.txt)), Batch-Pause ([Bericht](evidence/ui-batch-pause-33c2da1.json)), Recovery mit alten Schaltflächen ([Abschluss](evidence/ui-export-recovery-finish-full-02eb2df.json), [Zurückrollen](evidence/ui-export-recovery-rollback-full-02eb2df.json)).
- P0a bleibt offen: Lizenzinventar und Paketentscheidung sind nicht freigegeben. G0 bleibt ohne Hörtest, G1 ohne vollständige Crash-Matrix, G3/G2/G4 bleiben zurückgestellt.
- **Offene Grenzen:** Der neue Pending-Einstieg ist im UI für Ordner/ZIP belegt; der Managed-Einstieg bei 0 akzeptierten Varianten ist auf Engine-/Vertragsebene getestet, aber nicht per UI-Probe. Für Ordner/ZIP ist ein freiwilliger Abbruch eines gültigen Stagings bei weiterhin gültiger Freigabe derzeit nur über den Engine-Aufruf `export.recover` mit `action=rollback` möglich; nach `AUTHORIZATION_STALE` steht **Unterbrochenen Export verwerfen** zur Verfügung.
- Der 201er-Export, die UI-Zusatzproben und die 35-Schritt-E2E-Abdeckung ersetzen keine vollständigen Abnahmetests der jeweiligen T-IDs.
- Das Paket wurde aus Laufzeit-Commit `51bd38d…` gebaut; spätere Dokumentation und Evidenz sind nicht im Paket.
