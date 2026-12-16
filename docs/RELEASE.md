# Release-Status – Foley Sound Studio

**Kein Release.** Kein Gate bestanden, keine Karte done, keine Freigabe. Stand 2026-12-16, Laufzeit-Commit `52cd8ab7f40aa6e519be90424a24e2c85de9621d`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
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
- **4 bestandene Kriterien:** T01 (101 identische Kopien, verschachtelter Ordner, Reimport), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-52cd8ab.txt](evidence/target-52cd8ab.txt), [studio-52cd8ab-verify.json](evidence/studio-52cd8ab-verify.json), [wal-52cd8ab.txt](evidence/wal-52cd8ab.txt)).
- **Doctor-Ablehnungen:** SQLite 3.49.1 ([reject-52cd8ab-verify.json](evidence/reject-52cd8ab-verify.json)); Runtime lehnt 3.51.1 und 3.51.2 in beiden Pfaden ab ([wal-52cd8ab.txt](evidence/wal-52cd8ab.txt)).
- **5 blocked:** T19, T46, T47, T49, T74. **97 not_run** ohne vollständigen Nachweis ([acceptance.json](acceptance.json)).
- **Fehlerkorrekturen:** B01–B63 am Quellstand behoben, mit Regressionstests; Details im [Projektstand](../../PROJEKTSTAND.md). Neu in dieser Runde: B63, Loop-Vorschlag blieb nach manuellen Änderungen mit alten Kennwerten sichtbar.
- **Desktop:** 32/32 Node-Tests, Typprüfung und Build grün ([desktop-52cd8ab.txt](evidence/desktop-52cd8ab.txt)).
- **Python gesamt:** 240 bestanden, 4 übersprungen; 244 gesammelt ([full-52cd8ab.txt](evidence/full-52cd8ab.txt)).
- **Quell- und Skalen-E2E:** technisch bestanden; der Produkt-E2E umfasst 34 Schritte und prüft zusätzlich die Invalidierung des Loop-Vorschlags nach manuellen Änderungen; 500er-UI-Lauf p50 104 ms/p95 225 ms ([e2e-source-52cd8ab.txt](evidence/e2e-source-52cd8ab.txt), [scale500-52cd8ab.txt](evidence/scale500-52cd8ab.txt)).
- **UI-Zusatzproben:** 201er-Review-/Requests-Probe und Loop-Vorschlagsprobe bestanden; vor dem Fix blieb der alte Vorschlag sichtbar, nach dem Fix ist er ausgeblendet ([ui-review-requests-52cd8ab.json](evidence/ui-review-requests-52cd8ab.json), [Fehlerprobe](evidence/ui-loop-proposal-stale-before-52cd8ab.txt), [Nachprobe](evidence/ui-loop-proposal-stale-after-52cd8ab.txt)).

## Nachweise (Entwicklung, kein Release)
- Ziel-Suite Exit 0, 28 passed ([target-52cd8ab.txt](evidence/target-52cd8ab.txt)); vollständige Suite nur in [QA.md](QA.md), nicht als Releasebeleg.
- Paket `out/Studio-Windows-x64-20261216-095253`: Manifest-SHA256 `e8a3707c07b469e6872cf5ce75040b4583c03a181cd3349d5711ac8dcd8a96f7`, 5480 Dateien inkl. Manifest und Installer, 1169125714 Bytes, 5 Tool-Hashes geprüft ([package-52cd8ab.txt](evidence/package-52cd8ab.txt)).
- Neue private Testinstallation `../Studio-Test-20261216-095253` ([install-52cd8ab.txt](evidence/install-52cd8ab.txt)); die r2-Installation `../Foley Sound Studio` und die früheren Entwicklungsbuilds bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok` ([verify-52cd8ab.txt](evidence/verify-52cd8ab.txt)); Doctor Exit 0, `approved false`; Negativfall Exit 2.
- Installierter E2E Exit 0, 1 Test, 34 Schritte ([installed-52cd8ab.txt](evidence/installed-52cd8ab.txt)). Kein Hörtest.
- Installierter 201-Varianten-Export Exit 0, Vorschau 198,40 s, Export 336,66 s, 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-52cd8ab.json)). Das belegt die 15-Minuten-Grenze aus B28 auf diesem Build; es bleibt ein synchroner Aufruf ohne Fortschrittskanal.
- Benchmark: keine vollständige 100/500-Gesamtmessung; nur der UI-Skalenlauf und frühere kleine synthetische Messungen.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-52cd8ab.json](evidence/release-check-52cd8ab.json)).

## Offene Lücken
1. P0a offen: Lizenzinventar und Paketentscheidung `approved false` ([inventory-52cd8ab.txt](evidence/inventory-52cd8ab.txt)), Abschluss in [decisions.md](decisions.md).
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
