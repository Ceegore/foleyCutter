# Release-Status – Foley Sound Studio

**Kein Release.** Kein Gate bestanden, keine Karte done, keine Freigabe. Stand 2026-12-15, Laufzeit-Commit `f07c5d388131647984a6935f54d892a72d903959`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**P0a in_progress**; alle übrigen Karten sind durch das P0a-Gate blocked. Implementierter Code ist kein Kartenabschluss.

## Gate-Matrix (nicht bestanden)
| Gate | Erforderlich | Status |
|---|---|---|
| G0 | integrierte tatsächliche Windows-Wiedergabe, Decode, Export | integrierte Kette gelaufen, Audio-Timeline nur technisch, kein Hörtest, formale P0/P1-Abnahme offen |
| G1 | Recovery, Hash, Delta, ZIP, Provenance | unvollständig, Recovery-Test nicht vollständig belegt |
| G2 | realer Holdout, Zertifikat | optional, vom Nutzer zurückgestellt |
| G3 | mathematische und reale Hörprüfung | realer Hörtest fehlt, vom Nutzer zurückgestellt |
| G4 | freigegebenes Modell mit Lizenz | optional, vom Nutzer zurückgestellt, kein Modell geprüft |
| G5 | Paket, Security, Windows, Lizenzen, Performance, Regression | braucht G0, G1, G3 plus Performance- und Lizenznachweise |

## Fortschritt
- **4 Produkt-Passes:** T01 (101 identische Kopien, verschachtelter Ordner, Reimport), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt).
- **Doctor-Ablehnungen:** SQLite 3.49.1 ([reject35.txt](evidence/reject35.txt), [reject35-verify.txt](evidence/reject35-verify.txt)); Runtime lehnt 3.51.1 und 3.51.2 in beiden Pfaden ab ([wal35.txt](evidence/wal35.txt)).
- **5 blocked:** T19, T46, T47, T49, T74. **97 not_run** ohne vollständigen Nachweis ([acceptance.json](acceptance.json)).
- Desktop unverändert: 17/17 Bridge, Typprüfung und Build grün ([d27.txt](evidence/d27.txt)).

## Nachweise (Entwicklung, kein Release)
- Ziel-Suite Exit 0, 28 passed ([target35.txt](evidence/target35.txt)); vollständige Suite nur in [QA.md](QA.md), nicht als Releasebeleg.
- Paket `out/Studio-Windows-x64-r2`: Manifest-SHA256 `ceaa008311d56a531b4edec8ecd77228ff7d2715a6e5ad9d937c0d655ba52549`, 5479 Dateien inkl. Manifest und Installer, 5477 Payload, 1169073822 Bytes, 5 Tool-Hashes geprüft ([package35.txt](evidence/package35.txt)).
- Privates Zielverzeichnis unverändert `../Foley Sound Studio`.
- Verifikation Exit 0 ([verify35.txt](evidence/verify35.txt)); doctor Exit 0, `approved false` ([studio35.txt](evidence/studio35.txt)).
- Installierter E2E Exit 0, 1 passed: nur technische Wiedergabe und Export ([installed35.txt](evidence/installed35.txt)). Kein Hörtest.
- Benchmark: nur frühere kleine synthetische Messung ([perf25.txt](evidence/perf25.txt)); keine 100/500-Video-Performance.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check.json](evidence/release-check.json)).

## Offene Lücken
1. P0a offen: Lizenzinventar und Paketentscheidung `approved false` ([inventory.txt](evidence/inventory.txt)), Abschluss in [decisions.md](decisions.md).
2. Formale P0/P1-Abnahme für G0 fehlt; G1 und G3 offen.
3. Vom Nutzer zurückgestellt: Hörtest, G2-Korpus, G4-Modell.
4. 97 not_run, 5 blocked; keine Clean-Windows- und Offline-Prüfung.
5. Laufzeitkopie in `../Foley Sound Studio` nach Paketdatei-Zeit ungeprüft.
6. T51 ist Versions- und Source-ID-Abgleich, kein vollständiges Security-Review.

## Bedienung und Tests
Siehe [Anleitung](USER_GUIDE.md) und [Prüfbericht](QA.md).

## Gründe für ausbleibende Freigabe
1. P0a-Gate offen.
2. G0 nur technisch belegt, kein realer Hörtest.
3. G1-Recovery-Nachweis unvollständig.
4. Fehlende Performance- und Lizenznachweise für G5.
5. Keine Clean-Windows- und Offline-Prüfung.
