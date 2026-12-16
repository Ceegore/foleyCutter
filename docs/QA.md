# Foley Sound Studio – QA-Bericht (Stand 2026-12-16)

**Umgebung:** Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM. Kein Release, kein Gate bestanden, keine Abnahme.
**Laufzeit-Commit:** `85da898ffecc04d83632b4ada52f28cfeec0c325` (Test-Harness-Fix danach: `55bd4178b4a6bb24676bc9ff52884c50def9b185`, nicht im Paket)
**Paket:** `out/Studio-Windows-x64-20261216-065921/manifest.json`, SHA256 `068ba35b050d948ab6c92c66de8f56fe6c0776a6cfb7ef71938f97f73fb6cdfa`; 5480 Dateien inkl. Manifest und Installer, 1169125281 Bytes ([package-85da898.txt](evidence/package-85da898.txt), [Paketinfo](evidence/package-85da898-info.json)).
**Privates Testziel:** `../Studio-Test-20261216-065921` ([install-85da898.txt](evidence/install-85da898.txt)). Die bestehenden Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.

## Ergebnisübersicht
- **4 bestandene Kriterien:** T01 (101 identische Kopien in verschachteltem Ordner, Reimport dedupliziert), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-85da898.txt](evidence/target-85da898.txt), [studio-85da898-verify.json](evidence/studio-85da898-verify.json), [wal-85da898.txt](evidence/wal-85da898.txt)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- **P0a:** `in_progress`; Inventory erneuert, Lizenz-/Paketprüfung aber weiter `approved false` ([inventory-85da898.txt](evidence/inventory-85da898.txt)); übrige Karten blocked durch das P0a-Gate. Kein Gate-Approval.
- **Release-Check (Kit):** Exit 2 erwartet; 109 offene Nachweise (99 Tests + 10 Zusatzprüfungen), zurückgestellt T19, T46, T47 ([release-check-85da898.json](evidence/release-check-85da898.json)).
- **Zurückgestellt vom Nutzer:** Hörtest, G2, nicht geprüftes ML-Modell.
- **Performance 100/500 Videos:** keine vollständige Gesamtmessung; der 500er-UI-Lauf misst Bedienung und Seitenwechsel, nicht Import/Stapel/Gesamtsystem ([scale500-85da898.txt](evidence/scale500-85da898.txt)).

## Behebung der Prüfbefunde
Die Befunde B01–B56 aus den vorangehenden Runden wurden bestätigt und behoben. In dieser Runde kam B57 hinzu: Der Seitenoffset der Variantenliste wurde nur bei Filter-/Suchwechsel zurückgesetzt. Entfernte eine Entscheidung den letzten Treffer der aktuellen Seite aus dem Filter, blieb die Liste auf der leeren Folgeseite stehen (0 Zeilen, Pager „201–200 von 200“, Statistik 200 Treffer). Behoben durch Klemmung auf die letzte gültige Seite, sobald `offset > 0` und `offset >= total`. Die UI-Probe bestätigt nach der Entscheidung 200 Zeilen und „1–200 von 200“ ([Log](evidence/ui-filter-lastpage-85da898.txt)).

Die in B49–B56 korrigierten Punkte bleiben gültig: Suche nach Unterstrichen/Quellenangaben, Anleitung 500 Quellen, „Verwerfen“-Beschreibung, Escape-Schließen, Stapel-Reopen und Abschlussmeldung, kein Retry abgebrochener Stapel, Wiedergabeende ohne Leertasten-Neustart, Request-Vorschau-Invalidierung.

**Test-Harness-Befund:** Der installierte E2E-Lauf auf dem finalen Paket scheiterte zunächst, weil der Test unmittelbar nach „accept“ den Export-Button prüfte, bevor das asynchrone Store-Update abgeschlossen war ([erster Lauf](evidence/installed-race-85da898.txt)). Die Anwendung war nicht regressiv; der Test wartet nun auf den aktiven Export-Button (Test-Commit `55bd417…`). Der Wiederholungslauf bestand 28 Schritte ([Log](evidence/installed-85da898.txt)).

## Test- und Laufzeitprotokolle
- **Python gesamt:** 243 gesammelt, 239 bestanden, 4 übersprungen, Exit 0, 285,74 s ([full-85da898.txt](evidence/full-85da898.txt)); die 4 Skips sind POSIX-/Symlink-Portabilitätsfälle in `scripts/test_toolchain.py`.
- **Ziel-Suite:** 28 passed, Exit 0, 25,38 s ([target-85da898.txt](evidence/target-85da898.txt)).
- **SQLite-/WAL-Gate:** 19 passed, 50 deselected, Exit 0 ([wal-85da898.txt](evidence/wal-85da898.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests, Exit 0 ([desktop-85da898.txt](evidence/desktop-85da898.txt)).
- **Quell-E2E:** Exit 0; 28 Schritte, echte Wiedergabe, WAV-Export, 0 Renderer-Fehler; Wiedergabefortschritt 0 → 0,121736 s; Dauer 102,26 s ([e2e-source-85da898.txt](evidence/e2e-source-85da898.txt)).
- **Skalen-E2E:** Exit 0; 500 Quellen, 20 Seitenwechsel, p50 71 ms/p95 115 ms ([scale500-85da898.txt](evidence/scale500-85da898.txt)). Die Werte sind lokale Stichproben, kein 16-GB-Garantiewert.
- **Installierter E2E:** Exit 0 nach Test-Harness-Fix; 28 Schritte, Wiedergabe 0 → 0,119981 s, 1 Export, 0 Page-Errors; Dauer 96,35 s ([installed-85da898.txt](evidence/installed-85da898.txt)). Erster Lauf vor Testfix: [installed-race-85da898.txt](evidence/installed-race-85da898.txt).
- **Installierter Export:** `foley_engine verify --export` Exit 0, `status ok`, 1 Eintrag, keine Issues ([verify-85da898.txt](evidence/verify-85da898.txt)).
- **Doctor:** positive Installation Exit 0, `verified true`, `approved false`; Negativfall mit älterem Python Exit 2, `SQLITE_WAL_FIX_NOT_EVIDENCED (version=3.49.1)` ([studio-85da898-verify.json](evidence/studio-85da898-verify.json), [studio-85da898.txt](evidence/studio-85da898.txt), [reject-85da898-verify.json](evidence/reject-85da898-verify.json), [reject-85da898.txt](evidence/reject-85da898.txt)).
- **UI-Zusatzprobe 201 Kandidaten (Quell-App):** Deferred-Filter, Tastatur A/D/S mit Warnbestätigung, 201er-Bulk und Undo (201/201), Auftragstabelle über 202 Einträge, Markdown-Übernahme, manuelle Zuordnung, Namensvorschau über 201 Einträge mit Sperrstatus ([ui-review-requests-85da898.json](evidence/ui-review-requests-85da898.json), [Log](evidence/ui-review-requests-85da898.txt)).
- **Filter-Offset-Probe (Quell-App):** 201 abgelehnt, Filter „Abgelehnt“, Seite 2, einzigen Eintrag auf „Zurückgestellt“ gesetzt; danach 200 Zeilen, Pager „1–200 von 200“, Statistik 200 Treffer ([Log](evidence/ui-filter-lastpage-85da898.txt)).
- **Installierter 201-Varianten-Export:** Exit 0; Vorschau 88,65 s, Export 169,77 s, Erfolg „… 201 Datei(en) · verifiziert“, 201 WAVs rekursiv, 403 Dateien; auf Paket `20261216-065921` ([Bericht](evidence/ui-export201-installed-85da898.json)).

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
$tag = '20261216-065921'
$paket = "out/Studio-Windows-x64-$tag"
$ziel = "D:\Projects\FoleyCutter\Studio-Test-$tag"
npm run renderer:build
.venv/Scripts/python -B scripts/inventory.py
.venv/Scripts/python -B scripts/package.py build --output $paket
$hash = (Get-FileHash "$paket/manifest.json" -Algorithm SHA256).Hash.ToLower()
pwsh -NoProfile -File "$paket/Install.ps1" -ManifestSha256 $hash -Destination $ziel

# Installierter E2E (Exit 0, 28 Schritte; Testfix 55bd417 enthalten)
$env:FOLEY_E2E_INSTALLED = $ziel
$env:FOLEY_E2E_MULTI = '1'
& $node apps/desktop/tests/product.e2e.mjs
Remove-Item Env:FOLEY_E2E_INSTALLED,Env:FOLEY_E2E_MULTI -ErrorAction Ignore
```

```powershell
# Export-Verifikation mit der installierten Engine (Exit 0)
Push-Location 'D:\Projects\FoleyCutter\Studio-Test-20261216-065921\engine'
..\python.exe -B -m foley_engine verify --export 'D:\Projects\FoleyCutter\foley-sound-studio\.local\e2e-2026-12-16T06-02-44-727Z-c7d3ca5b\export\foley-export-20261216T060304Z-df3b3d9e'
Pop-Location

# Doctor positive Installation (Exit 0, approved false)
pwsh -NoProfile -File scripts/doctor.ps1 -Config (Resolve-Path '../Studio-Test-20261216-065921/.local/tools.json').Path -Label studio-85da898 -NpmLock (Resolve-Path '../Studio-Test-20261216-065921/package-lock.json').Path

# Doctor Negativfall (Exit 2 erwartet)
pwsh -NoProfile -File scripts/doctor.ps1 -Config "$pwd/.local/negative35.json" -Label reject-85da898

# Release-/Evidenzprüfung im Kit (Exit 2 erwartet, 109 offene Nachweise)
cd 'D:\Projects\FoleyCutter\Foley_Sound_Studio_Starter_Kit_V3_2'
python3.12 -B agent/release_evidence.py --root ../foley-sound-studio --record ../foley-sound-studio/docs/release_evidence.json
```

## Hinweise und nächste Schritte
- Der `ELECTRON_RUN_AS_NODE=1`-Wert des Harness-Prozesses ist kein Produktfehler; ohne Rücknahme startet Electron als Node. Die gepinnte Node-Version 22.23.4 und die lokale `.venv` sind zu verwenden.
- 4 Kriterien bestanden, 5 blocked, 97 not_run. Die 109 offenen Pflichtbelege und die zurückgestellten T19/T46/T47 bleiben bestehen; es gibt keine Freigabe.
- Die bisherigen Belege unter den Suffixen `35`, `2a4cdb5`, `98d0766`, `6ebde74`, `7199e5d`, `40b60ed`, `0e718cc`, `48a017c`, `ae1a7ec`, `eee8df7`, `8470cf9`, `b2917a8`, `c84bfbf`, `d2d2a48`, `7855e69`, `dceafcc`, `d104e50` und `f1760fa` bleiben unverändert; neue Belege tragen Suffix `85da898` und den Laufzeit-Commit `85da898…`.
- Weitere UI-Pfade wurden auf vorangehenden Laufzeitständen ohne Befund geprüft: ZIP-/verwalteter Export und Loop-Vorschlag ([Exportlog](evidence/ui-export-formats-40b60ed.txt), [Looplog](evidence/ui-loop-propose-40b60ed.txt)), Pfeiltasten-/Modal-/Vorschlagsproben ([Pfeilprobe](evidence/ui-arrow-source-0e718cc.txt), [Modalprobe](evidence/ui-modal-shortcut-48a017c.txt), [Vorschlagsprobe](evidence/ui-revision-probe-0e718cc.txt)), Escape-Probe ([Log](evidence/ui-escape-dialogs-d2d2a48.txt)), Stapel-Reopen-Probe ([Log](evidence/ui-batch-reopen-7855e69.txt)), Abbruch-Probe ([Log](evidence/ui-batch-cancel-retry-dceafcc.txt)), Ende-Probe ([Log](evidence/ui-space-after-end-d104e50.txt)), Sequenzproben ([Seiten](evidence/ui-sequence-pages-b2917a8.txt), [Gesamt](evidence/ui-sequence-allpages-b2917a8.txt), [Runden](evidence/ui-sequence-rounds-b2917a8.txt)).
- P0a bleibt offen: Lizenzinventar und Paketentscheidung sind nicht freigegeben. G0 bleibt ohne Hörtest, G1 ohne vollständige Crash-Matrix, G3/G2/G4 bleiben zurückgestellt.
- Der 201er-Export, die UI-Zusatzproben und die 28-Schritt-E2E-Abdeckung ersetzen keine vollständigen Abnahmetests der jeweiligen T-IDs.
- Das Paket wurde aus Laufzeit-Commit `85da898…` gebaut; Testfix `55bd417…` und spätere Dokumentation/Evidenz sind nicht im Paket.
