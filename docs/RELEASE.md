# Release-Status – Foley Sound Studio

**Kein Release.** Kein Gate bestanden, keine Karte done, keine Freigabe. Stand 2026-12-16, Laufzeit-Commit `14175c4bd133884f04cccb80df1f08f3a73302c3`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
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
- **4 bestandene Kriterien:** T01 (101 identische Kopien, verschachtelter Ordner, Reimport), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-14175c4.txt](evidence/target-14175c4.txt), [studio-14175c4-verify.json](evidence/studio-14175c4-verify.json), [wal-14175c4.txt](evidence/wal-14175c4.txt)).
- **Doctor-Ablehnungen:** SQLite 3.49.1 ([reject-14175c4-verify.json](evidence/reject-14175c4-verify.json)); Runtime lehnt 3.51.1 und 3.51.2 in beiden Pfaden ab ([wal-14175c4.txt](evidence/wal-14175c4.txt)).
- **5 blocked:** T19, T46, T47, T49, T74. **97 not_run** ohne vollständigen Nachweis ([acceptance.json](acceptance.json)).
- **Fehlerkorrekturen:** B01–B59 am Quellstand behoben, mit Regressionstests; Details im [Projektstand](../../PROJEKTSTAND.md). Neu in dieser Runde: B59, Zoom-Schaltflächen der Wellenform reagierten nicht auf Mausklicks.
- **Desktop:** 32/32 Node-Tests, Typprüfung und Build grün ([desktop-14175c4.txt](evidence/desktop-14175c4.txt)).
- **Python gesamt:** 239 bestanden, 4 übersprungen ([full-14175c4.txt](evidence/full-14175c4.txt)).
- **Quell- und Skalen-E2E:** technisch bestanden; der Produkt-E2E umfasst 30 Schritte und prüft Mehrquellen-/Vorschlags-/Entwurfszustände, Loop-Render, Batch-Start mit Schließen/Wiederöffnen, Abbruch ohne Wiederholen, Pfeiltasten-Quellenwechsel, Modal-/Bestätigungs-Tastensperre, Escape-Schließen, Wiedergabestopp, Sequenzstart, Endlos-Runden-Neuberechnung, Suche mit Unterstrich/Quellenangabe, Wiedergabeende ohne Leertasten-Neustart, Request-Vorschau-Invalidierung, manuelle Auflösung einer mehrdeutigen Zuordnung und Wellenform-Zoom ohne Auswahländerung; 500er-UI-Lauf p50 86 ms/p95 167 ms ([e2e-source-14175c4.txt](evidence/e2e-source-14175c4.txt), [scale500-14175c4.txt](evidence/scale500-14175c4.txt)).
- **UI-Zusatzproben:** 201er-Review-/Requests-Probe und Zoom-Probe bestanden; Zoom vor dem Fix ohne Wirkung, nach dem Fix mit Zoom bei unveränderter Auswahl ([ui-review-requests-14175c4.json](evidence/ui-review-requests-14175c4.json), [Fehlerprobe](evidence/ui-wave-zoom-before-14175c4.txt), [Nachprobe](evidence/ui-wave-zoom-after-14175c4.txt)).

## Nachweise (Entwicklung, kein Release)
- Ziel-Suite Exit 0, 28 passed ([target-14175c4.txt](evidence/target-14175c4.txt)); vollständige Suite nur in [QA.md](QA.md), nicht als Releasebeleg.
- Paket `out/Studio-Windows-x64-20261216-075200`: Manifest-SHA256 `b2b43ef191b74478a76ce9c5d767532e1ed2804024b3e9554462c1514c7df67f`, 5480 Dateien inkl. Manifest und Installer, 1169125255 Bytes, 5 Tool-Hashes geprüft ([package-14175c4.txt](evidence/package-14175c4.txt)).
- Neue private Testinstallation `../Studio-Test-20261216-075200` ([install-14175c4.txt](evidence/install-14175c4.txt)); die r2-Installation `../Foley Sound Studio` und die früheren Entwicklungsbuilds bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok` ([verify-14175c4.txt](evidence/verify-14175c4.txt)); Doctor Exit 0, `approved false`; Negativfall Exit 2.
- Installierter E2E Exit 0, 1 Test, 30 Schritte ([installed-14175c4.txt](evidence/installed-14175c4.txt)). Kein Hörtest.
- Installierter 201-Varianten-Export Exit 0, Vorschau 90,34 s, Export 169,23 s, 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-14175c4.json)). Das belegt die 15-Minuten-Grenze aus B28 auf diesem Build; es bleibt ein synchroner Aufruf ohne Fortschrittskanal.
- Benchmark: keine vollständige 100/500-Gesamtmessung; nur der UI-Skalenlauf und frühere kleine synthetische Messungen.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-14175c4.json](evidence/release-check-14175c4.json)).

## Offene Lücken
1. P0a offen: Lizenzinventar und Paketentscheidung `approved false` ([inventory-14175c4.txt](evidence/inventory-14175c4.txt)), Abschluss in [decisions.md](decisions.md).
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
