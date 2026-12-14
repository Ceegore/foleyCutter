# Foley Sound Studio – Status

Stand: laufende Agenten-Session, ausschließlich `docs/STATUS.md` geliefert.
Keine Abnahme, kein Gate als bestanden erklärt.

## Repo / Basis
- Getrenntes Produkt-Repo: `D:/Projects/FoleyCutter/foley-sound-studio`
- Lokaler Branch: `feature/core`, Baseline-Commit `42f654c`
- Plattform: Windows 11 Pro x64 (Build 26200)
- Toolchain vorhanden: Python 3.12.15, SQLite 3.53.1, Node 22.23.4,
  FFmpeg 8.1.2 (Gyan), npm-Paket Electron 43.2.0 projektlokal verifiziert
- Netzwerkinstallation freigegeben (projektlokal); Kit wird nur als Referenz
  genutzt, nicht zur Laufzeit.

## Aktuelle Karte
- P0a (partial) – Toolchain/Doctor/Lizenzinventar
- P1a (preliminary, kein Gate) – Store/DB-Grundlagen
- P0b–P1d – Integrationsprüfung läuft; zuerst Validierungs- und
  Staging-Pfade korrigieren, bevor weitere Karten abgeschlossen werden.

## Belege (mit Exit-Codes)
- Kit-Manifest: 457 Einträge OK. Referenzlauf
  `../.flow/ref1/python_tests.log`: 3 Fehler / 258 Tests unter Windows
  (zwei `ctime`-Fälle `lstat` vs. Handle, ein Backslash-Pfadtest).
  Referenzlauf zählt nicht als Produktabnahme.
- `.venv/Scripts/python -m pytest scripts/test_toolchain.py engine/tests/test_store.py`
  mit `PYTHONPATH=engine`: Exit 0, 62 passed, 4 skipped
  (`../.flow/p0a.log`).
- `pwsh -NoProfile -File scripts/doctor.ps1 -NpmLock`:
  Exit 0, Report `.local/reports/summary-20261214-090036.json`
  (14 Python-Kandidaten, 206 npm-Kandidaten, noch keine Freigaben).

## Offene Fehler / Blocker
- P0a: Lizenzinventar und Paketentscheidung noch nicht freigegeben.
- Referenz-Kit: die drei Windows-Testfehler sind auf Produktseite zu
  reproduzieren bzw. zu adressieren, nicht durch Kit-Patch zu kaschieren.
- P0b–P1d: Validierung/Staging-Integration nicht abgeschlossen.
- Keine echten Nutzermedien vorhanden. Kein echter Hörtest durchgeführt.
  Synthetische, nicht-musikalische IO-Tests sind freigegeben, ersetzen aber
  keine Foley-Qualitätskalibrierung.

## Gates
- G0: not_run (echter Hörtest/Export ausstehend)
- G1: not_run
- G2: blocked (kein realer Korpus/Labels)
- G3: not_run (Loop-Hörtest ausstehend)
- G4: blocked (kein zugelassenes Modell)
- G5: not_run (Release/Paket offen)

## Nächste konkrete Aktion
1. Validierungs- und Staging-Pfade in P0b–P1d korrigieren und mit realen
   Fehlerpfadtests belegen.
2. P0a: Lizenzinventar aus Doctor-Report kuratieren, Paketentscheidungen im
   ADR dokumentieren.
3. Erst danach P1a-Gate anstreben; Belege in `docs/acceptance.json`
   (noch `not_run`) nachführen.

## Benötigte reale Nutzerinputs
- Echte Foley-Testvideos (für P1b/P10a und G2).
- Freigabe eines optionalen ML-Modells inkl. Lizenz (für G4) – sonst bleibt
  G4 bewusst blocked.
- Bestätigung, ob ein echter Windows-Hörtest in dieser Umgebung durchgeführt
  werden kann (für G0/G3).
