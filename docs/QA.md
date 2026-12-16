# Foley Sound Studio – QA-Bericht (Stand 2026-12-16)

**Umgebung:** Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM. Kein Release, kein Gate bestanden, keine Abnahme.
**Laufzeit-Commit:** `14175c4bd133884f04cccb80df1f08f3a73302c3`
**Paket:** `out/Studio-Windows-x64-20261216-075200/manifest.json`, SHA256 `b2b43ef191b74478a76ce9c5d767532e1ed2804024b3e9554462c1514c7df67f`; 5480 Dateien inkl. Manifest und Installer, 1169125255 Bytes ([package-14175c4.txt](evidence/package-14175c4.txt), [Paketinfo](evidence/package-14175c4-info.json)).
**Privates Testziel:** `../Studio-Test-20261216-075200` ([install-14175c4.txt](evidence/install-14175c4.txt)). Die bestehenden Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.

## Ergebnisübersicht
- **4 bestandene Kriterien:** T01 (101 identische Kopien in verschachteltem Ordner, Reimport dedupliziert), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-14175c4.txt](evidence/target-14175c4.txt), [studio-14175c4-verify.json](evidence/studio-14175c4-verify.json), [wal-14175c4.txt](evidence/wal-14175c4.txt)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- **P0a:** `in_progress`; Inventory erneuert, Lizenz-/Paketprüfung aber weiter `approved false` ([inventory-14175c4.txt](evidence/inventory-14175c4.txt)); übrige Karten blocked durch das P0a-Gate. Kein Gate-Approval.
- **Release-Check (Kit):** Exit 2 erwartet; 109 offene Nachweise (99 Tests + 10 Zusatzprüfungen), zurückgestellt T19, T46, T47 ([release-check-14175c4.json](evidence/release-check-14175c4.json)).
- **Zurückgestellt vom Nutzer:** Hörtest, G2, nicht geprüftes ML-Modell.
- **Performance 100/500 Videos:** keine vollständige Gesamtmessung; der 500er-UI-Lauf misst Bedienung und Seitenwechsel, nicht Import/Stapel/Gesamtsystem ([scale500-14175c4.txt](evidence/scale500-14175c4.txt)).

## Behebung der Prüfbefunde
Die Befunde B01–B58 aus den vorangehenden Runden wurden bestätigt und behoben. In dieser Runde kam B59 hinzu: Die Zoom-Schaltflächen **−**, **+** und **Gesamt** der Wellenform liegen innerhalb der Wellenform, deren `onPointerDown` die Zeigererfassung setzt und einen Auswahl-Drag beginnt. Ein Mausklick auf „Vergrößern“ löste dadurch den Drag-Pfad aus; der Klick wurde per Pointer-Capture abgefangen und zoomte nicht. Reproduziert: Vor dem Klick Gesamtansicht mit Auswahl 0–48000, nach dem Klick unverändert Gesamtansicht und 0–48000 ([Fehlerprobe](evidence/ui-wave-zoom-before-14175c4.txt)). Behoben durch `stopPropagation` für `pointerdown` und `dblclick` auf der Zoomsteuerung; die Anleitung nennt die Zoom-Schaltflächen. Die Nachprobe zoomt auf `0.10 s bis 0.90 s, gezoomt` bei unveränderter Auswahl ([Nachprobe](evidence/ui-wave-zoom-after-14175c4.txt)). Der Produkt-E2E prüft Zoomen und Gesamtansicht mit unverändertem Start/Ende im Schritt `wave-zoom-preserves-selection`; er umfasst nun 30 Schritte.

Die in B49–B58 korrigierten Punkte bleiben gültig: Suche nach Unterstrichen/Quellenangaben, Anleitung 500 Quellen, „Verwerfen“-Beschreibung, Escape-Schließen, Stapel-Reopen und Abschlussmeldung, kein Retry abgebrochener Stapel, Wiedergabeende ohne Leertasten-Neustart, Request-Vorschau-Invalidierung, Seitenoffset-Klemmung und manuelle Auflösung mehrdeutiger Zuordnungen. Der E2E wartet nach „accept“ auf den asynchron aktualisierten Export-Button (Test-Commit `55bd417…`).

## Test- und Laufzeitprotokolle
- **Python gesamt:** 243 gesammelt, 239 bestanden, 4 übersprungen, Exit 0, 286,62 s ([full-14175c4.txt](evidence/full-14175c4.txt)); die 4 Skips sind POSIX-/Symlink-Portabilitätsfälle in `scripts/test_toolchain.py`.
- **Ziel-Suite:** 28 passed, Exit 0, 25,73 s ([target-14175c4.txt](evidence/target-14175c4.txt)).
- **SQLite-/WAL-Gate:** 19 passed, 50 deselected, Exit 0 ([wal-14175c4.txt](evidence/wal-14175c4.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests, Exit 0 ([desktop-14175c4.txt](evidence/desktop-14175c4.txt)).
- **Quell-E2E:** Exit 0; 30 Schritte, echte Wiedergabe, WAV-Export, 0 Renderer-Fehler; Wiedergabefortschritt 0 → 0,120517 s; Dauer 105,06 s ([e2e-source-14175c4.txt](evidence/e2e-source-14175c4.txt)).
- **Skalen-E2E:** Exit 0; 500 Quellen, 20 Seitenwechsel, p50 86 ms/p95 167 ms ([scale500-14175c4.txt](evidence/scale500-14175c4.txt)). Die Werte sind lokale Stichproben, kein 16-GB-Garantiewert.
- **Installierter E2E:** Exit 0; 30 Schritte, Wiedergabe 0 → 0,101858 s, 1 Export, 0 Page-Errors; Dauer 112,22 s ([installed-14175c4.txt](evidence/installed-14175c4.txt)).
- **Installierter Export:** `foley_engine verify --export` Exit 0, `status ok`, 1 Eintrag, keine Issues ([verify-14175c4.txt](evidence/verify-14175c4.txt)).
- **Doctor:** positive Installation Exit 0, `verified true`, `approved false`; Negativfall mit älterem Python Exit 2, `SQLITE_WAL_FIX_NOT_EVIDENCED (version=3.49.1)` ([studio-14175c4-verify.json](evidence/studio-14175c4-verify.json), [studio-14175c4.txt](evidence/studio-14175c4.txt), [reject-14175c4-verify.json](evidence/reject-14175c4-verify.json), [reject-14175c4.txt](evidence/reject-14175c4.txt)).
- **UI-Zusatzprobe 201 Kandidaten (Quell-App):** Deferred-Filter, Tastatur A/D/S mit Warnbestätigung, 201er-Bulk und Undo (201/201), Auftragstabelle über 202 Einträge, Markdown-Übernahme, manuelle Zuordnung, Namensvorschau über 201 Einträge mit Sperrstatus ([ui-review-requests-14175c4.json](evidence/ui-review-requests-14175c4.json), [Log](evidence/ui-review-requests-14175c4.txt)).
- **Zoom-Proben (Quell-App):** Vor dem Fix blieb „Vergrößern“ ohne Wirkung (Gesamtansicht, Auswahl 0–48000) ([Fehlerprobe](evidence/ui-wave-zoom-before-14175c4.txt)); nach dem Fix zoomt der Klick auf 0,10–0,90 s bei unveränderter Auswahl ([Nachprobe](evidence/ui-wave-zoom-after-14175c4.txt)).
- **Installierter 201-Varianten-Export:** Exit 0; Vorschau 90,34 s, Export 169,23 s, Erfolg „… 201 Datei(en) · verifiziert“, 201 WAVs rekursiv, 403 Dateien; auf Paket `20261216-075200` ([Bericht](evidence/ui-export201-installed-14175c4.json)).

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

# Quell-E2E (Exit 0, Mehrquellen-Modus mit 30 Schritten)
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
$tag = '20261216-075200'
$paket = "out/Studio-Windows-x64-$tag"
$ziel = "D:\Projects\FoleyCutter\Studio-Test-$tag"
npm run renderer:build
.venv/Scripts/python -B scripts/inventory.py
.venv/Scripts/python -B scripts/package.py build --output $paket
$hash = (Get-FileHash "$paket/manifest.json" -Algorithm SHA256).Hash.ToLower()
pwsh -NoProfile -File "$paket/Install.ps1" -ManifestSha256 $hash -Destination $ziel

# Installierter E2E (Exit 0, 30 Schritte)
$env:FOLEY_E2E_INSTALLED = $ziel
$env:FOLEY_E2E_MULTI = '1'
& $node apps/desktop/tests/product.e2e.mjs
Remove-Item Env:FOLEY_E2E_INSTALLED,Env:FOLEY_E2E_MULTI -ErrorAction Ignore
```

```powershell
# Export-Verifikation mit der installierten Engine (Exit 0)
Push-Location 'D:\Projects\FoleyCutter\Studio-Test-20261216-075200\engine'
..\python.exe -B -m foley_engine verify --export 'D:\Projects\FoleyCutter\foley-sound-studio\.local\e2e-2026-12-16T06-53-08-559Z-f5fd4793\export\foley-export-20261216T065330Z-88b31d45'
Pop-Location

# Doctor positive Installation (Exit 0, approved false)
pwsh -NoProfile -File scripts/doctor.ps1 -Config (Resolve-Path '../Studio-Test-20261216-075200/.local/tools.json').Path -Label studio-14175c4 -NpmLock (Resolve-Path '../Studio-Test-20261216-075200/package-lock.json').Path

# Doctor Negativfall (Exit 2 erwartet)
pwsh -NoProfile -File scripts/doctor.ps1 -Config "$pwd/.local/negative35.json" -Label reject-14175c4

# Release-/Evidenzprüfung im Kit (Exit 2 erwartet, 109 offene Nachweise)
cd 'D:\Projects\FoleyCutter\Foley_Sound_Studio_Starter_Kit_V3_2'
python3.12 -B agent/release_evidence.py --root ../foley-sound-studio --record ../foley-sound-studio/docs/release_evidence.json
```

## Hinweise und nächste Schritte
- Der `ELECTRON_RUN_AS_NODE=1`-Wert des Harness-Prozesses ist kein Produktfehler; ohne Rücknahme startet Electron als Node. Die gepinnte Node-Version 22.23.4 und die lokale `.venv` sind zu verwenden.
- 4 Kriterien bestanden, 5 blocked, 97 not_run. Die 109 offenen Pflichtbelege und die zurückgestellten T19/T46/T47 bleiben bestehen; es gibt keine Freigabe.
- Die bisherigen Belege unter den Suffixen `35`, `2a4cdb5`, `98d0766`, `6ebde74`, `7199e5d`, `40b60ed`, `0e718cc`, `48a017c`, `ae1a7ec`, `eee8df7`, `8470cf9`, `b2917a8`, `c84bfbf`, `d2d2a48`, `7855e69`, `dceafcc`, `d104e50`, `f1760fa`, `85da898` und `7db9fb4` bleiben unverändert; neue Belege tragen Suffix `14175c4` und den Laufzeit-Commit `14175c4…`.
- Weitere UI-Pfade wurden auf vorangehenden Laufzeitständen ohne Befund geprüft: ZIP-/verwalteter Export und Loop-Vorschlag ([Exportlog](evidence/ui-export-formats-40b60ed.txt), [Looplog](evidence/ui-loop-propose-40b60ed.txt)), Pfeiltasten-/Modal-/Vorschlagsproben ([Pfeilprobe](evidence/ui-arrow-source-0e718cc.txt), [Modalprobe](evidence/ui-modal-shortcut-48a017c.txt), [Vorschlagsprobe](evidence/ui-revision-probe-0e718cc.txt)), Escape-Probe ([Log](evidence/ui-escape-dialogs-d2d2a48.txt)), Stapel-Reopen-Probe ([Log](evidence/ui-batch-reopen-7855e69.txt)), Abbruch-Probe ([Log](evidence/ui-batch-cancel-retry-dceafcc.txt)), Ende-Probe ([Log](evidence/ui-space-after-end-d104e50.txt)), Sequenzproben ([Seiten](evidence/ui-sequence-pages-b2917a8.txt), [Gesamt](evidence/ui-sequence-allpages-b2917a8.txt), [Runden](evidence/ui-sequence-rounds-b2917a8.txt)).
- P0a bleibt offen: Lizenzinventar und Paketentscheidung sind nicht freigegeben. G0 bleibt ohne Hörtest, G1 ohne vollständige Crash-Matrix, G3/G2/G4 bleiben zurückgestellt.
- Der 201er-Export, die UI-Zusatzproben und die 30-Schritt-E2E-Abdeckung ersetzen keine vollständigen Abnahmetests der jeweiligen T-IDs.
- Das Paket wurde aus Laufzeit-Commit `14175c4…` gebaut; spätere Dokumentation und Evidenz sind nicht im Paket.
