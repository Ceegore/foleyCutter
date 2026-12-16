# Release-Status – Foley Sound Studio

**Kein Release.** Kein Gate bestanden, keine Karte done, keine Freigabe. Stand 2026-12-16, Laufzeit-Commit `02eb2dfac85825df3b63f5c3808ed2a0183f5d2d`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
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
- **4 bestandene Kriterien:** T01 (101 identische Kopien, verschachtelter Ordner, Reimport), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-02eb2df.txt](evidence/target-02eb2df.txt), [studio-02eb2df-verify.json](evidence/studio-02eb2df-verify.json), [wal-02eb2df.txt](evidence/wal-02eb2df.txt)).
- **Doctor-Ablehnungen:** SQLite 3.49.1 ([reject-02eb2df-verify.json](evidence/reject-02eb2df-verify.json)); Runtime lehnt 3.51.1 und 3.51.2 in beiden Pfaden ab ([wal-02eb2df.txt](evidence/wal-02eb2df.txt)).
- **5 blocked:** T19, T46, T47, T49, T74. **97 not_run** ohne vollständigen Nachweis ([acceptance.json](acceptance.json)).
- **Fehlerkorrekturen:** B01–B69 am Quellstand behoben; Details im [Projektstand](../../PROJEKTSTAND.md). Neu in dieser Runde: B69, Voll-Exporte bei Ordnern und ZIP liefern nach einer Baseline wieder die vollständige Auswahl; Managed meldet ohne Änderungen `no_changes`.
- **Desktop:** 32/32 Node-Tests, Typprüfung und Build grün ([desktop-02eb2df.txt](evidence/desktop-02eb2df.txt)).
- **Python gesamt:** 247 gesammelt, 243 bestanden, 4 übersprungen ([full-02eb2df.txt](evidence/full-02eb2df.txt)). Die Export-Suite (Ordner/ZIP/Managed) besteht mit 20/20 ([Log](evidence/export-tests-02eb2df.txt)).
- **Quell- und Skalen-E2E:** technisch bestanden; der Produkt-E2E umfasst 35 Schritte; 500er-UI-Lauf p50 114 ms/p95 196 ms ([e2e-source-02eb2df.txt](evidence/e2e-source-02eb2df.txt), [scale500-02eb2df.txt](evidence/scale500-02eb2df.txt)).
- **UI-Zusatzproben:** 201er-Review-/Requests-Probe und Recovery-Proben mit anschließendem Voll-Export (Abschluss und Zurückrollen) bestanden ([ui-review-requests-02eb2df.json](evidence/ui-review-requests-02eb2df.json), [Abschluss](evidence/ui-export-recovery-finish-full-02eb2df.json), [Zurückrollen](evidence/ui-export-recovery-rollback-full-02eb2df.json)).

## Nachweise (Entwicklung, kein Release)
- Ziel-Suite Exit 0, 28 passed ([target-02eb2df.txt](evidence/target-02eb2df.txt)); vollständige Suite nur in [QA.md](QA.md), nicht als Releasebeleg.
- Paket `out/Studio-Windows-x64-20261216-151535`: Manifest-SHA256 `cc88f387eaea62ca9fd0fec820c360ebb5c7d8549347105f19490846d4bf970e`, 5480 Dateien inkl. Manifest und Installer, 1169129653 Bytes, 5 Tool-Hashes geprüft ([package-02eb2df.txt](evidence/package-02eb2df.txt)).
- Neue private Testinstallation `../Studio-Test-20261216-151535` ([install-02eb2df.txt](evidence/install-02eb2df.txt)); die r2-Installation `../Foley Sound Studio` und die früheren Entwicklungsbuilds bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok` ([verify-02eb2df.txt](evidence/verify-02eb2df.txt)); Doctor Exit 0, `approved false`; Negativfall Exit 2.
- Installierter E2E Exit 0, 1 Test, 35 Schritte ([installed-02eb2df.txt](evidence/installed-02eb2df.txt)). Kein Hörtest.
- Installierter 201-Varianten-Export Exit 0, Vorschau 145,85 s, Export 269,35 s, 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-02eb2df.json)). Beide RPC-Aufrufe liegen unter der 15-Minuten-Grenze; es bleibt ein synchroner Aufruf ohne Fortschrittskanal.
- Benchmark: keine vollständige 100/500-Gesamtmessung; nur der UI-Skalenlauf und frühere kleine synthetische Messungen.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-02eb2df.json](evidence/release-check-02eb2df.json)).

## Offene Lücken
1. P0a offen: Lizenzinventar und Paketentscheidung `approved false` ([inventory-02eb2df.txt](evidence/inventory-02eb2df.txt)), Abschluss in [decisions.md](decisions.md).
2. Formale P0/P1-Abnahme für G0 fehlt; G1 und G3 offen.
3. Vom Nutzer zurückgestellt: Hörtest, G2-Korpus, G4-Modell.
4. 97 not_run, 5 blocked; keine Clean-Windows- und Offline-Prüfung.
5. Die Dokumentations- und Evidenzdateien nach dem Laufzeit-Commit sind nicht erneut in das Paket gebaut; das Paket selbst ist über Commit und Manifest-Hash identifiziert.
6. T51 ist Versions- und Source-ID-Abgleich, kein vollständiges Security-Review.
7. Lange Importe und Exporte laufen weiterhin synchron; die Desktop-Grenze liegt seit B28 bei 15 Minuten pro Aufruf und ist kein Job-/Fortschrittsmodell.
8. Die Dialog-Sperre und Escape-Schließen blockieren globale Kürzel, ersetzen aber keine vollständige Fokusfalle; die Wiedergabestopp-Regel deckt Quellen-/Variantenwechsel, Ablehnen und Revisionen ab, keine darüber hinausgehenden Router-/Fokusfälle.
9. Die Managed-Recovery ist im Dialog über Ziel- und Arbeitsverzeichnis-Token verdrahtet, aber nicht mit einem Crash-Fixture end-to-end getestet.
10. Ein paralleler E2E-Lauf zur vollen Python-Suite blieb in einer Vorrunde an einer Warnungs-Checkbox im Vorschlagsdialog hängen; die isolierten Läufe bestanden. Ursache nicht als Produktfehler bestätigt.

## Bedienung und Tests
Siehe [Anleitung](USER_GUIDE.md) und [Prüfbericht](QA.md).

## Gründe für ausbleibende Freigabe
1. P0a-Gate offen.
2. G0 nur technisch belegt, kein realer Hörtest.
3. G1-Recovery-Nachweis unvollständig.
4. Fehlende Performance- und Lizenznachweise für G5.
5. Keine Clean-Windows- und Offline-Prüfung.
