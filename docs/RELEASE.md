# Release-Status – Foley Sound Studio

**Kein Release.** Kein Gate bestanden, keine Karte done, keine Freigabe. Stand 2026-12-16, Laufzeit-Commit `d2d2a48818561a9054e0c11cf122fdddf767c470`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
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
- **4 bestandene Kriterien:** T01 (101 identische Kopien, verschachtelter Ordner, Reimport), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-d2d2a48.txt](evidence/target-d2d2a48.txt), [studio-d2d2a48-verify.json](evidence/studio-d2d2a48-verify.json), [wal-d2d2a48.txt](evidence/wal-d2d2a48.txt)).
- **Doctor-Ablehnungen:** SQLite 3.49.1 ([reject-d2d2a48-verify.json](evidence/reject-d2d2a48-verify.json)); Runtime lehnt 3.51.1 und 3.51.2 in beiden Pfaden ab ([wal-d2d2a48.txt](evidence/wal-d2d2a48.txt)).
- **5 blocked:** T19, T46, T47, T49, T74. **97 not_run** ohne vollständigen Nachweis ([acceptance.json](acceptance.json)).
- **Fehlerkorrekturen:** B01–B52 am Quellstand behoben, mit Regressionstests; Details im [Projektstand](../../PROJEKTSTAND.md). Neu in dieser Runde: B52, Escape schloss geöffnete Dialoge nicht.
- **Desktop:** 32/32 Node-Tests, Typprüfung und Build grün ([desktop-d2d2a48.txt](evidence/desktop-d2d2a48.txt)).
- **Python gesamt:** 239 bestanden, 4 übersprungen ([full-d2d2a48.txt](evidence/full-d2d2a48.txt)).
- **Quell- und Skalen-E2E:** technisch bestanden; der Produkt-E2E umfasst 25 Schritte und prüft Mehrquellen-/Vorschlags-/Entwurfszustände, Loop-Render, Batch-Start, Pfeiltasten-Quellenwechsel, Modal-/Bestätigungs-Tastensperre, Escape-Schließen, Wiedergabestopp bei neuer Revision/Ablehnen, Sequenzstart bei aktiver Variante, Endlos-Runden-Neuberechnung und Suche mit Unterstrich/Quellenangabe; 500er-UI-Lauf p50 70 ms/p95 117 ms ([e2e-source-d2d2a48.txt](evidence/e2e-source-d2d2a48.txt), [scale500-d2d2a48.txt](evidence/scale500-d2d2a48.txt)).
- **UI-Zusatzproben:** 201er-Review-/Requests-Probe und Escape-Probe für Vorschläge, Loop, Stapel, Aufträge und Bulk-Bestätigung bestanden ([ui-review-requests-d2d2a48.json](evidence/ui-review-requests-d2d2a48.json), [Escape-Probe](evidence/ui-escape-dialogs-d2d2a48.txt)).

## Nachweise (Entwicklung, kein Release)
- Ziel-Suite Exit 0, 28 passed ([target-d2d2a48.txt](evidence/target-d2d2a48.txt)); vollständige Suite nur in [QA.md](QA.md), nicht als Releasebeleg.
- Paket `out/Studio-Windows-x64-20261216-050442`: Manifest-SHA256 `228e363aeb65d357a3fc95260983056b6acf725943ca88cc8956d25302f6aa2f`, 5480 Dateien inkl. Manifest und Installer, 1169124926 Bytes, 5 Tool-Hashes geprüft ([package-d2d2a48.txt](evidence/package-d2d2a48.txt)).
- Neue private Testinstallation `../Studio-Test-20261216-050442` ([install-d2d2a48.txt](evidence/install-d2d2a48.txt)); die r2-Installation `../Foley Sound Studio` und die früheren Entwicklungsbuilds bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok` ([verify-d2d2a48.txt](evidence/verify-d2d2a48.txt)); Doctor Exit 0, `approved false`; Negativfall Exit 2.
- Installierter E2E Exit 0, 1 Test, 25 Schritte: technische Wiedergabe, Export, Mehrquellen-/Vorschlags-/Entwurfs-, Loop-/Batch-, Pfeiltasten-, Modal-/Bestätigungs-, Escape-, Wiedergabestopp-, Sequenzstart-, Endlos-Runden- und Suchschritte ([installed-d2d2a48.txt](evidence/installed-d2d2a48.txt)). Kein Hörtest.
- Installierter 201-Varianten-Export Exit 0, Vorschau 86,82 s, Export 164,27 s, 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-d2d2a48.json)). Das belegt die 15-Minuten-Grenze aus B28 auf diesem Build; es bleibt ein synchroner Aufruf ohne Fortschrittskanal.
- Benchmark: keine vollständige 100/500-Gesamtmessung; nur der UI-Skalenlauf und frühere kleine synthetische Messungen.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-d2d2a48.json](evidence/release-check-d2d2a48.json)).

## Offene Lücken
1. P0a offen: Lizenzinventar und Paketentscheidung `approved false` ([inventory-d2d2a48.txt](evidence/inventory-d2d2a48.txt)), Abschluss in [decisions.md](decisions.md).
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
