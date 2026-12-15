# Foley Sound Studio – Status

Stand 2026-12-15, Laufzeit-Commit `f07c5d388131647984a6935f54d892a72d903959`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `35`).
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Lizenzinventar und Paketentscheidung offen (`approved false`, [inventory.txt](evidence/inventory.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target35.txt](evidence/target35.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target35.txt](evidence/target35.txt)).
- **T12, T14, T85, T98, T99, T42 und Formatmatrix:** Ziel-Suite 28 passed ([target35.txt](evidence/target35.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; doctor lehnt 3.49.1 ab ([studio35.txt](evidence/studio35.txt), [reject35.txt](evidence/reject35.txt), [wal35.txt](evidence/wal35.txt)).
- Runtime lehnt jetzt 3.51.1 und 3.51.2 in beiden Pfaden ab ([wal35.txt](evidence/wal35.txt)).

## Reste
- **4 Produkt-Passes:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check.json](evidence/release-check.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; nur kleine synthetische Messung ([perf25.txt](evidence/perf25.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-r2`: 5479 Dateien inkl. Manifest und Installer, 5477 Payload, 1169073822 Bytes, Manifest-SHA256 `ceaa008311d56a531b4edec8ecd77228ff7d2715a6e5ad9d937c0d655ba52549`, 5 Tool-Hashes geprüft, isolierter Python-Import ok ([package35.txt](evidence/package35.txt)).
- Privates Zielverzeichnis unverändert `../Foley Sound Studio`.
- Verifikation Exit 0 ([verify35.txt](evidence/verify35.txt)); doctor Exit 0, `approved false` ([studio35.txt](evidence/studio35.txt)).
- Installierter E2E Exit 0, 1 passed; nur technische Wiedergabe über `htmlMediaElement`, Audio 0,082 s, 1 Play-Aufruf, 1 Export `foley-noise_v001.wav`, 0 Page-Errors ([installed35.txt](evidence/installed35.txt)).
- Desktop unverändert: Typprüfung, Build, 17/17 Bridge ([d27.txt](evidence/d27.txt)).
- Installierter E2E Exit 0, 1 passed; technische Wiedergabe und Export belegt, kein Hörtest.

## Reproduktion
Befehle stehen nur in [QA.md](QA.md). Exit-Codes: test 0, package 0, verify 0, doctor 0, e2e 0.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) synchronisieren.
3. G1: Crash-Matrix für Recovery belegen; G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Nach jeder Codeänderung Paket, Installation, Verifikation und E2E neu belegen.
