# Foley Sound Studio – QA-Bericht (Stand 2026-12-16)

**Umgebung:** Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM. Kein Release, kein Gate bestanden, keine Abnahme.
**Laufzeit-Commit:** `b2917a81053f4f7d2ef7f3b40bf5316762d496cf`
**Paket:** `out/Studio-Windows-x64-20261216-041750/manifest.json`, SHA256 `00ab4c569b8e017f3941b1084ceeeaf18f4f1c21d32e06c05ecc608cdff7d513`; 5480 Dateien inkl. Manifest und Installer, 1169123892 Bytes ([package-b2917a8.txt](evidence/package-b2917a8.txt), [Paketinfo](evidence/package-b2917a8-info.json)).
**Privates Testziel:** `../Studio-Test-20261216-041750` ([install-b2917a8.txt](evidence/install-b2917a8.txt)). Die bestehenden Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.

## Ergebnisübersicht
- **4 bestandene Kriterien:** T01 (101 identische Kopien in verschachteltem Ordner, Reimport dedupliziert), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-b2917a8.txt](evidence/target-b2917a8.txt), [studio-b2917a8-verify.json](evidence/studio-b2917a8-verify.json), [wal-b2917a8.txt](evidence/wal-b2917a8.txt)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- **P0a:** `in_progress`; Inventory erneuert, Lizenz-/Paketprüfung aber weiter `approved false` ([inventory-b2917a8.txt](evidence/inventory-b2917a8.txt)); übrige Karten blocked durch das P0a-Gate. Kein Gate-Approval.
- **Release-Check (Kit):** Exit 2 erwartet; 109 offene Nachweise (99 Tests + 10 Zusatzprüfungen), zurückgestellt T19, T46, T47 ([release-check-b2917a8.json](evidence/release-check-b2917a8.json)).
- **Zurückgestellt vom Nutzer:** Hörtest, G2, nicht geprüftes ML-Modell.
- **Performance 100/500 Videos:** keine vollständige Gesamtmessung; der 500er-UI-Lauf misst Bedienung und Seitenwechsel, nicht Import/Stapel/Gesamtsystem ([scale500-b2917a8.txt](evidence/scale500-b2917a8.txt)).

## Behebung der Prüfbefunde
Die Befunde B01–B47 aus den vorangehenden Runden wurden bestätigt und behoben. In dieser Runde kam B48 hinzu: Die Spielliste von Sequenz/Endlos verwendete nur die aktuell gerenderte Seite. Bei je einer markierten Variante auf Seite 1 und Seite 2 spielte `Sequenz` nur eine Variante; außerdem wiederholte `Endlos` dauerhaft den einmaligen Snapshot und berechnete die Runde nicht neu. Behoben durch seitenübergreifendes Laden der Filterauswahl, Verwendung aller markierten nicht abgelehnten Varianten in stabiler Reihenfolge (sonst aller nicht abgelehnten der Filterauswahl), Beibehaltung des Starts bei der aktiven Variante und eine asynchrone Rundenquelle für Endlos. Abgelehnte oder entfernte Varianten werden in der nächsten Runde ausgelassen; bei leerer Liste stoppt die Wiedergabe. Die Bedienungsanleitung beschreibt beides. Die Proben belegen den korrigierten Umfang und die Runden-Neuberechnung ([Seitenprobe](evidence/ui-sequence-pages-b2917a8.txt), [Gesamtprobe](evidence/ui-sequence-allpages-b2917a8.txt), [Rundenprobe](evidence/ui-sequence-rounds-b2917a8.txt), [Startprobe](evidence/ui-sequence-start-b2917a8.txt)).

## Test- und Laufzeitprotokolle
- **Python gesamt:** 242 gesammelt, 238 bestanden, 4 übersprungen, Exit 0, 274,66 s ([full-b2917a8.txt](evidence/full-b2917a8.txt)); die 4 Skips sind POSIX-/Symlink-Portabilitätsfälle in `scripts/test_toolchain.py`.
- **Ziel-Suite:** 28 passed, Exit 0, 23,92 s ([target-b2917a8.txt](evidence/target-b2917a8.txt)).
- **SQLite-/WAL-Gate:** 19 passed, 50 deselected, Exit 0 ([wal-b2917a8.txt](evidence/wal-b2917a8.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests, Exit 0 ([desktop-b2917a8.txt](evidence/desktop-b2917a8.txt)).
- **Quell-E2E:** Exit 0; 23 Schritte, echte Wiedergabe, WAV-Export, 0 Renderer-Fehler; Wiedergabefortschritt 0 → 0,122294 s; Dauer 93,73 s ([e2e-source-b2917a8.txt](evidence/e2e-source-b2917a8.txt)). Enthält `modal-shortcut-guard`, `bulk-confirm-shortcut-guard`, `playback-revision-stop`, `playback-reject-stop`, `sequence-start-active` und `endless-round-recompute`.
- **Skalen-E2E:** Exit 0; 500 Quellen, 20 Seitenwechsel, p50 85 ms/p95 138 ms ([scale500-b2917a8.txt](evidence/scale500-b2917a8.txt)). Die Werte sind lokale Stichproben, kein 16-GB-Garantiewert.
- **Installierter E2E:** Exit 0; 23 Schritte, Wiedergabe 0 → 0,111083 s, 1 Export, 0 Page-Errors; Dauer 93,18 s ([installed-b2917a8.txt](evidence/installed-b2917a8.txt)).
- **Installierter Export:** `foley_engine verify --export` Exit 0, `status ok`, 1 Eintrag, keine Issues ([verify-b2917a8.txt](evidence/verify-b2917a8.txt)).
- **Doctor:** positive Installation Exit 0, `verified true`, `approved false`; Negativfall mit älterem Python Exit 2, `SQLITE_WAL_FIX_NOT_EVIDENCED (version=3.49.1)` ([studio-b2917a8-verify.json](evidence/studio-b2917a8-verify.json), [studio-b2917a8.txt](evidence/studio-b2917a8.txt), [reject-b2917a8-verify.json](evidence/reject-b2917a8-verify.json), [reject-b2917a8.txt](evidence/reject-b2917a8.txt)).
- **UI-Zusatzprobe 201 Kandidaten (Quell-App):** Deferred-Filter, Tastatur A/D/S mit Warnbestätigung, 201er-Bulk und Undo (201/201), Auftragstabelle über 202 Einträge, Markdown-Übernahme, manuelle Zuordnung, Namensvorschau über 201 Einträge mit Sperrstatus ([ui-review-requests-b2917a8.json](evidence/ui-review-requests-b2917a8.json), [Log](evidence/ui-review-requests-b2917a8.txt)).
- **Sequenzproben (Quell-App):** Zwei über Seiten markierte Varianten ergeben zwei Play-Aufrufe ([Log](evidence/ui-sequence-pages-b2917a8.txt)); ohne Markierungen werden alle 201 Varianten gespielt ([Log](evidence/ui-sequence-allpages-b2917a8.txt)); die aktive 0,5-s-Variante startet weiterhin ([Log](evidence/ui-sequence-start-b2917a8.txt)); Endlos stoppt nach Ablehnen der beiden markierten, nicht aktiven Varianten und bleibt bei 12 Play-Aufrufen stabil ([Log](evidence/ui-sequence-rounds-b2917a8.txt)).
- **Installierter 201-Varianten-Export:** Exit 0; Vorschau 86,67 s, Export 168,76 s, Erfolg „… 201 Datei(en) · verifiziert“, 201 WAVs rekursiv, 403 Dateien; auf Paket `20261216-041750` ([Bericht](evidence/ui-export201-installed-b2917a8.json)).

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

# Quell-E2E (Exit 0, Mehrquellen-Modus mit 23 Schritten)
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
$tag = '20261216-041750'
$paket = "out/Studio-Windows-x64-$tag"
$ziel = "D:\Projects\FoleyCutter\Studio-Test-$tag"
npm run renderer:build
.venv/Scripts/python -B scripts/inventory.py
.venv/Scripts/python -B scripts/package.py build --output $paket
$hash = (Get-FileHash "$paket/manifest.json" -Algorithm SHA256).Hash.ToLower()
pwsh -NoProfile -File "$paket/Install.ps1" -ManifestSha256 $hash -Destination $ziel

# Installierter E2E (Exit 0, 23 Schritte)
$env:FOLEY_E2E_INSTALLED = $ziel
$env:FOLEY_E2E_MULTI = '1'
& $node apps/desktop/tests/product.e2e.mjs
Remove-Item Env:FOLEY_E2E_INSTALLED,Env:FOLEY_E2E_MULTI -ErrorAction Ignore
```

```powershell
# Export-Verifikation mit der installierten Engine (Exit 0)
Push-Location 'D:\Projects\FoleyCutter\Studio-Test-20261216-041750\engine'
..\python.exe -B -m foley_engine verify --export 'D:\Projects\FoleyCutter\foley-sound-studio\.local\e2e-2026-12-16T03-18-53-702Z-b3f0853d\export\foley-export-20261216T031914Z-893403d7'
Pop-Location

# Doctor positive Installation (Exit 0, approved false)
pwsh -NoProfile -File scripts/doctor.ps1 -Config (Resolve-Path '../Studio-Test-20261216-041750/.local/tools.json').Path -Label studio-b2917a8 -NpmLock (Resolve-Path '../Studio-Test-20261216-041750/package-lock.json').Path

# Doctor Negativfall (Exit 2 erwartet)
pwsh -NoProfile -File scripts/doctor.ps1 -Config "$pwd/.local/negative35.json" -Label reject-b2917a8

# Release-/Evidenzprüfung im Kit (Exit 2 erwartet, 109 offene Nachweise)
cd 'D:\Projects\FoleyCutter\Foley_Sound_Studio_Starter_Kit_V3_2'
python3.12 -B agent/release_evidence.py --root ../foley-sound-studio --record ../foley-sound-studio/docs/release_evidence.json
```

## Hinweise und nächste Schritte
- Der `ELECTRON_RUN_AS_NODE=1`-Wert des Harness-Prozesses ist kein Produktfehler; ohne Rücknahme startet Electron als Node. Die gepinnte Node-Version 22.23.4 und die lokale `.venv` sind zu verwenden.
- 4 Kriterien bestanden, 5 blocked, 97 not_run. Die 109 offenen Pflichtbelege und die zurückgestellten T19/T46/T47 bleiben bestehen; es gibt keine Freigabe.
- Die bisherigen Belege unter den Suffixen `35`, `2a4cdb5`, `98d0766`, `6ebde74`, `7199e5d`, `40b60ed`, `0e718cc`, `48a017c`, `ae1a7ec`, `eee8df7` und `8470cf9` bleiben unverändert; neue Belege tragen Suffix `b2917a8` und den Laufzeit-Commit `b2917a8…`.
- Weitere UI-Pfade wurden auf vorangehenden Laufzeitständen ohne Befund geprüft: ZIP-/verwalteter Export und Loop-Vorschlag ([Exportlog](evidence/ui-export-formats-40b60ed.txt), [Looplog](evidence/ui-loop-propose-40b60ed.txt)), Pfeiltasten-/Modal-/Vorschlagsproben ([Pfeilprobe](evidence/ui-arrow-source-0e718cc.txt), [Modalprobe](evidence/ui-modal-shortcut-48a017c.txt), [Vorschlagsprobe](evidence/ui-revision-probe-0e718cc.txt)).
- P0a bleibt offen: Lizenzinventar und Paketentscheidung sind nicht freigegeben. G0 bleibt ohne Hörtest, G1 ohne vollständige Crash-Matrix, G3/G2/G4 bleiben zurückgestellt.
- Der 201er-Export, die UI-Zusatzproben und die 23-Schritt-E2E-Abdeckung ersetzen keine vollständigen Abnahmetests der jeweiligen T-IDs.
- Das Paket wurde vor dieser Dokumentationsänderung aus Laufzeit-Commit `b2917a8…` gebaut; spätere reine Dokumentations- und Evidenzänderungen sind nicht rückwirkend im Paket.
