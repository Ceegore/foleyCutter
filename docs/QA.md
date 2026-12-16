# Foley Sound Studio – QA-Bericht (Stand 2026-12-16)

**Umgebung:** Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM. Kein Release, kein Gate bestanden, keine Abnahme.
**Laufzeit-Commit:** `37cd937b5f284e52d66a0409e1e1071a23d00f7d`
**Paket:** `out/Studio-Windows-x64-20261216-131233/manifest.json`, SHA256 `c9940e8a39f35111673a3653c447b427fc6b9456b9970443bfd16cfa0bf827be`; 5480 Dateien inkl. Manifest und Installer, 1169126595 Bytes ([package-37cd937.txt](evidence/package-37cd937.txt), [Paketinfo](evidence/package-37cd937-info.json)).
**Privates Testziel:** `../Studio-Test-20261216-131233` ([install-37cd937.txt](evidence/install-37cd937.txt)). Die bestehenden Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.

## Ergebnisübersicht
- **4 bestandene Kriterien:** T01 (101 identische Kopien in verschachteltem Ordner, Reimport dedupliziert), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-37cd937.txt](evidence/target-37cd937.txt), [studio-37cd937-verify.json](evidence/studio-37cd937-verify.json), [wal-37cd937.txt](evidence/wal-37cd937.txt)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- **P0a:** `in_progress`; Inventory erneuert, Lizenz-/Paketprüfung aber weiter `approved false` ([inventory-37cd937.txt](evidence/inventory-37cd937.txt)); übrige Karten blocked durch das P0a-Gate. Kein Gate-Approval.
- **Release-Check (Kit):** Exit 2 erwartet; 109 offene Nachweise (99 Tests + 10 Zusatzprüfungen), zurückgestellt T19, T46, T47 ([release-check-37cd937.json](evidence/release-check-37cd937.json)).
- **Zurückgestellt vom Nutzer:** Hörtest, G2, nicht geprüftes ML-Modell.
- **Performance 500 Videos:** keine vollständige Gesamtmessung; der 500er-UI-Lauf misst Bedienung und Seitenwechsel, nicht Import/Stapel/Gesamtsystem ([scale500-37cd937.txt](evidence/scale500-37cd937.txt)).

## Behebung der Prüfbefunde
Die Befunde B01–B66 aus den vorangehenden Runden wurden bestätigt und behoben. In dieser Runde kam B67 hinzu: Die UI validierte ZIP-Namen schwächer als die Engine. `bad?.zip` ließ die Vorschau zu und scheiterte erst im Controller mit `BAD_ZIP_NAME` ([Bericht](evidence/ui-zip-name-probe-before-37cd937.json), [Log](evidence/ui-zip-name-probe-before-37cd937.txt)); verboten sind laut Engine zusätzlich `* ? " < > |`, ein führender Punkt und mehr als 251 Zeichen vor `.zip`. Behoben durch eine UI-Funktion, die diese Regeln spiegelt, plus sichtbaren Hinweis unter dem Feld und eine präzisere Anleitung. Die Nachprobe zeigt einen deaktivierten Vorschau-Button und den Hinweis „ZIP-Dateiname enthält verbotene Zeichen …“ ([Bericht](evidence/ui-zip-name-probe-after-37cd937.json), [Log](evidence/ui-zip-name-probe-after-37cd937.txt)).

Die in B49–B66 korrigierten Punkte bleiben gültig: Suche, Anleitung, Escape, Batch-Reopen/Retry, Batch-Pause/Fortsetzen, Wiedergabeende, Request-Vorschau-Invalidierungen, Seitenoffset, manuelle Ambiguitätsauflösung, Wellenform-Zoom, Sequenz/Endlos mit Markierungen, Space-Wiederholung, Loop-/Vorschlags-Invalidierungen, Projekt-Schließen-Fehlerbehandlung und Exportvorschau-Invalidierung nach Einstellungsänderungen.

## Test- und Laufzeitprotokolle
- **Python gesamt:** 244 gesammelt, 240 bestanden, 4 übersprungen, Exit 0, 486,61 s ([full-37cd937.txt](evidence/full-37cd937.txt)); die 4 Skips sind POSIX-/Symlink-Portabilitätsfälle in `scripts/test_toolchain.py`.
- **Ziel-Suite:** 28 passed, Exit 0, 59,42 s ([target-37cd937.txt](evidence/target-37cd937.txt)).
- **SQLite-/WAL-Gate:** 19 passed, 50 deselected, Exit 0 ([wal-37cd937.txt](evidence/wal-37cd937.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests, Exit 0 ([desktop-37cd937.txt](evidence/desktop-37cd937.txt)).
- **Quell-E2E:** Exit 0; 35 Schritte, echte Wiedergabe, WAV-Export, 0 Renderer-Fehler; Wiedergabefortschritt 0 → 0,125589 s; Dauer 126,86 s ([e2e-source-37cd937.txt](evidence/e2e-source-37cd937.txt)).
- **Skalen-E2E:** Exit 0; 500 Quellen, 20 Seitenwechsel, p50 131 ms/p95 224 ms ([scale500-37cd937.txt](evidence/scale500-37cd937.txt)).
- **Installierter E2E:** Exit 0; 35 Schritte, Wiedergabe 0 → 0,081785 s, 1 Export, 0 Page-Errors; Dauer 186,32 s ([installed-37cd937.txt](evidence/installed-37cd937.txt)).
- **Installierter Export:** `foley_engine verify --export` Exit 0, `status ok`, 1 Eintrag, keine Issues ([verify-37cd937.txt](evidence/verify-37cd937.txt)).
- **Doctor:** positive Installation Exit 0, `verified true`, `approved false`; Negativfall mit älterem Python Exit 2, `SQLITE_WAL_FIX_NOT_EVIDENCED (version=3.49.1)` ([studio-37cd937-verify.json](evidence/studio-37cd937-verify.json), [studio-37cd937.txt](evidence/studio-37cd937.txt), [reject-37cd937-verify.json](evidence/reject-37cd937-verify.json), [reject-37cd937.txt](evidence/reject-37cd937.txt)).
- **UI-Zusatzprobe 201 Kandidaten (Quell-App):** Deferred-Filter, Tastatur A/D/S mit Warnbestätigung, 201er-Bulk und Undo (201/201), Auftragstabelle über 202 Einträge, Markdown-Übernahme, manuelle Zuordnung, Namensvorschau über 201 Einträge mit Sperrstatus ([ui-review-requests-37cd937.json](evidence/ui-review-requests-37cd937.json), [Log](evidence/ui-review-requests-37cd937.txt)).
- **ZIP-Namensprobe (Quell-App):** Vor dem Fix `bad?.zip` mit aktivem Vorschau-Button und `BAD_ZIP_NAME` ([Bericht](evidence/ui-zip-name-probe-before-37cd937.json), [Log](evidence/ui-zip-name-probe-before-37cd937.txt), [Bild](evidence/ui-zip-name-probe-before-37cd937.png)); nach dem Fix Vorschau deaktiviert und Regelhinweis ([Bericht](evidence/ui-zip-name-probe-after-37cd937.json), [Log](evidence/ui-zip-name-probe-after-37cd937.txt), [Bild](evidence/ui-zip-name-probe-after-37cd937.png)).
- **Installierter 201-Varianten-Export:** Exit 0; Vorschau 278,64 s, Export 524,70 s (zusammen 803,34 s, unter der 15-Minuten-Grenze), Erfolg „… 201 Datei(en) · verifiziert“, 201 WAVs rekursiv, 403 Dateien; auf Paket `20261216-131233` ([Bericht](evidence/ui-export201-installed-37cd937.json)).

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
$tag = '20261216-131233'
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
Push-Location 'D:\Projects\FoleyCutter\Studio-Test-20261216-131233\engine'
..\python.exe -B -m foley_engine verify --export 'D:\Projects\FoleyCutter\foley-sound-studio\.local\e2e-2026-12-16T12-14-51-497Z-be074ad1\export\foley-export-20261216T121527Z-a1ca098a'
Pop-Location

# Doctor positive Installation (Exit 0, approved false)
pwsh -NoProfile -File scripts/doctor.ps1 -Config (Resolve-Path '../Studio-Test-20261216-131233/.local/tools.json').Path -Label studio-37cd937 -NpmLock (Resolve-Path '../Studio-Test-20261216-131233/package-lock.json').Path

# Doctor Negativfall (Exit 2 erwartet)
pwsh -NoProfile -File scripts/doctor.ps1 -Config "$pwd/.local/negative35.json" -Label reject-37cd937

# Release-/Evidenzprüfung im Kit (Exit 2 erwartet, 109 offene Nachweise)
cd 'D:\Projects\FoleyCutter\Foley_Sound_Studio_Starter_Kit_V3_2'
python3.12 -B agent/release_evidence.py --root ../foley-sound-studio --record ../foley-sound-studio/docs/release_evidence.json
```

## Hinweise und nächste Schritte
- Der `ELECTRON_RUN_AS_NODE=1`-Wert des Harness-Prozesses ist kein Produktfehler; ohne Rücknahme startet Electron als Node. Der Quell-E2E sollte nicht parallel zur vollen Python-Suite laufen; ein solcher Lauf blieb in der Vorrunde unter Last an einer Warnungs-Checkbox im Vorschlagsdialog hängen, die isolierten Läufe bestanden ([Fehllauf](evidence/e2e-source-parallel-load-33c2da1.txt), [isolierter Lauf](evidence/e2e-source-37cd937.txt)). Ursache nicht als Produktfehler bestätigt, weiter beobachten.
- 4 Kriterien bestanden, 5 blocked, 97 not_run. Die 109 offenen Pflichtbelege und die zurückgestellten T19/T46/T47 bleiben bestehen; es gibt keine Freigabe.
- Die bisherigen Belege unter den Suffixen `35`, `2a4cdb5`, `98d0766`, `6ebde74`, `7199e5d`, `40b60ed`, `0e718cc`, `48a017c`, `ae1a7ec`, `eee8df7`, `8470cf9`, `b2917a8`, `c84bfbf`, `d2d2a48`, `7855e69`, `dceafcc`, `d104e50`, `f1760fa`, `85da898`, `7db9fb4`, `14175c4`, `c55d000`, `4f90805`, `d5a1308`, `52cd8ab`, `1ddc539`, `9d08883` und `33c2da1` bleiben unverändert; neue Belege tragen Suffix `37cd937` und den Laufzeit-Commit `37cd937…`.
- Weitere UI-Pfade wurden auf vorangehenden Laufzeitständen ohne Befund geprüft: ZIP-/verwalteter Export und Loop-Vorschlag ([Exportlog](evidence/ui-export-formats-40b60ed.txt), [Looplog](evidence/ui-loop-propose-40b60ed.txt)), Pfeiltasten-/Modal-/Vorschlagsproben ([Pfeilprobe](evidence/ui-arrow-source-0e718cc.txt), [Modalprobe](evidence/ui-modal-shortcut-48a017c.txt), [Vorschlagsprobe](evidence/ui-revision-probe-0e718cc.txt)), Escape-Probe ([Log](evidence/ui-escape-dialogs-d2d2a48.txt)), Stapel-Reopen-Probe ([Log](evidence/ui-batch-reopen-7855e69.txt)), Abbruch-Probe ([Log](evidence/ui-batch-cancel-retry-dceafcc.txt)), Ende-Probe ([Log](evidence/ui-space-after-end-d104e50.txt)), Sequenzproben ([Seiten](evidence/ui-sequence-pages-b2917a8.txt), [Gesamt](evidence/ui-sequence-allpages-b2917a8.txt), [Runden](evidence/ui-sequence-rounds-b2917a8.txt)), Close-Failure-Probe ([Log](evidence/ui-close-failure-after-9d08883.txt)), Batch-Pause ([Bericht](evidence/ui-batch-pause-33c2da1.json)).
- P0a bleibt offen: Lizenzinventar und Paketentscheidung sind nicht freigegeben. G0 bleibt ohne Hörtest, G1 ohne vollständige Crash-Matrix, G3/G2/G4 bleiben zurückgestellt.
- **Offener Doku-/UI-Befund für die nächste Runde:** Nach einem Export-Absturz blockiert ein offener Delivery-Intent einen neuen Export an dasselbe Ziel mit `DELIVERY_PENDING` (belegt in `engine/tests/test_export.py::test_recovery_adopts_published_folder`). Die Anleitung empfiehlt derzeit dennoch, dasselbe Ziel erneut zu exportieren; eine UI-Recovery fehlt. Klarstellung und verständliche Fehlermeldung sind vorgemerkt.
- Der 201er-Export, die UI-Zusatzproben und die 35-Schritt-E2E-Abdeckung ersetzen keine vollständigen Abnahmetests der jeweiligen T-IDs.
- Das Paket wurde aus Laufzeit-Commit `37cd937…` gebaut; spätere Dokumentation und Evidenz sind nicht im Paket.
