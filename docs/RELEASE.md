# Release-Status – Foley Sound Studio

**Kein Release.** Kein Gate bestanden, keine Karte done, keine Freigabe. Stand 2026-12-15, Laufzeit-Commit `2a4cdb5b3e27a4152d76226e4286c66729ea240c`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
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
- **4 bestandene Kriterien:** T01 (101 identische Kopien, verschachtelter Ordner, Reimport), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-2a4cdb5.txt](evidence/target-2a4cdb5.txt), [studio-2a4cdb5-verify.json](evidence/studio-2a4cdb5-verify.json), [wal-2a4cdb5.txt](evidence/wal-2a4cdb5.txt)).
- **Doctor-Ablehnungen:** SQLite 3.49.1 ([reject-2a4cdb5-verify.json](evidence/reject-2a4cdb5-verify.json)); Runtime lehnt 3.51.1 und 3.51.2 in beiden Pfaden ab ([wal-2a4cdb5.txt](evidence/wal-2a4cdb5.txt)).
- **5 blocked:** T19, T46, T47, T49, T74. **97 not_run** ohne vollständigen Nachweis ([acceptance.json](acceptance.json)).
- **Fehlerkorrekturen:** B01–B24 am Quellstand behoben, mit Regressionstests; Details im [Projektstand](../../PROJEKTSTAND.md).
- **Desktop:** 31/31 Node-Tests, Typprüfung und Build grün ([desktop-2a4cdb5.txt](evidence/desktop-2a4cdb5.txt)).
- **Python gesamt:** 237 bestanden, 4 übersprungen ([full-2a4cdb5.txt](evidence/full-2a4cdb5.txt)).
- **Quell- und Skalen-E2E:** technisch bestanden, 500er-UI-Lauf p50 112 ms/p95 203 ms ([e2e-source-2a4cdb5.txt](evidence/e2e-source-2a4cdb5.txt), [scale500-2a4cdb5.txt](evidence/scale500-2a4cdb5.txt)).

## Nachweise (Entwicklung, kein Release)
- Ziel-Suite Exit 0, 28 passed ([target-2a4cdb5.txt](evidence/target-2a4cdb5.txt)); vollständige Suite nur in [QA.md](QA.md), nicht als Releasebeleg.
- Paket `out/Studio-Windows-x64-20261215-221717`: Manifest-SHA256 `2c270b295810d8e55231083d748aaa18519dabfab0c657347c4ced3491539afc`, 5480 Dateien inkl. Manifest und Installer, 1169119134 Bytes, 5 Tool-Hashes geprüft ([package-2a4cdb5.txt](evidence/package-2a4cdb5.txt)).
- Neue private Testinstallation `../Studio-Test-20261215-221717` ([install-2a4cdb5.txt](evidence/install-2a4cdb5.txt)); die r2-Installation `../Foley Sound Studio` bleibt unverändert.
- Verifikation des installierten Exports Exit 0, `status ok` ([verify-2a4cdb5.txt](evidence/verify-2a4cdb5.txt)); Doctor Exit 0, `approved false`.
- Installierter E2E Exit 0, 1 Test, 11 Schritte: nur technische Wiedergabe und Export ([installed-2a4cdb5.txt](evidence/installed-2a4cdb5.txt)). Kein Hörtest.
- Benchmark: keine vollständige 100/500-Gesamtmessung; nur der UI-Skalenlauf und frühere kleine synthetische Messungen.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-2a4cdb5.json](evidence/release-check-2a4cdb5.json)).

## Offene Lücken
1. P0a offen: Lizenzinventar und Paketentscheidung `approved false` ([inventory-2a4cdb5.txt](evidence/inventory-2a4cdb5.txt)), Abschluss in [decisions.md](decisions.md).
2. Formale P0/P1-Abnahme für G0 fehlt; G1 und G3 offen.
3. Vom Nutzer zurückgestellt: Hörtest, G2-Korpus, G4-Modell.
4. 97 not_run, 5 blocked; keine Clean-Windows- und Offline-Prüfung.
5. Die Dokumentations- und Evidenzdateien nach dem Laufzeit-Commit sind nicht erneut in das Paket gebaut; das Paket selbst ist über Commit und Manifest-Hash identifiziert.
6. T51 ist Versions- und Source-ID-Abgleich, kein vollständiges Security-Review.

## Bedienung und Tests
Siehe [Anleitung](USER_GUIDE.md) und [Prüfbericht](QA.md).

## Gründe für ausbleibende Freigabe
1. P0a-Gate offen.
2. G0 nur technisch belegt, kein realer Hörtest.
3. G1-Recovery-Nachweis unvollständig.
4. Fehlende Performance- und Lizenznachweise für G5.
5. Keine Clean-Windows- und Offline-Prüfung.
