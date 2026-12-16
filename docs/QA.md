# Foley Sound Studio – QA-Bericht (Stand 2026-12-16)

**Umgebung:** Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM. Kein Release, kein Gate bestanden, keine Abnahme.
**Laufzeit-Commit:** `1ddc5398dea1f85b91e730402f6178f2afe1fb92`
**Paket:** `out/Studio-Windows-x64-20261216-103311/manifest.json`, SHA256 `52cd3d49cf0c6ba873e794f1860e3128e85456635393c2e85452da5c65182f70`; 5480 Dateien inkl. Manifest und Installer, 1169125730 Bytes ([package-1ddc539.txt](evidence/package-1ddc539.txt), [Paketinfo](evidence/package-1ddc539-info.json)).
**Privates Testziel:** `../Studio-Test-20261216-103311` ([install-1ddc539.txt](evidence/install-1ddc539.txt)). Die bestehenden Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.

## Ergebnisübersicht
- **4 bestandene Kriterien:** T01 (101 identische Kopien in verschachteltem Ordner, Reimport dedupliziert), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-1ddc539.txt](evidence/target-1ddc539.txt), [studio-1ddc539-verify.json](evidence/studio-1ddc539-verify.json), [wal-1ddc539.txt](evidence/wal-1ddc539.txt)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- **P0a:** `in_progress`; Inventory erneuert, Lizenz-/Paketprüfung aber weiter `approved false` ([inventory-1ddc539.txt](evidence/inventory-1ddc539.txt)); übrige Karten blocked durch das P0a-Gate. Kein Gate-Approval.
- **Release-Check (Kit):** Exit 2 erwartet; 109 offene Nachweise (99 Tests + 10 Zusatzprüfungen), zurückgestellt T19, T46, T47 ([release-check-1ddc539.json](evidence/release-check-1ddc539.json)).
- **Zurückgestellt vom Nutzer:** Hörtest, G2, nicht geprüftes ML-Modell.
- **Performance 100/500 Videos:** keine vollständige Gesamtmessung; der 500er-UI-Lauf misst Bedienung und Seitenwechsel, nicht Import/Stapel/Gesamtsystem ([scale500-1ddc539.txt](evidence/scale500-1ddc539.txt)).

## Behebung der Prüfbefunde
Die Befunde B01–B63 aus den vorangehenden Runden wurden bestätigt und behoben. In dieser Runde kam B64 hinzu: Nach erfolgreichem „Übernehmen“ im Auftragsdialog blieben die geparste Vorschau, die Warnungsbestätigung und der aktive „Übernehmen“-Button stehen. Der Katalog hatte sich geändert; ein zweiter Klick nutzte den alten Kataloghash und scheiterte an `STALE_REQUEST_CATALOG`. Reproduziert per UI mit Markdown-Vorschau und Übernahme: Erfolgsmeldung „Katalog übernommen · 1 neu / 0 unverändert“, danach weiter eine Vorschauzeile, aktiver Button, zweiter Klick → `STALE_REQUEST_CATALOG` ([Fehlerprobe](evidence/ui-request-commit-stale-before-1ddc539.txt)). Behoben: `onCommit` löscht nach Erfolg `parsed` und `warnAck`; die Anleitung nennt die erneute Prüfpflicht. Die Nachprobe zeigt 0 Vorschauzeilen und den deaktivierten Button ([Nachprobe](evidence/ui-request-commit-stale-after-1ddc539.txt)). Der Produkt-E2E prüft das im Schritt `request-commit-invalidates-preview` und umfasst nun 35 Schritte.

Die in B49–B63 korrigierten Punkte bleiben gültig: Suche nach Unterstrichen/Quellenangaben, Anleitung 500 Quellen, „Verwerfen“-Beschreibung, Escape-Schließen, Stapel-Reopen und Abschlussmeldung, kein Retry abgebrochener Stapel, Wiedergabeende ohne Leertasten-Neustart, Request-Vorschau-Invalidierung bei Textänderung, Seitenoffset-Klemmung, manuelle Auflösung mehrdeutiger Zuordnungen, Wellenform-Zoom ohne Auswahländerung, Sequenz/Endlos mit markierten Varianten bei leerem Filter, Space-Wiederholung ohne Umschalten, Loop-Vorschlag mit Default-Crossfade und Vorschlags-Invalidierung nach manuellen Änderungen.

**Test-Harness:** Ein Quell-E2E-Lauf erreichte alle 35 Schritte, wurde aber vom harten 240-s-Timeout des Node-Tests abgebrochen (plus ein 15-s-Screenshot-Hänger im best-effort-Pfad). Das Test-Timeout liegt jetzt bei 480 s, die Diagnose-Screenshots bei 8 s; der Wiederholungslauf bestand in 134 s. Der installierte Lauf bestand in 213 s; ein best-effort-Screenshot lief in 8 s Timeout, der Test setzte fort.

## Test- und Laufzeitprotokolle
- **Python gesamt:** 244 gesammelt, 240 bestanden, 4 übersprungen, Exit 0, 664,38 s ([full-1ddc539.txt](evidence/full-1ddc539.txt)); die 4 Skips sind POSIX-/Symlink-Portabilitätsfälle in `scripts/test_toolchain.py`.
- **Ziel-Suite:** 28 passed, Exit 0, 34,25 s ([target-1ddc539.txt](evidence/target-1ddc539.txt)).
- **SQLite-/WAL-Gate:** 19 passed, 50 deselected, Exit 0 ([wal-1ddc539.txt](evidence/wal-1ddc539.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests, Exit 0 ([desktop-1ddc539.txt](evidence/desktop-1ddc539.txt)).
- **Quell-E2E:** Exit 0; 35 Schritte, echte Wiedergabe, WAV-Export, 0 Renderer-Fehler; Wiedergabefortschritt 0 → 0,071938 s; Dauer 134,37 s ([e2e-source-1ddc539.txt](evidence/e2e-source-1ddc539.txt)).
- **Skalen-E2E:** Exit 0; 500 Quellen, 20 Seitenwechsel, p50 283 ms/p95 506 ms ([scale500-1ddc539.txt](evidence/scale500-1ddc539.txt)). Die Werte sind lokale Stichproben unter erhöhter Systemlast, kein 16-GB-Garantiewert.
- **Installierter E2E:** Exit 0; 35 Schritte, Wiedergabe 0 → 0,114592 s, 1 Export, 0 Page-Errors; Dauer 213,47 s ([installed-1ddc539.txt](evidence/installed-1ddc539.txt)).
- **Installierter Export:** `foley_engine verify --export` Exit 0, `status ok`, 1 Eintrag, keine Issues ([verify-1ddc539.txt](evidence/verify-1ddc539.txt)).
- **Doctor:** positive Installation Exit 0, `verified true`, `approved false`; Negativfall mit älterem Python Exit 2, `SQLITE_WAL_FIX_NOT_EVIDENCED (version=3.49.1)` ([studio-1ddc539-verify.json](evidence/studio-1ddc539-verify.json), [studio-1ddc539.txt](evidence/studio-1ddc539.txt), [reject-1ddc539-verify.json](evidence/reject-1ddc539-verify.json), [reject-1ddc539.txt](evidence/reject-1ddc539.txt)).
- **UI-Zusatzprobe 201 Kandidaten (Quell-App):** Deferred-Filter, Tastatur A/D/S mit Warnbestätigung, 201er-Bulk und Undo (201/201), Auftragstabelle über 202 Einträge, Markdown-Übernahme, manuelle Zuordnung, Namensvorschau über 201 Einträge mit Sperrstatus ([ui-review-requests-1ddc539.json](evidence/ui-review-requests-1ddc539.json), [Log](evidence/ui-review-requests-1ddc539.txt)).
- **Request-Commit-Proben (Quell-App):** Vor dem Fix blieb nach erfolgreichem Commit die Vorschau aktiv und der zweite Klick lieferte `STALE_REQUEST_CATALOG` ([Fehlerprobe](evidence/ui-request-commit-stale-before-1ddc539.txt)); nach dem Fix ist die Vorschau leer und der Button deaktiviert ([Nachprobe](evidence/ui-request-commit-stale-after-1ddc539.txt)).
- **Installierter 201-Varianten-Export:** Exit 0; Vorschau 118,17 s, Export 234,57 s, Erfolg „… 201 Datei(en) · verifiziert“, 201 WAVs rekursiv, 403 Dateien; auf Paket `20261216-103311` ([Bericht](evidence/ui-export201-installed-1ddc539.json)).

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

# Quell-E2E (Exit 0, Mehrquellen-Modus mit 35 Schritten)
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
$tag = '20261216-103311'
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
Push-Location 'D:\Projects\FoleyCutter\Studio-Test-20261216-103311\engine'
..\python.exe -B -m foley_engine verify --export 'D:\Projects\FoleyCutter\foley-sound-studio\.local\e2e-2026-12-16T09-34-58-427Z-4ec3a146\export\foley-export-20261216T093528Z-c9e2470e'
Pop-Location

# Doctor positive Installation (Exit 0, approved false)
pwsh -NoProfile -File scripts/doctor.ps1 -Config (Resolve-Path '../Studio-Test-20261216-103311/.local/tools.json').Path -Label studio-1ddc539 -NpmLock (Resolve-Path '../Studio-Test-20261216-103311/package-lock.json').Path

# Doctor Negativfall (Exit 2 erwartet)
pwsh -NoProfile -File scripts/doctor.ps1 -Config "$pwd/.local/negative35.json" -Label reject-1ddc539

# Release-/Evidenzprüfung im Kit (Exit 2 erwartet, 109 offene Nachweise)
cd 'D:\Projects\FoleyCutter\Foley_Sound_Studio_Starter_Kit_V3_2'
python3.12 -B agent/release_evidence.py --root ../foley-sound-studio --record ../foley-sound-studio/docs/release_evidence.json
```

## Hinweise und nächste Schritte
- Der `ELECTRON_RUN_AS_NODE=1`-Wert des Harness-Prozesses ist kein Produktfehler; ohne Rücknahme startet Electron als Node. Die gepinnte Node-Version 22.23.4 und die lokale `.venv` sind zu verwenden.
- 4 Kriterien bestanden, 5 blocked, 97 not_run. Die 109 offenen Pflichtbelege und die zurückgestellten T19/T46/T47 bleiben bestehen; es gibt keine Freigabe.
- Die bisherigen Belege unter den Suffixen `35`, `2a4cdb5`, `98d0766`, `6ebde74`, `7199e5d`, `40b60ed`, `0e718cc`, `48a017c`, `ae1a7ec`, `eee8df7`, `8470cf9`, `b2917a8`, `c84bfbf`, `d2d2a48`, `7855e69`, `dceafcc`, `d104e50`, `f1760fa`, `85da898`, `7db9fb4`, `14175c4`, `c55d000`, `4f90805`, `d5a1308` und `52cd8ab` bleiben unverändert; neue Belege tragen Suffix `1ddc539` und den Laufzeit-Commit `1ddc539…`.
- Weitere UI-Pfade wurden auf vorangehenden Laufzeitständen ohne Befund geprüft: ZIP-/verwalteter Export und Loop-Vorschlag ([Exportlog](evidence/ui-export-formats-40b60ed.txt), [Looplog](evidence/ui-loop-propose-40b60ed.txt)), Pfeiltasten-/Modal-/Vorschlagsproben ([Pfeilprobe](evidence/ui-arrow-source-0e718cc.txt), [Modalprobe](evidence/ui-modal-shortcut-48a017c.txt), [Vorschlagsprobe](evidence/ui-revision-probe-0e718cc.txt)), Escape-Probe ([Log](evidence/ui-escape-dialogs-d2d2a48.txt)), Stapel-Reopen-Probe ([Log](evidence/ui-batch-reopen-7855e69.txt)), Abbruch-Probe ([Log](evidence/ui-batch-cancel-retry-dceafcc.txt)), Ende-Probe ([Log](evidence/ui-space-after-end-d104e50.txt)), Sequenzproben ([Seiten](evidence/ui-sequence-pages-b2917a8.txt), [Gesamt](evidence/ui-sequence-allpages-b2917a8.txt), [Runden](evidence/ui-sequence-rounds-b2917a8.txt)).
- P0a bleibt offen: Lizenzinventar und Paketentscheidung sind nicht freigegeben. G0 bleibt ohne Hörtest, G1 ohne vollständige Crash-Matrix, G3/G2/G4 bleiben zurückgestellt.
- Der 201er-Export, die UI-Zusatzproben und die 35-Schritt-E2E-Abdeckung ersetzen keine vollständigen Abnahmetests der jeweiligen T-IDs.
- Das Paket wurde aus Laufzeit-Commit `1ddc539…` gebaut; spätere Dokumentation und Evidenz sind nicht im Paket.
