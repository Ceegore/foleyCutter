# Release-Status – Foley Sound Studio

**Kein Release.** Kein Gate bestanden, keine Karte done, keine Freigabe. Stand 2026-12-16, Laufzeit-Commit `7199e5d003d26fe1675769e7880bdba374023581`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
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
- **4 bestandene Kriterien:** T01 (101 identische Kopien, verschachtelter Ordner, Reimport), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-7199e5d.txt](evidence/target-7199e5d.txt), [studio-7199e5d-verify.json](evidence/studio-7199e5d-verify.json), [wal-7199e5d.txt](evidence/wal-7199e5d.txt)).
- **Doctor-Ablehnungen:** SQLite 3.49.1 ([reject-7199e5d-verify.json](evidence/reject-7199e5d-verify.json)); Runtime lehnt 3.51.1 und 3.51.2 in beiden Pfaden ab ([wal-7199e5d.txt](evidence/wal-7199e5d.txt)).
- **5 blocked:** T19, T46, T47, T49, T74. **97 not_run** ohne vollständigen Nachweis ([acceptance.json](acceptance.json)).
- **Fehlerkorrekturen:** B01–B41 am Quellstand behoben, mit Regressionstests; Details im [Projektstand](../../PROJEKTSTAND.md).
- **Desktop:** 32/32 Node-Tests, Typprüfung und Build grün ([desktop-7199e5d.txt](evidence/desktop-7199e5d.txt)).
- **Python gesamt:** 238 bestanden, 4 übersprungen ([full-7199e5d.txt](evidence/full-7199e5d.txt)).
- **Quell- und Skalen-E2E:** technisch bestanden; der Produkt-E2E umfasst nun 16 Schritte und prüft Mehrquellen-/Vorschlags-/Entwurfszustände sowie Loop-Render und Batch-Start; 500er-UI-Lauf p50 75 ms/p95 119 ms ([e2e-source-7199e5d.txt](evidence/e2e-source-7199e5d.txt), [scale500-7199e5d.txt](evidence/scale500-7199e5d.txt)).

## Nachweise (Entwicklung, kein Release)
- Ziel-Suite Exit 0, 28 passed ([target-7199e5d.txt](evidence/target-7199e5d.txt)); vollständige Suite nur in [QA.md](QA.md), nicht als Releasebeleg.
- Paket `out/Studio-Windows-x64-20261216-010346`: Manifest-SHA256 `7076e1a526a23b3948f069249757c9eeaf1676a7bbbbb5dc595ad66f03b5fa44`, 5480 Dateien inkl. Manifest und Installer, 1169122456 Bytes, 5 Tool-Hashes geprüft ([package-7199e5d.txt](evidence/package-7199e5d.txt)).
- Neue private Testinstallation `../Studio-Test-20261216-010346` ([install-7199e5d.txt](evidence/install-7199e5d.txt)); die r2-Installation `../Foley Sound Studio` und die früheren Entwicklungsbuilds bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok` ([verify-7199e5d.txt](evidence/verify-7199e5d.txt)); Doctor Exit 0, `approved false`; Negativfall Exit 2.
- Installierter E2E Exit 0, 1 Test, 16 Schritte: technische Wiedergabe, Export, Mehrquellen-/Vorschlags-/Entwurfs- sowie Loop-/Batch-Schritte ([installed-7199e5d.txt](evidence/installed-7199e5d.txt)). Kein Hörtest.
- Installierter 201-Varianten-Export Exit 0, Vorschau 92,45 s, Export 182,66 s, 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-7199e5d.json)). Das belegt die 15-Minuten-Grenze aus B28 auf diesem Build; es bleibt ein synchroner Aufruf ohne Fortschrittskanal.
- Benchmark: keine vollständige 100/500-Gesamtmessung; nur der UI-Skalenlauf und frühere kleine synthetische Messungen.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-7199e5d.json](evidence/release-check-7199e5d.json)).

## Offene Lücken
1. P0a offen: Lizenzinventar und Paketentscheidung `approved false` ([inventory-7199e5d.txt](evidence/inventory-7199e5d.txt)), Abschluss in [decisions.md](decisions.md).
2. Formale P0/P1-Abnahme für G0 fehlt; G1 und G3 offen.
3. Vom Nutzer zurückgestellt: Hörtest, G2-Korpus, G4-Modell.
4. 97 not_run, 5 blocked; keine Clean-Windows- und Offline-Prüfung.
5. Die Dokumentations- und Evidenzdateien nach dem Laufzeit-Commit sind nicht erneut in das Paket gebaut; das Paket selbst ist über Commit und Manifest-Hash identifiziert.
6. T51 ist Versions- und Source-ID-Abgleich, kein vollständiges Security-Review.
7. Lange Importe und Exporte laufen weiterhin synchron; die Desktop-Grenze liegt seit B28 bei 15 Minuten pro Aufruf und ist kein Job-/Fortschrittsmodell.

## Bedienung und Tests
Siehe [Anleitung](USER_GUIDE.md) und [Prüfbericht](QA.md).

## Gründe für ausbleibende Freigabe
1. P0a-Gate offen.
2. G0 nur technisch belegt, kein realer Hörtest.
3. G1-Recovery-Nachweis unvollständig.
4. Fehlende Performance- und Lizenznachweise für G5.
5. Keine Clean-Windows- und Offline-Prüfung.
