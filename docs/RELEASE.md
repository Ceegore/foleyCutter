# Release-Status – Foley Sound Studio

**Kein Release.** Kein Gate bestanden, keine Karte done, keine Freigabe. Stand 2026-12-16, Laufzeit-Commit `ae1a7ec2964c727625d1585a3d682c7793d5317d`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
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
- **4 bestandene Kriterien:** T01 (101 identische Kopien, verschachtelter Ordner, Reimport), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-ae1a7ec.txt](evidence/target-ae1a7ec.txt), [studio-ae1a7ec-verify.json](evidence/studio-ae1a7ec-verify.json), [wal-ae1a7ec.txt](evidence/wal-ae1a7ec.txt)).
- **Doctor-Ablehnungen:** SQLite 3.49.1 ([reject-ae1a7ec-verify.json](evidence/reject-ae1a7ec-verify.json)); Runtime lehnt 3.51.1 und 3.51.2 in beiden Pfaden ab ([wal-ae1a7ec.txt](evidence/wal-ae1a7ec.txt)).
- **5 blocked:** T19, T46, T47, T49, T74. **97 not_run** ohne vollständigen Nachweis ([acceptance.json](acceptance.json)).
- **Fehlerkorrekturen:** B01–B45 am Quellstand behoben, mit Regressionstests; Details im [Projektstand](../../PROJEKTSTAND.md). Neu in dieser Runde: B45, die fehlende Beendigung der Wiedergabe bei Ablehnung oder neuer aktiver Revision (T21).
- **Desktop:** 32/32 Node-Tests, Typprüfung und Build grün ([desktop-ae1a7ec.txt](evidence/desktop-ae1a7ec.txt)).
- **Python gesamt:** 238 bestanden, 4 übersprungen ([full-ae1a7ec.txt](evidence/full-ae1a7ec.txt)).
- **Quell- und Skalen-E2E:** technisch bestanden; der Produkt-E2E umfasst 20 Schritte und prüft Mehrquellen-/Vorschlags-/Entwurfszustände, Loop-Render, Batch-Start, Pfeiltasten-Quellenwechsel, Modal-Tastensperre sowie Wiedergabestopp bei neuer Revision und Ablehnen; 500er-UI-Lauf p50 70 ms/p95 110 ms ([e2e-source-ae1a7ec.txt](evidence/e2e-source-ae1a7ec.txt), [scale500-ae1a7ec.txt](evidence/scale500-ae1a7ec.txt)).
- **UI-Zusatzproben:** 201er-Review-/Requests-Probe, Wiedergabestopp nach Ablehnen und neuer Revision bestanden ([ui-review-requests-ae1a7ec.json](evidence/ui-review-requests-ae1a7ec.json), [Ablehnungsprobe](evidence/ui-playback-reject-ae1a7ec.txt), [Revisionsprobe](evidence/ui-playback-revision-ae1a7ec.txt)).

## Nachweise (Entwicklung, kein Release)
- Ziel-Suite Exit 0, 28 passed ([target-ae1a7ec.txt](evidence/target-ae1a7ec.txt)); vollständige Suite nur in [QA.md](QA.md), nicht als Releasebeleg.
- Paket `out/Studio-Windows-x64-20261216-025855`: Manifest-SHA256 `0f96c447e8936529abd34347a07cbd50cd4594d81ae241401f72600d32c9cf1b`, 5480 Dateien inkl. Manifest und Installer, 1169122837 Bytes, 5 Tool-Hashes geprüft ([package-ae1a7ec.txt](evidence/package-ae1a7ec.txt)).
- Neue private Testinstallation `../Studio-Test-20261216-025855` ([install-ae1a7ec.txt](evidence/install-ae1a7ec.txt)); die r2-Installation `../Foley Sound Studio` und die früheren Entwicklungsbuilds bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok` ([verify-ae1a7ec.txt](evidence/verify-ae1a7ec.txt)); Doctor Exit 0, `approved false`; Negativfall Exit 2.
- Installierter E2E Exit 0, 1 Test, 20 Schritte: technische Wiedergabe, Export, Mehrquellen-/Vorschlags-/Entwurfs-, Loop-/Batch-, Pfeiltasten-, Modal- und Wiedergabestopp-Schritte ([installed-ae1a7ec.txt](evidence/installed-ae1a7ec.txt)). Kein Hörtest.
- Installierter 201-Varianten-Export Exit 0, Vorschau 87,82 s, Export 166,69 s, 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-ae1a7ec.json)). Das belegt die 15-Minuten-Grenze aus B28 auf diesem Build; es bleibt ein synchroner Aufruf ohne Fortschrittskanal.
- Benchmark: keine vollständige 100/500-Gesamtmessung; nur der UI-Skalenlauf und frühere kleine synthetische Messungen.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-ae1a7ec.json](evidence/release-check-ae1a7ec.json)).

## Offene Lücken
1. P0a offen: Lizenzinventar und Paketentscheidung `approved false` ([inventory-ae1a7ec.txt](evidence/inventory-ae1a7ec.txt)), Abschluss in [decisions.md](decisions.md).
2. Formale P0/P1-Abnahme für G0 fehlt; G1 und G3 offen.
3. Vom Nutzer zurückgestellt: Hörtest, G2-Korpus, G4-Modell.
4. 97 not_run, 5 blocked; keine Clean-Windows- und Offline-Prüfung.
5. Die Dokumentations- und Evidenzdateien nach dem Laufzeit-Commit sind nicht erneut in das Paket gebaut; das Paket selbst ist über Commit und Manifest-Hash identifiziert.
6. T51 ist Versions- und Source-ID-Abgleich, kein vollständiges Security-Review.
7. Lange Importe und Exporte laufen weiterhin synchron; die Desktop-Grenze liegt seit B28 bei 15 Minuten pro Aufruf und ist kein Job-/Fortschrittsmodell.
8. Die Modal-Sperre blockiert globale Kürzel, ersetzt aber keine vollständige Fokusfalle; die Wiedergabestopp-Regel deckt Quellen-/Variantenwechsel, Ablehnen und Revisionen ab, keine darüber hinausgehenden Router-/Fokusfälle.

## Bedienung und Tests
Siehe [Anleitung](USER_GUIDE.md) und [Prüfbericht](QA.md).

## Gründe für ausbleibende Freigabe
1. P0a-Gate offen.
2. G0 nur technisch belegt, kein realer Hörtest.
3. G1-Recovery-Nachweis unvollständig.
4. Fehlende Performance- und Lizenznachweise für G5.
5. Keine Clean-Windows- und Offline-Prüfung.
