# Foley Sound Studio – QA-Bericht (Stand 2026-12-16)

**Umgebung:** Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM. Kein Release, kein Gate bestanden, keine Abnahme.
**Laufzeit-Commit:** `02eb2dfac85825df3b63f5c3808ed2a0183f5d2d`
**Paket:** `out/Studio-Windows-x64-20261216-151535/manifest.json`, SHA256 `cc88f387eaea62ca9fd0fec820c360ebb5c7d8549347105f19490846d4bf970e`; 5480 Dateien inkl. Manifest und Installer, 1169129653 Bytes ([package-02eb2df.txt](evidence/package-02eb2df.txt), [Paketinfo](evidence/package-02eb2df-info.json)).
**Privates Testziel:** `../Studio-Test-20261216-151535` ([install-02eb2df.txt](evidence/install-02eb2df.txt)). Die bestehenden Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.

## Ergebnisübersicht
- **4 bestandene Kriterien:** T01 (101 identische Kopien in verschachteltem Ordner, Reimport dedupliziert), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-02eb2df.txt](evidence/target-02eb2df.txt), [studio-02eb2df-verify.json](evidence/studio-02eb2df-verify.json), [wal-02eb2df.txt](evidence/wal-02eb2df.txt)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- **P0a:** `in_progress`; Inventory erneuert, Lizenz-/Paketprüfung aber weiter `approved false` ([inventory-02eb2df.txt](evidence/inventory-02eb2df.txt)); übrige Karten blocked durch das P0a-Gate. Kein Gate-Approval.
- **Release-Check (Kit):** Exit 2 erwartet; 109 offene Nachweise (99 Tests + 10 Zusatzprüfungen), zurückgestellt T19, T46, T47 ([release-check-02eb2df.json](evidence/release-check-02eb2df.json)).
- **Zurückgestellt vom Nutzer:** Hörtest, G2, nicht geprüftes ML-Modell.
- **Performance 500 Videos:** keine vollständige Gesamtmessung; der 500er-UI-Lauf misst Bedienung und Seitenwechsel, nicht Import/Stapel/Gesamtsystem ([scale500-02eb2df.txt](evidence/scale500-02eb2df.txt)).

## Behebung der Prüfbefunde
Die Befunde B01–B68 aus den vorangehenden Runden wurden bestätigt und behoben.

**B69 (Mittel) in dieser Runde behoben: Voll-Export mit vorhandener Baseline.** Die Engine klassifizierte auch im Modus **Voll** gegen die Baseline. Nach einem ersten Export ergab die erneute Vorschau `unchanged`; der Start endete mit `NOTHING_TO_EXPORT`, und auch bei gemischten Änderungen wären unveränderte Varianten im neuen Lauf-/ZIP-Ordner nicht enthalten gewesen. Das widersprach dem Masterplan §12.0a/§12.4, der einen bewusst angeforderten vollständigen Export ausdrücklich erlaubt. Der Befund wurde in der Vorrunde nach einer B68-Recovery beobachtet ([Fehlerbericht](evidence/ui-export-full-after-recovery-open-3e98422.json), [Screenshot](evidence/ui-export-full-after-recovery-open-3e98422.png)).

Behoben in `delivery.preview`: Bei `mode=full` werden Ordner und ZIP unabhängig von der Baseline klassifiziert; alle gültigen ausgewählten Varianten sind „new“ und landen im vollständigen neuen Lauf. Managed behält sein sicheres Verhalten und meldet bei unverändertem Bestand auch im Vollmodus erfolgreich `no_changes`. Die Anleitung erklärt den Unterschied zwischen Voll und Delta. Drei Engine-Tests wurden ergänzt: `test_full_export_after_baseline_is_complete` und `test_full_zip_after_baseline_is_complete` in `engine/tests/test_export.py` sowie `test_full_without_changes_is_allowed` in `engine/tests/test_export_managed.py`. Die Export-Suite besteht mit 20/20 in 68,49 s ([Log](evidence/export-tests-02eb2df.txt)). Die UI-Recovery-Proben mit erneutem **Voll-Export** bestehen für Abschluss ([Bericht](evidence/ui-export-recovery-finish-full-02eb2df.json), [Log](evidence/ui-export-recovery-finish-full-02eb2df.txt)) und Zurückrollen ([Bericht](evidence/ui-export-recovery-rollback-full-02eb2df.json), [Log](evidence/ui-export-recovery-rollback-full-02eb2df.txt)).

**B68 (Mittel, Vorrunde):** Nach einem unterbrochenen Export blockierte `DELIVERY_PENDING` das Ziel; der Dialog zeigte nur den Code. Er bietet jetzt **Unterbrochenen Export abschließen** und **Unterbrochenen Export zurückrollen** an und verlangt danach eine neue Vorschau. Die Anleitung (Abschnitte 10 und 14) wurde korrigiert. Die Proben dieser Runde bestätigen die Aktionen mit anschließendem Voll-Export. Der Managed-Pfad ist über Ziel- und Arbeitsverzeichnis-Token verdrahtet, aber nicht mit einem Crash-Fixture end-to-end ausgeführt.

Die in B49–B67 korrigierten Punkte bleiben gültig: Suche, Anleitung, Escape, Batch-Reopen/Retry, Batch-Pause/Fortsetzen, Wiedergabeende, Request-Vorschau-Invalidierungen, Seitenoffset, manuelle Ambiguitätsauflösung, Wellenform-Zoom, Sequenz/Endlos mit Markierungen, Space-Wiederholung, Loop-/Vorschlags-Invalidierungen, Projekt-Schließen-Fehlerbehandlung, Exportvorschau-Invalidierung und ZIP-Namensvalidierung.

## Test- und Laufzeitprotokolle
- **Python gesamt:** 247 gesammelt, 243 bestanden, 4 übersprungen, Exit 0, 446,68 s ([full-02eb2df.txt](evidence/full-02eb2df.txt)); die 4 Skips sind POSIX-/Symlink-Portabilitätsfälle in `scripts/test_toolchain.py`.
- **Ziel-Suite:** 28 passed, Exit 0, 39,20 s ([target-02eb2df.txt](evidence/target-02eb2df.txt)).
- **SQLite-/WAL-Gate:** 19 passed, 50 deselected, Exit 0 ([wal-02eb2df.txt](evidence/wal-02eb2df.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests, Exit 0 ([desktop-02eb2df.txt](evidence/desktop-02eb2df.txt)).
- **Quell-E2E:** Exit 0; 35 Schritte, echte Wiedergabe, WAV-Export, 0 Renderer-Fehler; Wiedergabefortschritt 0 → 0,140213 s; Dauer 119,71 s ([e2e-source-02eb2df.txt](evidence/e2e-source-02eb2df.txt)).
- **Skalen-E2E:** Exit 0; 500 Quellen, 20 Seitenwechsel, p50 114 ms/p95 196 ms ([scale500-02eb2df.txt](evidence/scale500-02eb2df.txt)).
- **Installierter E2E:** Exit 0; 35 Schritte, Wiedergabe 0 → 0,146794 s, 1 Export, 0 Page-Errors; Dauer 126,47 s ([installed-02eb2df.txt](evidence/installed-02eb2df.txt)).
- **Installierter Export:** `foley_engine verify --export` Exit 0, `status ok`, 1 Eintrag, keine Issues ([verify-02eb2df.txt](evidence/verify-02eb2df.txt)).
- **Doctor:** positive Installation Exit 0, `verified true`, `approved false`; Negativfall mit älterem Python Exit 2, `SQLITE_WAL_FIX_NOT_EVIDENCED (version=3.49.1)` ([studio-02eb2df-verify.json](evidence/studio-02eb2df-verify.json), [studio-02eb2df.txt](evidence/studio-02eb2df.txt), [reject-02eb2df-verify.json](evidence/reject-02eb2df-verify.json), [reject-02eb2df.txt](evidence/reject-02eb2df.txt)).
- **UI-Zusatzprobe 201 Kandidaten (Quell-App):** Deferred-Filter, Tastatur A/D/S mit Warnbestätigung, 201er-Bulk und Undo (201/201), Auftragstabelle über 202 Einträge, Markdown-Übernahme, manuelle Zuordnung, Namensvorschau über 201 Einträge mit Sperrstatus ([ui-review-requests-02eb2df.json](evidence/ui-review-requests-02eb2df.json), [Log](evidence/ui-review-requests-02eb2df.txt)).
- **Recovery-Proben (Quell-App, Fixture mit einem akzeptierten Kandidaten):** `DELIVERY_PENDING`, danach Abschluss/Zurückrollen und erfolgreicher **Voll-Export** auf dasselbe Ziel ([Abschluss](evidence/ui-export-recovery-finish-full-02eb2df.json), [Zurückrollen](evidence/ui-export-recovery-rollback-full-02eb2df.json)).
- **Installierter 201-Varianten-Export:** Exit 0; Vorschau 145,85 s, Export 269,35 s, Erfolg „… 201 Datei(en) · verifiziert“, 201 WAVs rekursiv, 403 Dateien; auf Paket `20261216-151535` ([Bericht](evidence/ui-export201-installed-02eb2df.json)).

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
$tag = '20261216-151535'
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
Push-Location 'D:\Projects\FoleyCutter\Studio-Test-20261216-151535\engine'
..\python.exe -B -m foley_engine verify --export 'D:\Projects\FoleyCutter\foley-sound-studio\.local\e2e-2026-12-16T14-18-13-776Z-4a68f5ae\export\foley-export-20261216T141846Z-f91b6800'
Pop-Location

# Doctor positive Installation (Exit 0, approved false)
pwsh -NoProfile -File scripts/doctor.ps1 -Config (Resolve-Path '../Studio-Test-20261216-151535/.local/tools.json').Path -Label studio-02eb2df -NpmLock (Resolve-Path '../Studio-Test-20261216-151535/package-lock.json').Path

# Doctor Negativfall (Exit 2 erwartet)
pwsh -NoProfile -File scripts/doctor.ps1 -Config "$pwd/.local/negative35.json" -Label reject-02eb2df

# Release-/Evidenzprüfung im Kit (Exit 2 erwartet, 109 offene Nachweise)
cd 'D:\Projects\FoleyCutter\Foley_Sound_Studio_Starter_Kit_V3_2'
python3.12 -B agent/release_evidence.py --root ../foley-sound-studio --record ../foley-sound-studio/docs/release_evidence.json
```

## Hinweise und nächste Schritte
- Der `ELECTRON_RUN_AS_NODE=1`-Wert des Harness-Prozesses ist kein Produktfehler; ohne Rücknahme startet Electron als Node. Der Quell-E2E sollte nicht parallel zur vollen Python-Suite laufen; ein solcher Lauf blieb in einer Vorrunde unter Last an einer Warnungs-Checkbox hängen, die isolierten Läufe bestanden. Ursache nicht als Produktfehler bestätigt.
- 4 Kriterien bestanden, 5 blocked, 97 not_run. Die 109 offenen Pflichtbelege und die zurückgestellten T19/T46/T47 bleiben bestehen; es gibt keine Freigabe.
- Die bisherigen Belege unter den Suffixen `35`, `2a4cdb5`, `98d0766`, `6ebde74`, `7199e5d`, `40b60ed`, `0e718cc`, `48a017c`, `ae1a7ec`, `eee8df7`, `8470cf9`, `b2917a8`, `c84bfbf`, `d2d2a48`, `7855e69`, `dceafcc`, `d104e50`, `f1760fa`, `85da898`, `7db9fb4`, `14175c4`, `c55d000`, `4f90805`, `d5a1308`, `52cd8ab`, `1ddc539`, `9d08883`, `33c2da1`, `37cd937` und `3e98422` bleiben unverändert; neue Belege tragen Suffix `02eb2df` und den Laufzeit-Commit `02eb2df…`.
- Weitere UI-Pfade wurden auf vorangehenden Laufzeitständen ohne Befund geprüft: ZIP-/verwalteter Export und Loop-Vorschlag ([Exportlog](evidence/ui-export-formats-40b60ed.txt), [Looplog](evidence/ui-loop-propose-40b60ed.txt)), Pfeiltasten-/Modal-/Vorschlagsproben ([Pfeilprobe](evidence/ui-arrow-source-0e718cc.txt), [Modalprobe](evidence/ui-modal-shortcut-48a017c.txt), [Vorschlagsprobe](evidence/ui-revision-probe-0e718cc.txt)), Escape-Probe ([Log](evidence/ui-escape-dialogs-d2d2a48.txt)), Stapel-Reopen-Probe ([Log](evidence/ui-batch-reopen-7855e69.txt)), Abbruch-Probe ([Log](evidence/ui-batch-cancel-retry-dceafcc.txt)), Ende-Probe ([Log](evidence/ui-space-after-end-d104e50.txt)), Sequenzproben ([Seiten](evidence/ui-sequence-pages-b2917a8.txt), [Gesamt](evidence/ui-sequence-allpages-b2917a8.txt), [Runden](evidence/ui-sequence-rounds-b2917a8.txt)), Close-Failure-Probe ([Log](evidence/ui-close-failure-after-9d08883.txt)), Batch-Pause ([Bericht](evidence/ui-batch-pause-33c2da1.json)), B68-Recovery mit Delta ([Abschluss](evidence/ui-export-recovery-finish-3e98422.json), [Zurückrollen](evidence/ui-export-recovery-rollback-3e98422.json)).
- P0a bleibt offen: Lizenzinventar und Paketentscheidung sind nicht freigegeben. G0 bleibt ohne Hörtest, G1 ohne vollständige Crash-Matrix, G3/G2/G4 bleiben zurückgestellt.
- Die Managed-Recovery ist im Dialog verdrahtet, aber nicht mit einem Crash-Fixture ausgeführt.
- Der 201er-Export, die UI-Zusatzproben und die 35-Schritt-E2E-Abdeckung ersetzen keine vollständigen Abnahmetests der jeweiligen T-IDs.
- Das Paket wurde aus Laufzeit-Commit `02eb2df…` gebaut; spätere Dokumentation und Evidenz sind nicht im Paket.
