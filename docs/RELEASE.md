# Release-Status – Foley Sound Studio

**Kein Release.** Kein Gate bestanden, keine Karte done, keine Freigabe. Stand 2026-12-16, Laufzeit-Commit `4f90805afd4e75054a16c8020499a10ac1676bff`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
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
- **4 bestandene Kriterien:** T01 (101 identische Kopien, verschachtelter Ordner, Reimport), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-4f90805.txt](evidence/target-4f90805.txt), [studio-4f90805-verify.json](evidence/studio-4f90805-verify.json), [wal-4f90805.txt](evidence/wal-4f90805.txt)).
- **Doctor-Ablehnungen:** SQLite 3.49.1 ([reject-4f90805-verify.json](evidence/reject-4f90805-verify.json)); Runtime lehnt 3.51.1 und 3.51.2 in beiden Pfaden ab ([wal-4f90805.txt](evidence/wal-4f90805.txt)).
- **5 blocked:** T19, T46, T47, T49, T74. **97 not_run** ohne vollständigen Nachweis ([acceptance.json](acceptance.json)).
- **Fehlerkorrekturen:** B01–B61 am Quellstand behoben, mit Regressionstests; Details im [Projektstand](../../PROJEKTSTAND.md). Neu in dieser Runde: B61, gehaltene Leertaste schaltete die Wiedergabe mehrfach um.
- **Desktop:** 32/32 Node-Tests, Typprüfung und Build grün ([desktop-4f90805.txt](evidence/desktop-4f90805.txt)).
- **Python gesamt:** 239 bestanden, 4 übersprungen ([full-4f90805.txt](evidence/full-4f90805.txt)).
- **Quell- und Skalen-E2E:** technisch bestanden; der Produkt-E2E umfasst 32 Schritte und prüft Mehrquellen-/Vorschlags-/Entwurfszustände, Loop-Render, Batch-Start mit Schließen/Wiederöffnen, Abbruch ohne Wiederholen, Pfeiltasten-Quellenwechsel, Modal-/Bestätigungs-Tastensperre, Escape-Schließen, Wiedergabestopp, Sequenzstart, Endlos-Runden-Neuberechnung, Suche mit Unterstrich/Quellenangabe, Wiedergabeende ohne Leertasten-Neustart, Request-Vorschau-Invalidierung, manuelle Auflösung einer mehrdeutigen Zuordnung, Wellenform-Zoom ohne Auswahländerung, Sequenz mit markierten Varianten bei leerer Ansicht und Space-Wiederholung ohne Umschalten; 500er-UI-Lauf p50 93 ms/p95 207 ms ([e2e-source-4f90805.txt](evidence/e2e-source-4f90805.txt), [scale500-4f90805.txt](evidence/scale500-4f90805.txt)).
- **UI-Zusatzproben:** 201er-Review-/Requests-Probe und Space-Wiederholungsprobe bestanden; vor dem Fix Play-Aufrufe 1→2, nach dem Fix 1→1 bei laufender Wiedergabe ([ui-review-requests-4f90805.json](evidence/ui-review-requests-4f90805.json), [Fehlerprobe](evidence/ui-space-repeat-before-4f90805.txt), [Nachprobe](evidence/ui-space-repeat-after-4f90805.txt)).

## Nachweise (Entwicklung, kein Release)
- Ziel-Suite Exit 0, 28 passed ([target-4f90805.txt](evidence/target-4f90805.txt)); vollständige Suite nur in [QA.md](QA.md), nicht als Releasebeleg.
- Paket `out/Studio-Windows-x64-20261216-084407`: Manifest-SHA256 `73d181e339fafa12377c3fc148caa702a7d6a8679bd806d4e00fa6e77c47447a`, 5480 Dateien inkl. Manifest und Installer, 1169125323 Bytes, 5 Tool-Hashes geprüft ([package-4f90805.txt](evidence/package-4f90805.txt)).
- Neue private Testinstallation `../Studio-Test-20261216-084407` ([install-4f90805.txt](evidence/install-4f90805.txt)); die r2-Installation `../Foley Sound Studio` und die früheren Entwicklungsbuilds bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok` ([verify-4f90805.txt](evidence/verify-4f90805.txt)); Doctor Exit 0, `approved false`; Negativfall Exit 2.
- Installierter E2E Exit 0, 1 Test, 32 Schritte ([installed-4f90805.txt](evidence/installed-4f90805.txt)). Kein Hörtest.
- Installierter 201-Varianten-Export Exit 0, Vorschau 122,21 s, Export 182,93 s, 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-4f90805.json)). Das belegt die 15-Minuten-Grenze aus B28 auf diesem Build; es bleibt ein synchroner Aufruf ohne Fortschrittskanal.
- Benchmark: keine vollständige 100/500-Gesamtmessung; nur der UI-Skalenlauf und frühere kleine synthetische Messungen.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-4f90805.json](evidence/release-check-4f90805.json)).

## Offene Lücken
1. P0a offen: Lizenzinventar und Paketentscheidung `approved false` ([inventory-4f90805.txt](evidence/inventory-4f90805.txt)), Abschluss in [decisions.md](decisions.md).
2. Formale P0/P1-Abnahme für G0 fehlt; G1 und G3 offen.
3. Vom Nutzer zurückgestellt: Hörtest, G2-Korpus, G4-Modell.
4. 97 not_run, 5 blocked; keine Clean-Windows- und Offline-Prüfung.
5. Die Dokumentations- und Evidenzdateien nach dem Laufzeit-Commit sind nicht erneut in das Paket gebaut; das Paket selbst ist über Commit und Manifest-Hash identifiziert.
6. T51 ist Versions- und Source-ID-Abgleich, kein vollständiges Security-Review.
7. Lange Importe und Exporte laufen weiterhin synchron; die Desktop-Grenze liegt seit B28 bei 15 Minuten pro Aufruf und ist kein Job-/Fortschrittsmodell.
8. Die Dialog-Sperre und Escape-Schließen blockieren globale Kürzel, ersetzen aber keine vollständige Fokusfalle; die Wiedergabestopp-Regel deckt Quellen-/Variantenwechsel, Ablehnen und Revisionen ab, keine darüber hinausgehenden Router-/Fokusfälle.

## Bedienung und Tests
Siehe [Anleitung](USER_GUIDE.md) und [Prüfbericht](QA.md).

## Gründe für ausbleibende Freigabe
1. P0a-Gate offen.
2. G0 nur technisch belegt, kein realer Hörtest.
3. G1-Recovery-Nachweis unvollständig.
4. Fehlende Performance- und Lizenznachweise für G5.
5. Keine Clean-Windows- und Offline-Prüfung.
