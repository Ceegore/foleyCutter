# Foley Sound Studio – QA-Bericht (Stand 2026-12-15)

**Umgebung:** Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM. Kein Release, kein Gate bestanden, keine Abnahme.
**Laufzeit-Commit:** `f07c5d388131647984a6935f54d892a72d903959`
**Paket:** `out/Studio-Windows-x64-r2/manifest.json`, SHA256 `ceaa008311d56a531b4edec8ecd77228ff7d2715a6e5ad9d937c0d655ba52549`; 5479 Dateien inkl. Manifest und Installer, 5477 Payload, 1169073822 Bytes ([package35.txt](evidence/package35.txt)).
**Privates Zielverzeichnis:** unverändert `../Foley Sound Studio` (absolut `D:\Projects\FoleyCutter\Foley Sound Studio`, [install35.txt](evidence/install35.txt)).

## Ergebnisübersicht (Belege mit Suffix 35)
- **4 Produkt-Passes:** T01 (101 identische Kopien in verschachteltem Ordner, Reimport dedupliziert), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target35.txt](evidence/target35.txt), [studio35.txt](evidence/studio35.txt), [wal35.txt](evidence/wal35.txt)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- **P0a:** `in_progress`, Inventory `approved false` ([inventory.txt](evidence/inventory.txt)); übrige Karten blocked durch das P0a-Gate. Kein Gate-Approval.
- **Release-Check (Kit):** Exit 2 erwartet; 109 offene Nachweise (99 Tests + 10 Zusatzprüfungen), zurückgestellt T19, T46, T47 ([release-check.json](evidence/release-check.json)).
- **Zurückgestellt vom Nutzer:** Hörtest, G2, nicht geprüftes ML-Modell.
- **Performance 100/500 Videos:** keine Evidenz; nur eine frühere kleine synthetische Messung ([perf25.txt](evidence/perf25.txt)).

## T51 – SQLite WAL-Fix
- Installiertes SQLite 3.53.1; Version und Source-ID `2026-05-05 10:34:17 c88b22011a54b4f6fbd149e9f8e4de77658ce58143a1af0e3785e4e6475127e9` stimmen exakt mit <https://sqlite.org/releaselog/3_53_1.html> überein.
- Bezug: WAL-Reset-Fix seit 3.51.3 gemäß <https://sqlite.org/wal.html>.
- `doctor` (Studio-Config): Exit 0, `verified true`, `approved false` ([studio35-verify.txt](evidence/studio35-verify.txt), [studio35.txt](evidence/studio35.txt)).
- Negativfall (Config `negative35.json`, älteres lokales Python mit realem Digest, sonst identische Binaries): Exit 2 erwartet mit `SQLITE_WAL_FIX_NOT_EVIDENCED (version=3.49.1)` ([reject35.txt](evidence/reject35.txt), [reject35-verify.txt](evidence/reject35-verify.txt)). In `reject35-verify.txt` ist nur das Benutzer-Home durch `%USERPROFILE%` ersetzt.
- Runtime lehnt jetzt 3.51.1 und 3.51.2 in beiden Pfaden ab ([wal35.txt](evidence/wal35.txt)); Positiv-/Gate-Tests 19 passed.

## Installierter E2E (nur technisch)
- Exit 0, 1 passed; `folderMode` `true`, Fixture `foley-noise.mkv`, 1 Play-Aufruf über `htmlMediaElement`, `currentTime` von 0 auf 0,082352 s fortgeschritten, Dauer 1 s, 1 Export `foley-noise_v001.wav`, 0 Page-Errors ([installed35.txt](evidence/installed35.txt), [verify35.txt](evidence/verify35.txt)).
- Das ist ein technischer Wiedergabe-/Exportnachweis, **kein** Hörtest.
- Paketverifikation Exit 0 ([verify35.txt](evidence/verify35.txt)); `doctor` Exit 0 ([studio35.txt](evidence/studio35.txt)).

## Frontend / Bridge
- Desktop unverändert: Typprüfung, Build, 17/17 Bridge ([d27.txt](evidence/d27.txt)).

## Vollständige Python-Suite
- 222 collected, 218 passed, 4 skipped, Exit 0 ([full35.txt](evidence/full35.txt)); die 4 Skips sind POSIX-/Symlink-Portabilitätsfälle in `scripts/test_toolchain.py`.

```powershell
# Vollständige Python-Suite (Cwd = Repo, Exit 0)
$env:PYTHONPATH="$pwd/engine"; $env:PYTHONUTF8='1'; .venv/Scripts/python -B -m pytest -o addopts="" -vv --tb=short -r fEs engine/tests scripts/test_toolchain.py
# Ziel-Suite T01/T13/T58/T12/T14/T85/T98/T99/T42/Formatmatrix (28 passed, Exit 0)
$env:PYTHONPATH="$pwd/engine"; $env:PYTHONUTF8='1'; .venv/Scripts/python -B -m pytest -o addopts="" -vv --tb=short engine/tests/test_scale.py engine/tests/test_pcm.py engine/tests/test_formats.py
# T51 SQLite-Gate (19 passed, Exit 0)
$env:PYTHONPATH="$pwd/engine"; $env:PYTHONUTF8='1'; .venv/Scripts/python -B -m pytest -o addopts="" -vv --tb=short engine/tests/test_store.py scripts/test_toolchain.py -k 'sqlite or wal'
# Desktop Bridge (17/17, Exit 0)
pwsh -NoProfile -File scripts/test.ps1 -Suite desktop
```

## Paket, Installation, Verifikation (Zielordner nur neu anlegen, nicht verändern)
```powershell
# Paket bauen (Exit 0)
.venv/Scripts/python -B scripts/package.py build --output out/Studio-Windows-x64-r2
# Installation in absolutes privates Zielverzeichnis (Exit 0)
$hash = 'ceaa008311d56a531b4edec8ecd77228ff7d2715a6e5ad9d937c0d655ba52549'
$dest = 'D:\Projects\FoleyCutter\Foley Sound Studio'
pwsh -NoProfile -File out/Studio-Windows-x64-r2/Install.ps1 -ManifestSha256 $hash -Destination $dest
# Installierter E2E (Exit 0, nur technisch)
$env:FOLEY_E2E_INSTALLED = $dest; $env:FOLEY_E2E_FOLDER = '1'; node apps/desktop/tests/product.e2e.mjs
# Export-Verifikation aus installierter Engine (Exit 0)
Push-Location 'D:\Projects\FoleyCutter\Foley Sound Studio\engine'
..\python.exe -B -m foley_engine verify --export 'D:\Projects\FoleyCutter\foley-sound-studio\.local\e2e-2026-12-15T11-33-46-514Z-48a20cbe\export\foley-export-20261215T113409Z-d9be77c1'
Pop-Location
# doctor Studio-Config (Exit 0)
pwsh -NoProfile -File scripts/doctor.ps1 -Config (Resolve-Path '../Foley Sound Studio/.local/tools.json').Path -Label studio35 -NpmLock (Resolve-Path '../Foley Sound Studio/package-lock.json').Path
# doctor Negativfall (Exit 2 erwartet)
pwsh -NoProfile -File scripts/doctor.ps1 -Config "$pwd/.local/negative35.json" -Label reject35
```

## Hinweise und nächste Schritte
- Alle angehängten Berichte haben realen Exit 0 außer `reject35` (Exit 2 erwartet) und `release-check` (Exit 2 erwartet).
- Offen nach [STATUS.md](STATUS.md) und [decisions.md](decisions.md): P0a-Inventar kuratieren und Paketentscheidung festhalten; Belege zu offenen T-IDs mit Log, Exit-Code, Commit und Umgebung sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) synchronisieren; G1-Crash-Matrix für Recovery belegen; G0-Windows-Hörprüfung bleibt unbestätigt; G3/G2/ML bleiben bis Freigabe zurückgestellt.
- Nach jeder Codeänderung sind Paket, Installation, Verifikation und E2E neu zu belegen.
