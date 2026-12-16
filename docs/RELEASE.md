# Release-Status – Foley Sound Studio

**Kein Release.** Kein Gate bestanden, keine Karte done, keine Freigabe. Stand 2026-12-16, Laufzeit-Commit `c84bfbf22b41391d08d4636765d25e80b3587755`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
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
- **4 bestandene Kriterien:** T01 (101 identische Kopien, verschachtelter Ordner, Reimport), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-c84bfbf.txt](evidence/target-c84bfbf.txt), [studio-c84bfbf-verify.json](evidence/studio-c84bfbf-verify.json), [wal-c84bfbf.txt](evidence/wal-c84bfbf.txt)).
- **Doctor-Ablehnungen:** SQLite 3.49.1 ([reject-c84bfbf-verify.json](evidence/reject-c84bfbf-verify.json)); Runtime lehnt 3.51.1 und 3.51.2 in beiden Pfaden ab ([wal-c84bfbf.txt](evidence/wal-c84bfbf.txt)).
- **5 blocked:** T19, T46, T47, T49, T74. **97 not_run** ohne vollständigen Nachweis ([acceptance.json](acceptance.json)).
- **Fehlerkorrekturen:** B01–B51 am Quellstand behoben, mit Regressionstests; Details im [Projektstand](../../PROJEKTSTAND.md). Neu in dieser Runde: B49 (Suche nach Namen mit Unterstrichen und Quellenangaben), B50 (Anleitung 500 statt 32 Quellen), B51 (Anleitung „Verwerfen“).
- **Desktop:** 32/32 Node-Tests, Typprüfung und Build grün ([desktop-c84bfbf.txt](evidence/desktop-c84bfbf.txt)).
- **Python gesamt:** 239 bestanden, 4 übersprungen ([full-c84bfbf.txt](evidence/full-c84bfbf.txt)); neuer Suchtest bestanden ([Log](evidence/search-test-c84bfbf.txt)).
- **Quell- und Skalen-E2E:** technisch bestanden; der Produkt-E2E umfasst 24 Schritte und prüft Mehrquellen-/Vorschlags-/Entwurfszustände, Loop-Render, Batch-Start, Pfeiltasten-Quellenwechsel, Modal-/Bestätigungs-Tastensperre, Wiedergabestopp bei neuer Revision/Ablehnen, Sequenzstart bei aktiver Variante, Endlos-Runden-Neuberechnung und Suche mit Unterstrich/Quellenangabe; 500er-UI-Lauf p50 70 ms/p95 100 ms ([e2e-source-c84bfbf.txt](evidence/e2e-source-c84bfbf.txt), [scale500-c84bfbf.txt](evidence/scale500-c84bfbf.txt)).
- **UI-Zusatzproben:** 201er-Review-/Requests-Probe bestanden ([ui-review-requests-c84bfbf.json](evidence/ui-review-requests-c84bfbf.json)).

## Nachweise (Entwicklung, kein Release)
- Ziel-Suite Exit 0, 28 passed ([target-c84bfbf.txt](evidence/target-c84bfbf.txt)); vollständige Suite nur in [QA.md](QA.md), nicht als Releasebeleg.
- Paket `out/Studio-Windows-x64-20261216-044218`: Manifest-SHA256 `a66f6f0d17624da01c2abc6e602ff71fcd182d2999a6f60d0f8aa80721341607`, 5480 Dateien inkl. Manifest und Installer, 1169124492 Bytes, 5 Tool-Hashes geprüft ([package-c84bfbf.txt](evidence/package-c84bfbf.txt)).
- Neue private Testinstallation `../Studio-Test-20261216-044218` ([install-c84bfbf.txt](evidence/install-c84bfbf.txt)); die r2-Installation `../Foley Sound Studio` und die früheren Entwicklungsbuilds bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok` ([verify-c84bfbf.txt](evidence/verify-c84bfbf.txt)); Doctor Exit 0, `approved false`; Negativfall Exit 2.
- Installierter E2E Exit 0, 1 Test, 24 Schritte: technische Wiedergabe, Export, Mehrquellen-/Vorschlags-/Entwurfs-, Loop-/Batch-, Pfeiltasten-, Modal-/Bestätigungs-, Wiedergabestopp-, Sequenzstart-, Endlos-Runden- und Suchschritte ([installed-c84bfbf.txt](evidence/installed-c84bfbf.txt)). Kein Hörtest.
- Installierter 201-Varianten-Export Exit 0, Vorschau 83,80 s, Export 161,58 s, 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-c84bfbf.json)). Das belegt die 15-Minuten-Grenze aus B28 auf diesem Build; es bleibt ein synchroner Aufruf ohne Fortschrittskanal.
- Benchmark: keine vollständige 100/500-Gesamtmessung; nur der UI-Skalenlauf und frühere kleine synthetische Messungen.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-c84bfbf.json](evidence/release-check-c84bfbf.json)).

## Offene Lücken
1. P0a offen: Lizenzinventar und Paketentscheidung `approved false` ([inventory-c84bfbf.txt](evidence/inventory-c84bfbf.txt)), Abschluss in [decisions.md](decisions.md).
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
