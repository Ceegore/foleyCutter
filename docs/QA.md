# Foley Sound Studio – QA-Bericht (Stand 2026-12-16)

**Umgebung:** Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM. Kein Release, kein Gate bestanden, keine Abnahme.
**Laufzeit-Commit:** `4ab10bd05ccdc2b8b34b1e7bb1053a03c76f016c`
**Paket:** `out/Studio-Windows-x64-20261216-170411/manifest.json`, SHA256 `5fc473ad6cf2269a1f113d883aff609ba96d30055de80c1d6b3183350a1180a7`; 5480 Dateien inkl. Manifest und Installer, 1169140704 Bytes ([package-4ab10bd.txt](evidence/package-4ab10bd.txt), [Paketinfo](evidence/package-4ab10bd-info.json)).
**Privates Testziel:** `../Studio-Test-20261216-170411` ([install-4ab10bd.txt](evidence/install-4ab10bd.txt)). Die bestehenden Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.

## Ergebnisübersicht
- **4 bestandene Kriterien:** T01 (101 identische Kopien in verschachteltem Ordner, Reimport dedupliziert), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-4ab10bd.txt](evidence/target-4ab10bd.txt), [studio-4ab10bd-verify.json](evidence/studio-4ab10bd-verify.json), [wal-4ab10bd.txt](evidence/wal-4ab10bd.txt)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- **P0a:** `in_progress`; Inventory erneuert, Lizenz-/Paketprüfung aber weiter `approved false` ([inventory-4ab10bd.txt](evidence/inventory-4ab10bd.txt)); übrige Karten blocked durch das P0a-Gate. Kein Gate-Approval.
- **Release-Check (Kit):** Exit 2 erwartet; 109 offene Nachweise (99 Tests + 10 Zusatzprüfungen), zurückgestellt T19, T46, T47 ([release-check-4ab10bd.json](evidence/release-check-4ab10bd.json)).
- **Zurückgestellt vom Nutzer:** Hörtest, G2, nicht geprüftes ML-Modell.
- **Performance 500 Videos:** keine vollständige Gesamtmessung; der 500er-UI-Lauf misst Bedienung und Seitenwechsel, nicht Import/Stapel/Gesamtsystem ([scale500-4ab10bd.txt](evidence/scale500-4ab10bd.txt)).

## Behebung der Prüfbefunde
Die Befunde B01–B71 aus den vorangehenden Runden wurden bestätigt und behoben.

**B70 (Niedrig) in einer Vorrunde behoben: Irreführende Recovery-Auswahl bei Ordner/ZIP.** Der Dialog bot nach `DELIVERY_PENDING` für Ordner und ZIP wie bei Managed **Unterbrochenen Export abschließen** und **Unterbrochenen Export zurückrollen** an, obwohl die Engine bei Ordner/ZIP nach dem tatsächlichen Zustand entscheidet. Behoben: Bei Ordnern und ZIP gibt es **Unterbrochenen Export auflösen**; bei Managed bleiben die beiden echten Entscheidungen.

**B71 (Mittel) in der Vorrunde behoben: Folder-/ZIP-Staging-Recovery verlor gültiges Staging.** Der Start legte das private Staging unter einem zufälligen `.foley-staging-<hex>`-Namen an, speicherte diesen Ort jedoch nicht im Intent; auch Auswahl und ZIP-Name fehlten. Die Recovery erkannte das Staging nicht und stufte den Lauf als „abandon“ ein; die Staging-Dateien blieben liegen. Behoben: Der Intent speichert `staging_ref`, `candidate_ids` und `zip_name`; die Recovery findet und veröffentlicht das Staging nur bei unveränderter Autorisierung, verifiziert das Ziel und committet im Ledger. `rollback` entfernt das Staging; beim Übernehmen wird zuzuordnendes Staging bereinigt. Belege: drei Engine-Tests und UI-Probe ([export-tests-4ab10bd.txt](evidence/export-tests-4ab10bd.txt), [Staging-UI](evidence/staging-recovery-ui-ed4e94c.json)).

**B72 (Niedrig) in dieser Runde behoben: Nach `AUTHORIZATION_STALE` bot die UI keinen Abbruch an.** Die Engine liefert bei geänderter Freigabe den Fehler `AUTHORIZATION_STALE` mit dem Hinweis `hint=rollback`; die Oberfläche zeigte nur die Fehlermeldung und weiterhin **Unterbrochenen Export auflösen**, was erneut scheiterte. Für Ordner/ZIP war das Verwerfen des Stagings nur über einen direkten Engine-Aufruf möglich. Behoben: Die UI erklärt den Zustand verständlich und bietet für Ordner/ZIP zusätzlich **Unterbrochenen Export verwerfen** an; Managed behält **Unterbrochenen Export zurückrollen**. Das Angebot wird bei Einstellungs-/Zielwechsel und nach erfolgreicher Wiederherstellung zurückgesetzt. Die Anleitung beschreibt den Weg. Belege: Guard-Fixture vor der UI-Änderung ([Log](evidence/authorization-stale-probe-4ab10bd.txt)); UI-Probe mit zwei akzeptierten Varianten, Staging-Absturz und anschließender Ablehnung einer Variante (der Export-Knopf bleibt wegen der zweiten Variante aktiv) → Vorschau 1 Variante → `DELIVERY_PENDING` → Auflösen → Meldung zur geänderten Freigabe → **Unterbrochenen Export verwerfen** sichtbar → Klick → „Unterbrochener Export zurückgerollt“, Ziel leer ([Bericht](evidence/recovery-stale-ui-4ab10bd.json), [Log](evidence/recovery-stale-ui-4ab10bd.txt)). Der Guard ist zusätzlich mit `test_recovery_requires_current_authorization` in der Suite abgesichert (isolierte Testklasse, echter Projekt- und Review-Zustand).

**Bereits belegte Guard-Wirkung.** Ein simulierter Staging-Absturz, danach Ablehnung des akzeptierten Kandidaten: Recovery mit `action=finish` endet mit `AUTHORIZATION_STALE` (Details `hint=rollback`), der Intent bleibt `prepared`, Staging und Endstand bleiben unangetastet; ein anschließendes `action=rollback` entfernt das Staging und setzt den Intent auf `abandoned` ([Fixture](evidence/authorization-stale-probe-4ab10bd.txt)). Die Export-/Managed-Suite besteht mit 26/26 ([Log](evidence/export-tests-4ab10bd.txt)).

## Test- und Laufzeitprotokolle
- **Python gesamt:** 253 gesammelt, 249 bestanden, 4 übersprungen, Exit 0, 473,27 s ([full-4ab10bd.txt](evidence/full-4ab10bd.txt)); die 4 Skips sind POSIX-/Symlink-Portabilitätsfälle in `scripts/test_toolchain.py`.
- **Export-Suiten:** 26 passed (inkl. Staging- und Guard-Tests), Exit 0, 93,15 s ([export-tests-4ab10bd.txt](evidence/export-tests-4ab10bd.txt)).
- **Ziel-Suite:** 28 passed, Exit 0, 41,67 s ([target-4ab10bd.txt](evidence/target-4ab10bd.txt)).
- **SQLite-/WAL-Gate:** 19 passed, 50 deselected, Exit 0, 0,28 s ([wal-4ab10bd.txt](evidence/wal-4ab10bd.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests, Exit 0 ([desktop-4ab10bd.txt](evidence/desktop-4ab10bd.txt)).
- **Quell-E2E:** Exit 0; 35 Schritte, echte Wiedergabe, WAV-Export, 0 Renderer-Fehler; Wiedergabefortschritt 0 → 0,121875 s; Dauer 120,09 s ([e2e-source-4ab10bd.txt](evidence/e2e-source-4ab10bd.txt)).
- **Skalen-E2E:** Exit 0; 500 Quellen, 20 Seitenwechsel, p50 96 ms/p95 194 ms ([scale500-4ab10bd.txt](evidence/scale500-4ab10bd.txt)).
- **Installierter E2E:** Exit 0; 35 Schritte, Wiedergabe 0 → 0,0589 s, 1 Export, 0 Page-Errors; Dauer 125,01 s ([installed-4ab10bd.txt](evidence/installed-4ab10bd.txt)).
- **Installierter Export:** `foley_engine verify --export` Exit 0, `status ok`, 1 Eintrag, keine Issues ([verify-4ab10bd.txt](evidence/verify-4ab10bd.txt)).
- **Doctor:** positive Installation Exit 0, `verified true`, `approved false`; Negativfall mit älterem Python Exit 2, `SQLITE_WAL_FIX_NOT_EVIDENCED (version=3.49.1)` ([studio-4ab10bd-verify.json](evidence/studio-4ab10bd-verify.json), [studio-4ab10bd.txt](evidence/studio-4ab10bd.txt), [reject-4ab10bd-verify.json](evidence/reject-4ab10bd-verify.json), [reject-4ab10bd.txt](evidence/reject-4ab10bd.txt)).
- **UI-Zusatzprobe 201 Kandidaten (Quell-App):** Deferred-Filter, Tastatur A/D/S mit Warnbestätigung, 201er-Bulk und Undo (201/201), Auftragstabelle über 202 Einträge, Markdown-Übernahme, manuelle Zuordnung, Namensvorschau über 201 Einträge mit Sperrstatus ([ui-review-requests-4ab10bd.json](evidence/ui-review-requests-4ab10bd.json), [Log](evidence/ui-review-requests-4ab10bd.txt)).
- **Recovery-Proben (Quell-App):** Staging-Recovery aus der Vorrunde ([Bericht](evidence/staging-recovery-ui-ed4e94c.json)); neu B72: Stale-Autorisierung mit verbleibender akzeptierter Variante, sichtbarer Abbruch, Ziel bereinigt ([Bericht](evidence/recovery-stale-ui-4ab10bd.json)).
- **Installierter 201-Varianten-Export:** Exit 0; Vorschau 141,18 s, Export 265,05 s, Erfolg „… 201 Datei(en) · verifiziert“, 201 WAVs rekursiv, 403 Dateien; auf Paket `20261216-170411` ([Bericht](evidence/ui-export201-installed-4ab10bd.json)).

## Reproduktion

```powershell
# Im Produkt-Repo D:\Projects\FoleyCutter\foley-sound-studio
# Wichtig: Der Harness-Prozess darf ELECTRON_RUN_AS_NODE nicht gesetzt lassen.
Remove-Item Env:ELECTRON_RUN_AS_NODE -ErrorAction Ignore
$node = 'C:\Users\user\AppData\Roaming\fnm\node-versions\v22.23.4\installation\node.exe'

# Python gesamt (Exit 0)
$env:PYTHONPATH="$pwd/engine"; $env:PYTHONUTF8='1'
.venv/Scripts/python -B -m pytest -p no:cacheprovider -o addopts="" -q --tb=short engine/tests scripts/test_toolchain.py scripts/test_win_metrics.py

# Export-Suiten (Exit 0, 26 passed)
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
$tag = '20261216-170411'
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
Push-Location 'D:\Projects\FoleyCutter\Studio-Test-20261216-170411\engine'
..\python.exe -B -m foley_engine verify --export 'D:\Projects\FoleyCutter\foley-sound-studio\.local\e2e-2026-12-16T16-05-41-840Z-c7714d9a\export\foley-export-20261216T160613Z-fee1ef8c'
Pop-Location

# Doctor positive Installation (Exit 0, approved false)
pwsh -NoProfile -File scripts/doctor.ps1 -Config (Resolve-Path '../Studio-Test-20261216-170411/.local/tools.json').Path -Label studio-4ab10bd -NpmLock (Resolve-Path '../Studio-Test-20261216-170411/package-lock.json').Path

# Doctor Negativfall (Exit 2 erwartet)
pwsh -NoProfile -File scripts/doctor.ps1 -Config "$pwd/.local/negative35.json" -Label reject-4ab10bd

# Release-/Evidenzprüfung im Kit (Exit 2 erwartet, 109 offene Nachweise)
cd 'D:\Projects\FoleyCutter\Foley_Sound_Studio_Starter_Kit_V3_2'
python3.12 -B agent/release_evidence.py --root ../foley-sound-studio --record ../foley-sound-studio/docs/release_evidence.json
```

## Hinweise und nächste Schritte
- Der `ELECTRON_RUN_AS_NODE=1`-Wert des Harness-Prozesses ist kein Produktfehler; ohne Rücknahme startet Electron als Node. Der Quell-E2E sollte nicht parallel zur vollen Python-Suite laufen; ein solcher Lauf blieb in einer Vorrunde unter Last an einer Warnungs-Checkbox hängen, die isolierten Läufe bestanden. Ursache nicht als Produktfehler bestätigt.
- 4 Kriterien bestanden, 5 blocked, 97 not_run. Die 109 offenen Pflichtbelege und die zurückgestellten T19/T46/T47 bleiben bestehen; es gibt keine Freigabe.
- Die bisherigen Belege unter den Suffixen `35`, `2a4cdb5`, `98d0766`, `6ebde74`, `7199e5d`, `40b60ed`, `0e718cc`, `48a017c`, `ae1a7ec`, `eee8df7`, `8470cf9`, `b2917a8`, `c84bfbf`, `d2d2a48`, `7855e69`, `dceafcc`, `d104e50`, `f1760fa`, `85da898`, `7db9fb4`, `14175c4`, `c55d000`, `4f90805`, `d5a1308`, `52cd8ab`, `1ddc539`, `9d08883`, `33c2da1`, `37cd937`, `3e98422`, `02eb2df`, `8c0b054` und `ed4e94c` bleiben unverändert; neue Belege tragen Suffix `4ab10bd` und den Laufzeit-Commit `4ab10bd…`.
- Weitere UI-Pfade wurden auf vorangehenden Laufzeitständen ohne Befund geprüft: ZIP-/verwalteter Export und Loop-Vorschlag ([Exportlog](evidence/ui-export-formats-40b60ed.txt), [Looplog](evidence/ui-loop-propose-40b60ed.txt)), Pfeiltasten-/Modal-/Vorschlagsproben ([Pfeilprobe](evidence/ui-arrow-source-0e718cc.txt), [Modalprobe](evidence/ui-modal-shortcut-48a017c.txt), [Vorschlagsprobe](evidence/ui-revision-probe-0e718cc.txt)), Escape-Probe ([Log](evidence/ui-escape-dialogs-d2d2a48.txt)), Stapel-Reopen-Probe ([Log](evidence/ui-batch-reopen-7855e69.txt)), Abbruch-Probe ([Log](evidence/ui-batch-cancel-retry-dceafcc.txt)), Ende-Probe ([Log](evidence/ui-space-after-end-d104e50.txt)), Sequenzproben ([Seiten](evidence/ui-sequence-pages-b2917a8.txt), [Gesamt](evidence/ui-sequence-allpages-b2917a8.txt), [Runden](evidence/ui-sequence-rounds-b2917a8.txt)), Close-Failure-Probe ([Log](evidence/ui-close-failure-after-9d08883.txt)), Batch-Pause ([Bericht](evidence/ui-batch-pause-33c2da1.json)), Recovery mit alten Schaltflächen ([Abschluss](evidence/ui-export-recovery-finish-full-02eb2df.json), [Zurückrollen](evidence/ui-export-recovery-rollback-full-02eb2df.json)).
- P0a bleibt offen: Lizenzinventar und Paketentscheidung sind nicht freigegeben. G0 bleibt ohne Hörtest, G1 ohne vollständige Crash-Matrix, G3/G2/G4 bleiben zurückgestellt.
- **Offene Recovery-Grenzen:** Der Recovery-Dialog wird über einen erneuten Export-Start erreicht; dafür muss mindestens eine akzeptierte Variante vorhanden sein. Sind nach dem Absturz alle Varianten abgelehnt, ist der Export-Knopf deaktiviert und die Recovery aus der UI nicht erreichbar. Ein lesender Pending-/Recovery-Einstieg ohne Kandidatenauswahl ist offen. Für Ordner/ZIP ist ein freiwilliger Abbruch eines gültigen Stagings bei weiterhin gültiger Freigabe derzeit nur über den Engine-Aufruf `export.recover` mit `action=rollback` möglich; nach `AUTHORIZATION_STALE` steht **Unterbrochenen Export verwerfen** zur Verfügung.
- Der 201er-Export, die UI-Zusatzproben und die 35-Schritt-E2E-Abdeckung ersetzen keine vollständigen Abnahmetests der jeweiligen T-IDs.
- Das Paket wurde aus Laufzeit-Commit `4ab10bd…` gebaut; spätere Dokumentation und Evidenz sind nicht im Paket.
