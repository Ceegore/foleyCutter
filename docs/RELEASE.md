# Release-Status – Foley Sound Studio

**Kein Release.** Kein Gate bestanden, keine Karte done, keine Freigabe. Stand 2026-12-16, Laufzeit-Commit `0e718cc9d7b84effaab626f25eea5941e9fc39a4`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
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
- **4 bestandene Kriterien:** T01 (101 identische Kopien, verschachtelter Ordner, Reimport), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-0e718cc.txt](evidence/target-0e718cc.txt), [studio-0e718cc-verify.json](evidence/studio-0e718cc-verify.json), [wal-0e718cc.txt](evidence/wal-0e718cc.txt)).
- **Doctor-Ablehnungen:** SQLite 3.49.1 ([reject-0e718cc-verify.json](evidence/reject-0e718cc-verify.json)); Runtime lehnt 3.51.1 und 3.51.2 in beiden Pfaden ab ([wal-0e718cc.txt](evidence/wal-0e718cc.txt)).
- **5 blocked:** T19, T46, T47, T49, T74. **97 not_run** ohne vollständigen Nachweis ([acceptance.json](acceptance.json)).
- **Fehlerkorrekturen:** B01–B43 am Quellstand behoben, mit Regressionstests; Details im [Projektstand](../../PROJEKTSTAND.md). Neu in dieser Runde: B43, der fehlende Quellenwechsel bei der Pfeiltasten-Navigation.
- **Desktop:** 32/32 Node-Tests, Typprüfung und Build grün ([desktop-0e718cc.txt](evidence/desktop-0e718cc.txt)).
- **Python gesamt:** 238 bestanden, 4 übersprungen ([full-0e718cc.txt](evidence/full-0e718cc.txt)).
- **Quell- und Skalen-E2E:** technisch bestanden; der Produkt-E2E umfasst 17 Schritte und prüft Mehrquellen-/Vorschlags-/Entwurfszustände, Loop-Render, Batch-Start und Pfeiltasten-Quellenwechsel; 500er-UI-Lauf p50 76 ms/p95 104 ms ([e2e-source-0e718cc.txt](evidence/e2e-source-0e718cc.txt), [scale500-0e718cc.txt](evidence/scale500-0e718cc.txt)).
- **UI-Zusatzproben:** 201er-Review-/Requests-Probe, Pfeiltasten-Quellenwechsel, „Nur übernehmen“ und „Neue Variante“ bestanden ([ui-review-requests-0e718cc.json](evidence/ui-review-requests-0e718cc.json), [ui-arrow-source-0e718cc.txt](evidence/ui-arrow-source-0e718cc.txt), [ui-revision-probe-0e718cc.txt](evidence/ui-revision-probe-0e718cc.txt)).

## Nachweise (Entwicklung, kein Release)
- Ziel-Suite Exit 0, 28 passed ([target-0e718cc.txt](evidence/target-0e718cc.txt)); vollständige Suite nur in [QA.md](QA.md), nicht als Releasebeleg.
- Paket `out/Studio-Windows-x64-20261216-015802`: Manifest-SHA256 `87cdb290f65f9356fcb222996e74a37de0ebf1e05a952c9114f0f7529751209a`, 5480 Dateien inkl. Manifest und Installer, 1169122705 Bytes, 5 Tool-Hashes geprüft ([package-0e718cc.txt](evidence/package-0e718cc.txt)).
- Neue private Testinstallation `../Studio-Test-20261216-015802` ([install-0e718cc.txt](evidence/install-0e718cc.txt)); die r2-Installation `../Foley Sound Studio` und die früheren Entwicklungsbuilds bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok` ([verify-0e718cc.txt](evidence/verify-0e718cc.txt)); Doctor Exit 0, `approved false`; Negativfall Exit 2.
- Installierter E2E Exit 0, 1 Test, 17 Schritte: technische Wiedergabe, Export, Mehrquellen-/Vorschlags-/Entwurfs-, Loop-/Batch- und Pfeiltasten-Schritte ([installed-0e718cc.txt](evidence/installed-0e718cc.txt)). Kein Hörtest.
- Installierter 201-Varianten-Export Exit 0, Vorschau 85,70 s, Export 160,53 s, 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-0e718cc.json)). Das belegt die 15-Minuten-Grenze aus B28 auf diesem Build; es bleibt ein synchroner Aufruf ohne Fortschrittskanal.
- Benchmark: keine vollständige 100/500-Gesamtmessung; nur der UI-Skalenlauf und frühere kleine synthetische Messungen.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-0e718cc.json](evidence/release-check-0e718cc.json)).

## Offene Lücken
1. P0a offen: Lizenzinventar und Paketentscheidung `approved false` ([inventory-0e718cc.txt](evidence/inventory-0e718cc.txt)), Abschluss in [decisions.md](decisions.md).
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
