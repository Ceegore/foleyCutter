# Release-Status – Foley Sound Studio

**Kein Release.** Kein Gate bestanden, keine Karte done, keine Freigabe. Stand 2026-12-16, Laufzeit-Commit `b2917a81053f4f7d2ef7f3b40bf5316762d496cf`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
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
- **4 bestandene Kriterien:** T01 (101 identische Kopien, verschachtelter Ordner, Reimport), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-b2917a8.txt](evidence/target-b2917a8.txt), [studio-b2917a8-verify.json](evidence/studio-b2917a8-verify.json), [wal-b2917a8.txt](evidence/wal-b2917a8.txt)).
- **Doctor-Ablehnungen:** SQLite 3.49.1 ([reject-b2917a8-verify.json](evidence/reject-b2917a8-verify.json)); Runtime lehnt 3.51.1 und 3.51.2 in beiden Pfaden ab ([wal-b2917a8.txt](evidence/wal-b2917a8.txt)).
- **5 blocked:** T19, T46, T47, T49, T74. **97 not_run** ohne vollständigen Nachweis ([acceptance.json](acceptance.json)).
- **Fehlerkorrekturen:** B01–B48 am Quellstand behoben, mit Regressionstests; Details im [Projektstand](../../PROJEKTSTAND.md). Neu in dieser Runde: B48, Sequenz/Endlos spielten nur die aktuelle Seite, und Endlos berechnete die Runde nicht neu.
- **Desktop:** 32/32 Node-Tests, Typprüfung und Build grün ([desktop-b2917a8.txt](evidence/desktop-b2917a8.txt)).
- **Python gesamt:** 238 bestanden, 4 übersprungen ([full-b2917a8.txt](evidence/full-b2917a8.txt)).
- **Quell- und Skalen-E2E:** technisch bestanden; der Produkt-E2E umfasst 23 Schritte und prüft Mehrquellen-/Vorschlags-/Entwurfszustände, Loop-Render, Batch-Start, Pfeiltasten-Quellenwechsel, Modal-/Bestätigungs-Tastensperre, Wiedergabestopp bei neuer Revision/Ablehnen, Sequenzstart bei aktiver Variante und Endlos-Runden-Neuberechnung; 500er-UI-Lauf p50 85 ms/p95 138 ms ([e2e-source-b2917a8.txt](evidence/e2e-source-b2917a8.txt), [scale500-b2917a8.txt](evidence/scale500-b2917a8.txt)).
- **UI-Zusatzproben:** 201er-Review-/Requests-Probe sowie Sequenzproben über Seiten, alle 201 Varianten, Start bei aktiver Variante und Endlos-Runden-Neuberechnung bestanden ([ui-review-requests-b2917a8.json](evidence/ui-review-requests-b2917a8.json), [Seitenprobe](evidence/ui-sequence-pages-b2917a8.txt), [Gesamtprobe](evidence/ui-sequence-allpages-b2917a8.txt), [Rundenprobe](evidence/ui-sequence-rounds-b2917a8.txt)).

## Nachweise (Entwicklung, kein Release)
- Ziel-Suite Exit 0, 28 passed ([target-b2917a8.txt](evidence/target-b2917a8.txt)); vollständige Suite nur in [QA.md](QA.md), nicht als Releasebeleg.
- Paket `out/Studio-Windows-x64-20261216-041750`: Manifest-SHA256 `00ab4c569b8e017f3941b1084ceeeaf18f4f1c21d32e06c05ecc608cdff7d513`, 5480 Dateien inkl. Manifest und Installer, 1169123892 Bytes, 5 Tool-Hashes geprüft ([package-b2917a8.txt](evidence/package-b2917a8.txt)).
- Neue private Testinstallation `../Studio-Test-20261216-041750` ([install-b2917a8.txt](evidence/install-b2917a8.txt)); die r2-Installation `../Foley Sound Studio` und die früheren Entwicklungsbuilds bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok` ([verify-b2917a8.txt](evidence/verify-b2917a8.txt)); Doctor Exit 0, `approved false`; Negativfall Exit 2.
- Installierter E2E Exit 0, 1 Test, 23 Schritte: technische Wiedergabe, Export, Mehrquellen-/Vorschlags-/Entwurfs-, Loop-/Batch-, Pfeiltasten-, Modal-/Bestätigungs-, Wiedergabestopp-, Sequenzstart- und Endlos-Runden-Schritte ([installed-b2917a8.txt](evidence/installed-b2917a8.txt)). Kein Hörtest.
- Installierter 201-Varianten-Export Exit 0, Vorschau 86,67 s, Export 168,76 s, 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-b2917a8.json)). Das belegt die 15-Minuten-Grenze aus B28 auf diesem Build; es bleibt ein synchroner Aufruf ohne Fortschrittskanal.
- Benchmark: keine vollständige 100/500-Gesamtmessung; nur der UI-Skalenlauf und frühere kleine synthetische Messungen.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-b2917a8.json](evidence/release-check-b2917a8.json)).

## Offene Lücken
1. P0a offen: Lizenzinventar und Paketentscheidung `approved false` ([inventory-b2917a8.txt](evidence/inventory-b2917a8.txt)), Abschluss in [decisions.md](decisions.md).
2. Formale P0/P1-Abnahme für G0 fehlt; G1 und G3 offen.
3. Vom Nutzer zurückgestellt: Hörtest, G2-Korpus, G4-Modell.
4. 97 not_run, 5 blocked; keine Clean-Windows- und Offline-Prüfung.
5. Die Dokumentations- und Evidenzdateien nach dem Laufzeit-Commit sind nicht erneut in das Paket gebaut; das Paket selbst ist über Commit und Manifest-Hash identifiziert.
6. T51 ist Versions- und Source-ID-Abgleich, kein vollständiges Security-Review.
7. Lange Importe und Exporte laufen weiterhin synchron; die Desktop-Grenze liegt seit B28 bei 15 Minuten pro Aufruf und ist kein Job-/Fortschrittsmodell.
8. Die Dialog-Sperre blockiert globale Kürzel, ersetzt aber keine vollständige Fokusfalle; die Wiedergabestopp-Regel deckt Quellen-/Variantenwechsel, Ablehnen und Revisionen ab, keine darüber hinausgehenden Router-/Fokusfälle.

## Bedienung und Tests
Siehe [Anleitung](USER_GUIDE.md) und [Prüfbericht](QA.md).

## Gründe für ausbleibende Freigabe
1. P0a-Gate offen.
2. G0 nur technisch belegt, kein realer Hörtest.
3. G1-Recovery-Nachweis unvollständig.
4. Fehlende Performance- und Lizenznachweise für G5.
5. Keine Clean-Windows- und Offline-Prüfung.
