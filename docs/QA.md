# Foley Sound Studio – QA-Bericht (Stand 2026-12-16)

**Umgebung:** Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM. Kein Release, kein Gate bestanden, keine Abnahme.
**Laufzeit-Commit:** `6ebde742bdbb2b677fa3a333d6f28c6ff44a012e`
**Paket:** `out/Studio-Windows-x64-20261216-003111/manifest.json`, SHA256 `231f5fefa5c46342da53eeed862fbeee245e5e3ad8813a39549814ff485ee437`; 5480 Dateien inkl. Manifest und Installer, 1169122438 Bytes ([package-6ebde74.txt](evidence/package-6ebde74.txt), [Paketinfo](evidence/package-6ebde74-info.json)).
**Privates Testziel:** `../Studio-Test-20261216-003111` ([install-6ebde74.txt](evidence/install-6ebde74.txt)). Die bestehenden Installationen `../Foley Sound Studio` (Build r2), `../Studio-Test-20261215-221717` und `../Studio-Test-20261215-234820` bleiben unverändert.

## Ergebnisübersicht
- **4 bestandene Kriterien:** T01 (101 identische Kopien in verschachteltem Ordner, Reimport dedupliziert), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-6ebde74.txt](evidence/target-6ebde74.txt), [studio-6ebde74-verify.json](evidence/studio-6ebde74-verify.json), [wal-6ebde74.txt](evidence/wal-6ebde74.txt)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- **P0a:** `in_progress`; Inventory erneuert, Lizenz-/Paketprüfung aber weiter `approved false` ([inventory-6ebde74.txt](evidence/inventory-6ebde74.txt)); übrige Karten blocked durch das P0a-Gate. Kein Gate-Approval.
- **Release-Check (Kit):** Exit 2 erwartet; 109 offene Nachweise (99 Tests + 10 Zusatzprüfungen), zurückgestellt T19, T46, T47 ([release-check-6ebde74.json](evidence/release-check-6ebde74.json)).
- **Zurückgestellt vom Nutzer:** Hörtest, G2, nicht geprüftes ML-Modell.
- **Performance 100/500 Videos:** keine vollständige Gesamtmessung; der 500er-UI-Lauf misst Bedienung und Seitenwechsel, nicht Import/Stapel/Gesamtsystem ([scale500-6ebde74.txt](evidence/scale500-6ebde74.txt)).

## Behebung der Prüfbefunde
Die Prüfbefunde B01–B33 aus den vorangehenden Runden wurden bestätigt und behoben. In dieser Runde kamen B34–B39 hinzu: Quellenwechsel mit leerem Kandidaten-Store, fehlende Quellenbindung der Variantenauswahl (falsche Zuordnung im Vorschlagsdialog), Auswahlverlust bei der Vorschlagsübernahme, doppelter Variantensuffix bei Revisionen bestehender Varianten, nicht wiederhergestellter Editorbereich beim Entwurfsladen und ein irreführender „Nur übernehmen“-Hinweis. Einzelheiten und Testprotokolle stehen im [Projektstand](../../PROJEKTSTAND.md).

## Test- und Laufzeitprotokolle
- **Python gesamt:** 242 gesammelt, 238 bestanden, 4 übersprungen, Exit 0, 303,88 s ([full-6ebde74.txt](evidence/full-6ebde74.txt)); die 4 Skips sind POSIX-/Symlink-Portabilitätsfälle in `scripts/test_toolchain.py`.
- **Ziel-Suite:** 28 passed, Exit 0, 26,62 s ([target-6ebde74.txt](evidence/target-6ebde74.txt)).
- **SQLite-/WAL-Gate:** 19 passed, 50 deselected, Exit 0 ([wal-6ebde74.txt](evidence/wal-6ebde74.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests, Exit 0 ([desktop-6ebde74.txt](evidence/desktop-6ebde74.txt)).
- **Quell-E2E:** Exit 0; 14 Schritte, echte Wiedergabe, WAV-Export, 0 Renderer-Fehler; Wiedergabefortschritt 0 → 0,078248 s ([e2e-source-6ebde74.txt](evidence/e2e-source-6ebde74.txt)).
- **Skalen-E2E:** Exit 0; 500 Quellen, 20 Seitenwechsel, p50 73 ms/p95 105 ms ([scale500-6ebde74.txt](evidence/scale500-6ebde74.txt)). Die Werte sind lokale Stichproben, kein 16-GB-Garantiewert.
- **Installierter E2E:** Exit 0; 14 Schritte, Wiedergabe 0 → 0,119321 s, 1 Export, 0 Page-Errors ([installed-6ebde74.txt](evidence/installed-6ebde74.txt)).
- **Installierter Export:** `foley_engine verify --export` Exit 0, `status ok`, 1 Eintrag, keine Issues ([verify-6ebde74.txt](evidence/verify-6ebde74.txt)).
- **Doctor:** positive Installation Exit 0, `verified true`, `approved false`; Negativfall mit älterem Python Exit 2, `SQLITE_WAL_FIX_NOT_EVIDENCED (version=3.49.1)` ([studio-6ebde74-verify.json](evidence/studio-6ebde74-verify.json), [studio-6ebde74.txt](evidence/studio-6ebde74.txt), [reject-6ebde74-verify.json](evidence/reject-6ebde74-verify.json), [reject-6ebde74.txt](evidence/reject-6ebde74.txt)).
- **UI-Zusatzproben (Quell-App, 201 echte Kandidaten):** Deferred-Filter, Tastatur A/D/S mit Warnbestätigung, 201er-Bulk und Undo (201/201), Auftragstabelle über 202 Einträge, Markdown-Übernahme, manuelle Zuordnung, Namensvorschau über 201 Einträge mit Sperrstatus; Quellenwechsel mit erhaltenem Kandidatenbestand; Vorschlagsübernahme mit Warnbestätigung, erhaltenem Namen und erhaltener Auswahl; Entwurf speichern, Auswahl ändern und per „Laden“ wiederherstellen ([ui-review-requests-6ebde74.json](evidence/ui-review-requests-6ebde74.json), [ui-source-switch-6ebde74.txt](evidence/ui-source-switch-6ebde74.txt), [ui-proposal-adopt-6ebde74.txt](evidence/ui-proposal-adopt-6ebde74.txt), [ui-draft-restore-6ebde74.txt](evidence/ui-draft-restore-6ebde74.txt)).
- **Installierter 201-Varianten-Export:** Exit 0; Vorschau 91,82 s, Export 176,94 s (beide Läufe damit, der Export deutlich über der alten 120-s-Grenze), 201 WAVs rekursiv, 403 Dateien; auf Paket `20261216-003111` ([Bericht](evidence/ui-export201-installed-6ebde74.json)).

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

# Quell-E2E (Exit 0, Mehrquellen-Modus mit 14 Schritten)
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
$tag = '20261216-003111'
$paket = "out/Studio-Windows-x64-$tag"
$ziel = "D:\Projects\FoleyCutter\Studio-Test-$tag"
npm run renderer:build
.venv/Scripts/python -B scripts/inventory.py
.venv/Scripts/python -B scripts/package.py build --output $paket
$hash = (Get-FileHash "$paket/manifest.json" -Algorithm SHA256).Hash.ToLower()
pwsh -NoProfile -File "$paket/Install.ps1" -ManifestSha256 $hash -Destination $ziel

# Installierter E2E (Exit 0, 14 Schritte)
$env:FOLEY_E2E_INSTALLED = $ziel
$env:FOLEY_E2E_MULTI = '1'
& $node apps/desktop/tests/product.e2e.mjs
Remove-Item Env:FOLEY_E2E_INSTALLED,Env:FOLEY_E2E_MULTI -ErrorAction Ignore
```

```powershell
# Export-Verifikation mit der installierten Engine (Exit 0)
Push-Location 'D:\Projects\FoleyCutter\Studio-Test-20261216-003111\engine'
..\python.exe -B -m foley_engine verify --export 'D:\Projects\FoleyCutter\foley-sound-studio\.local\e2e-2026-12-15T23-32-16-107Z-1e99f669\export\foley-export-20261215T233237Z-ec4bf342'
Pop-Location

# Doctor positive Installation (Exit 0, approved false)
pwsh -NoProfile -File scripts/doctor.ps1 -Config (Resolve-Path '../Studio-Test-20261216-003111/.local/tools.json').Path -Label studio-6ebde74 -NpmLock (Resolve-Path '../Studio-Test-20261216-003111/package-lock.json').Path

# Doctor Negativfall (Exit 2 erwartet)
pwsh -NoProfile -File scripts/doctor.ps1 -Config "$pwd/.local/negative35.json" -Label reject-6ebde74

# Release-/Evidenzprüfung im Kit (Exit 2 erwartet, 109 offene Nachweise)
cd 'D:\Projects\FoleyCutter\Foley_Sound_Studio_Starter_Kit_V3_2'
python3.12 -B agent/release_evidence.py --root ../foley-sound-studio --record ../foley-sound-studio/docs/release_evidence.json
```

## Hinweise und nächste Schritte
- Der `ELECTRON_RUN_AS_NODE=1`-Wert des Harness-Prozesses ist kein Produktfehler; ohne Rücknahme startet Electron als Node. Die gepinnte Node-Version 22.23.4 und die lokale `.venv` sind zu verwenden.
- 4 Kriterien bestanden, 5 blocked, 97 not_run. Die 109 offenen Pflichtbelege und die zurückgestellten T19/T46/T47 bleiben bestehen; es gibt keine Freigabe.
- Die bisherigen Belege unter den Suffixen `35`, `2a4cdb5` und `98d0766` bleiben unverändert; neue Belege tragen Suffix `6ebde74` und den Laufzeit-Commit `6ebde74…`.
- P0a bleibt offen: Lizenzinventar und Paketentscheidung sind nicht freigegeben. G0 bleibt ohne Hörtest, G1 ohne vollständige Crash-Matrix, G3/G2/G4 bleiben zurückgestellt.
- Die UI-Zusatzproben und die neuen Produkt-E2E-Schritte ersetzen keine vollständigen Abnahmetests der jeweiligen T-IDs.
- Das Paket wurde vor dieser Dokumentationsänderung aus Laufzeit-Commit `6ebde74…` gebaut; spätere reine Dokumentations- und Evidenzänderungen sind nicht rückwirkend im Paket.
