# Foley Sound Studio – QA-Bericht (Stand 2026-12-16)

**Umgebung:** Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM. Kein Release, kein Gate bestanden, keine Abnahme.
**Laufzeit-Commit:** `c84bfbf22b41391d08d4636765d25e80b3587755`
**Paket:** `out/Studio-Windows-x64-20261216-044218/manifest.json`, SHA256 `a66f6f0d17624da01c2abc6e602ff71fcd182d2999a6f60d0f8aa80721341607`; 5480 Dateien inkl. Manifest und Installer, 1169124492 Bytes ([package-c84bfbf.txt](evidence/package-c84bfbf.txt), [Paketinfo](evidence/package-c84bfbf-info.json)).
**Privates Testziel:** `../Studio-Test-20261216-044218` ([install-c84bfbf.txt](evidence/install-c84bfbf.txt)). Die bestehenden Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.

## Ergebnisübersicht
- **4 bestandene Kriterien:** T01 (101 identische Kopien in verschachteltem Ordner, Reimport dedupliziert), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-c84bfbf.txt](evidence/target-c84bfbf.txt), [studio-c84bfbf-verify.json](evidence/studio-c84bfbf-verify.json), [wal-c84bfbf.txt](evidence/wal-c84bfbf.txt)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- **P0a:** `in_progress`; Inventory erneuert, Lizenz-/Paketprüfung aber weiter `approved false` ([inventory-c84bfbf.txt](evidence/inventory-c84bfbf.txt)); übrige Karten blocked durch das P0a-Gate. Kein Gate-Approval.
- **Release-Check (Kit):** Exit 2 erwartet; 109 offene Nachweise (99 Tests + 10 Zusatzprüfungen), zurückgestellt T19, T46, T47 ([release-check-c84bfbf.json](evidence/release-check-c84bfbf.json)).
- **Zurückgestellt vom Nutzer:** Hörtest, G2, nicht geprüftes ML-Modell.
- **Performance 100/500 Videos:** keine vollständige Gesamtmessung; der 500er-UI-Lauf misst Bedienung und Seitenwechsel, nicht Import/Stapel/Gesamtsystem ([scale500-c84bfbf.txt](evidence/scale500-c84bfbf.txt)).

## Behebung der Prüfbefunde
Die Befunde B01–B48 aus den vorangehenden Runden wurden bestätigt und behoben. In dieser Runde kamen drei Befunde hinzu:

- **B49 (Mittel) · Suche:** Anleitung und Suchfeld versprechen „Namen und Quellenangaben“. Die Engine durchsuchte nur den Artefaktpfad und verwendete für `_`/`%` eine Backslash-Maskierung ohne `ESCAPE`-Klausel. Dadurch fand `event_batch` 0 Treffer, obwohl `event_batch_aba303a4_v095.wav` existiert; Quellen wie `000.mkv` wurden gar nicht durchsucht. Behoben durch literale `INSTR`-Teilstringsuche auf Artefaktpfad, Quellen-Originalname und `source_alias.observed_basename`; Unterstriche und Prozentzeichen sind keine Wildcards mehr. Der neue Engine-Test prüft vollständige Namen, Präfixe mit Unterstrich und Quellensuche ([Log](evidence/search-test-c84bfbf.txt)). Der UI-E2E prüft zusätzlich die Suche nach `general_batch_`, nach Quellenname und Quellen-Alias (`search-name-and-source`).
- **B50 (Niedrig) · Anleitung Batchlimit:** Die Anleitung nannte 32 Quellen; UI (`MAX_CREATE`), Engine (`batch.create` prüft 500) und RPC-Vertrag erlauben 500. Die 32 waren Referenzlimiten. Die Anleitung nennt jetzt 500.
- **B51 (Niedrig) · Anleitung Verwerfen:** Die Anleitung sagte, „Verwerfen“ lösche den Vorschlag. Engine und UI setzen ihn auf `dismissed` und zeigen ihn weiter als verworfenen Eintrag; die bisherige Fassung bleibt unberührt. Die Anleitung beschreibt das jetzt korrekt.

## Test- und Laufzeitprotokolle
- **Python gesamt:** 243 gesammelt, 239 bestanden, 4 übersprungen, Exit 0, 274,86 s ([full-c84bfbf.txt](evidence/full-c84bfbf.txt)); die 4 Skips sind POSIX-/Symlink-Portabilitätsfälle in `scripts/test_toolchain.py`.
- **Ziel-Suite:** 28 passed, Exit 0, 25,42 s ([target-c84bfbf.txt](evidence/target-c84bfbf.txt)).
- **SQLite-/WAL-Gate:** 19 passed, 50 deselected, Exit 0 ([wal-c84bfbf.txt](evidence/wal-c84bfbf.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests, Exit 0 ([desktop-c84bfbf.txt](evidence/desktop-c84bfbf.txt)).
- **Quell-E2E:** Exit 0; 24 Schritte, echte Wiedergabe, WAV-Export, 0 Renderer-Fehler; Wiedergabefortschritt 0 → 0,129238 s; Dauer 93,03 s ([e2e-source-c84bfbf.txt](evidence/e2e-source-c84bfbf.txt)). Enthält `modal-shortcut-guard`, `bulk-confirm-shortcut-guard`, `playback-revision-stop`, `playback-reject-stop`, `sequence-start-active`, `endless-round-recompute` und `search-name-and-source`.
- **Skalen-E2E:** Exit 0; 500 Quellen, 20 Seitenwechsel, p50 70 ms/p95 100 ms ([scale500-c84bfbf.txt](evidence/scale500-c84bfbf.txt)). Die Werte sind lokale Stichproben, kein 16-GB-Garantiewert.
- **Installierter E2E:** Exit 0; 24 Schritte, Wiedergabe 0 → 0,129889 s, 1 Export, 0 Page-Errors; Dauer 92,28 s ([installed-c84bfbf.txt](evidence/installed-c84bfbf.txt)).
- **Installierter Export:** `foley_engine verify --export` Exit 0, `status ok`, 1 Eintrag, keine Issues ([verify-c84bfbf.txt](evidence/verify-c84bfbf.txt)).
- **Doctor:** positive Installation Exit 0, `verified true`, `approved false`; Negativfall mit älterem Python Exit 2, `SQLITE_WAL_FIX_NOT_EVIDENCED (version=3.49.1)` ([studio-c84bfbf-verify.json](evidence/studio-c84bfbf-verify.json), [studio-c84bfbf.txt](evidence/studio-c84bfbf.txt), [reject-c84bfbf-verify.json](evidence/reject-c84bfbf-verify.json), [reject-c84bfbf.txt](evidence/reject-c84bfbf.txt)).
- **UI-Zusatzprobe 201 Kandidaten (Quell-App):** Deferred-Filter, Tastatur A/D/S mit Warnbestätigung, 201er-Bulk und Undo (201/201), Auftragstabelle über 202 Einträge, Markdown-Übernahme, manuelle Zuordnung, Namensvorschau über 201 Einträge mit Sperrstatus ([ui-review-requests-c84bfbf.json](evidence/ui-review-requests-c84bfbf.json), [Log](evidence/ui-review-requests-c84bfbf.txt)).
- **Installierter 201-Varianten-Export:** Exit 0; Vorschau 83,80 s, Export 161,58 s, Erfolg „… 201 Datei(en) · verifiziert“, 201 WAVs rekursiv, 403 Dateien; auf Paket `20261216-044218` ([Bericht](evidence/ui-export201-installed-c84bfbf.json)).

## Reproduktion

```powershell
# Im Produkt-Repo D:\Projects\FoleyCutter\foley-sound-studio
# Wichtig: Der Harness-Prozess darf ELECTRON_RUN_AS_NODE nicht gesetzt lassen.
Remove-Item Env:ELECTRON_RUN_AS_NODE -ErrorAction Ignore
$node = 'C:\Users\user\AppData\Roaming\fnm\node-versions\v22.23.4\installation\node.exe'

# Python gesamt (Exit 0)
$env:PYTHONPATH="$pwd/engine"; $env:PYTHONUTF8='1'
.venv/Scripts/python -B -m pytest -p no:cacheprovider -o addopts="" -q --tb=short engine/tests scripts/test_toolchain.py scripts/test_win_metrics.py

# Neuer Suchtest (Exit 0)
.venv/Scripts/python -B -m pytest -p no:cacheprovider -o addopts="" -q --tb=short engine/tests/test_vertical.py -k 'search_by_name_and_source'

# Ziel-Suite (Exit 0, 28 passed)
.venv/Scripts/python -B -m pytest -p no:cacheprovider -o addopts="" -q --tb=short engine/tests/test_scale.py engine/tests/test_pcm.py engine/tests/test_formats.py

# SQLite-/WAL-Gate (Exit 0, 19 passed, 50 deselected)
.venv/Scripts/python -B -m pytest -p no:cacheprovider -o addopts="" -q --tb=short engine/tests/test_store.py scripts/test_toolchain.py -k 'sqlite or wal'

# Desktop (Typprüfung, Renderer-Build, 32 Node-Tests, Exit 0)
$env:Path = "$(Split-Path $node);$env:Path"
pwsh -NoProfile -File scripts/test.ps1 -Suite desktop

# Quell-E2E (Exit 0, Mehrquellen-Modus mit 24 Schritten)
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
$tag = '20261216-044218'
$paket = "out/Studio-Windows-x64-$tag"
$ziel = "D:\Projects\FoleyCutter\Studio-Test-$tag"
npm run renderer:build
.venv/Scripts/python -B scripts/inventory.py
.venv/Scripts/python -B scripts/package.py build --output $paket
$hash = (Get-FileHash "$paket/manifest.json" -Algorithm SHA256).Hash.ToLower()
pwsh -NoProfile -File "$paket/Install.ps1" -ManifestSha256 $hash -Destination $ziel

# Installierter E2E (Exit 0, 24 Schritte)
$env:FOLEY_E2E_INSTALLED = $ziel
$env:FOLEY_E2E_MULTI = '1'
& $node apps/desktop/tests/product.e2e.mjs
Remove-Item Env:FOLEY_E2E_INSTALLED,Env:FOLEY_E2E_MULTI -ErrorAction Ignore
```

```powershell
# Export-Verifikation mit der installierten Engine (Exit 0)
Push-Location 'D:\Projects\FoleyCutter\Studio-Test-20261216-044218\engine'
..\python.exe -B -m foley_engine verify --export 'D:\Projects\FoleyCutter\foley-sound-studio\.local\e2e-2026-12-16T03-43-24-423Z-00b53246\export\foley-export-20261216T034345Z-2ad2d499'
Pop-Location

# Doctor positive Installation (Exit 0, approved false)
pwsh -NoProfile -File scripts/doctor.ps1 -Config (Resolve-Path '../Studio-Test-20261216-044218/.local/tools.json').Path -Label studio-c84bfbf -NpmLock (Resolve-Path '../Studio-Test-20261216-044218/package-lock.json').Path

# Doctor Negativfall (Exit 2 erwartet)
pwsh -NoProfile -File scripts/doctor.ps1 -Config "$pwd/.local/negative35.json" -Label reject-c84bfbf

# Release-/Evidenzprüfung im Kit (Exit 2 erwartet, 109 offene Nachweise)
cd 'D:\Projects\FoleyCutter\Foley_Sound_Studio_Starter_Kit_V3_2'
python3.12 -B agent/release_evidence.py --root ../foley-sound-studio --record ../foley-sound-studio/docs/release_evidence.json
```

## Hinweise und nächste Schritte
- Der `ELECTRON_RUN_AS_NODE=1`-Wert des Harness-Prozesses ist kein Produktfehler; ohne Rücknahme startet Electron als Node. Die gepinnte Node-Version 22.23.4 und die lokale `.venv` sind zu verwenden.
- 4 Kriterien bestanden, 5 blocked, 97 not_run. Die 109 offenen Pflichtbelege und die zurückgestellten T19/T46/T47 bleiben bestehen; es gibt keine Freigabe.
- Die bisherigen Belege unter den Suffixen `35`, `2a4cdb5`, `98d0766`, `6ebde74`, `7199e5d`, `40b60ed`, `0e718cc`, `48a017c`, `ae1a7ec`, `eee8df7`, `8470cf9` und `b2917a8` bleiben unverändert; neue Belege tragen Suffix `c84bfbf` und den Laufzeit-Commit `c84bfbf…`.
- Weitere UI-Pfade wurden auf vorangehenden Laufzeitständen ohne Befund geprüft: ZIP-/verwalteter Export und Loop-Vorschlag ([Exportlog](evidence/ui-export-formats-40b60ed.txt), [Looplog](evidence/ui-loop-propose-40b60ed.txt)), Pfeiltasten-/Modal-/Vorschlagsproben ([Pfeilprobe](evidence/ui-arrow-source-0e718cc.txt), [Modalprobe](evidence/ui-modal-shortcut-48a017c.txt), [Vorschlagsprobe](evidence/ui-revision-probe-0e718cc.txt)) sowie die Sequenzproben ([Seiten](evidence/ui-sequence-pages-b2917a8.txt), [Gesamt](evidence/ui-sequence-allpages-b2917a8.txt), [Runden](evidence/ui-sequence-rounds-b2917a8.txt)).
- P0a bleibt offen: Lizenzinventar und Paketentscheidung sind nicht freigegeben. G0 bleibt ohne Hörtest, G1 ohne vollständige Crash-Matrix, G3/G2/G4 bleiben zurückgestellt.
- Der 201er-Export, die UI-Zusatzproben und die 24-Schritt-E2E-Abdeckung ersetzen keine vollständigen Abnahmetests der jeweiligen T-IDs.
- Das Paket wurde vor dieser Dokumentationsänderung aus Laufzeit-Commit `c84bfbf…` gebaut; spätere reine Dokumentations- und Evidenzänderungen sind nicht rückwirkend im Paket.
