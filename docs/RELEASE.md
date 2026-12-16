# Release-Status – Foley Sound Studio

**Kein Release.** Kein Gate bestanden, keine Karte done, keine Freigabe. Stand 2026-12-16, Laufzeit-Commit `33c2da1d90a984fca75cbe172206d78980d57193`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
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
- **4 bestandene Kriterien:** T01 (101 identische Kopien, verschachtelter Ordner, Reimport), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-33c2da1.txt](evidence/target-33c2da1.txt), [studio-33c2da1-verify.json](evidence/studio-33c2da1-verify.json), [wal-33c2da1.txt](evidence/wal-33c2da1.txt)).
- **Doctor-Ablehnungen:** SQLite 3.49.1 ([reject-33c2da1-verify.json](evidence/reject-33c2da1-verify.json)); Runtime lehnt 3.51.1 und 3.51.2 in beiden Pfaden ab ([wal-33c2da1.txt](evidence/wal-33c2da1.txt)).
- **5 blocked:** T19, T46, T47, T49, T74. **97 not_run** ohne vollständigen Nachweis ([acceptance.json](acceptance.json)).
- **Fehlerkorrekturen:** B01–B66 am Quellstand behoben; Details im [Projektstand](../../PROJEKTSTAND.md). Neu in dieser Runde: B66, eine während der Vorschau geänderte Exporteinstellung ließ die alte Vorschau später als gültig erscheinen.
- **Desktop:** 32/32 Node-Tests, Typprüfung und Build grün ([desktop-33c2da1.txt](evidence/desktop-33c2da1.txt)).
- **Python gesamt:** 240 bestanden, 4 übersprungen; 244 gesammelt ([full-33c2da1.txt](evidence/full-33c2da1.txt)).
- **Quell- und Skalen-E2E:** technisch bestanden; der Produkt-E2E umfasst 35 Schritte; 500er-UI-Lauf p50 118 ms/p95 232 ms ([e2e-source-33c2da1.txt](evidence/e2e-source-33c2da1.txt), [scale500-33c2da1.txt](evidence/scale500-33c2da1.txt)).
- **UI-Zusatzproben:** 201er-Review-/Requests-Probe, Exportvorschau-Race (vorher alte Vorschau mit ZIP, nachher leer), Batch-Pause/Wiederöffnen/Fortsetzen/Abbruch und Close-Failure-Probe bestanden ([ui-review-requests-33c2da1.json](evidence/ui-review-requests-33c2da1.json), [Race vorher](evidence/ui-export-preview-race-before-33c2da1.json), [Race nachher](evidence/ui-export-preview-race-after-33c2da1.json), [Batch-Pause](evidence/ui-batch-pause-33c2da1.json), [Close-Failure](evidence/ui-close-failure-after-9d08883.txt)).

## Nachweise (Entwicklung, kein Release)
- Ziel-Suite Exit 0, 28 passed ([target-33c2da1.txt](evidence/target-33c2da1.txt)); vollständige Suite nur in [QA.md](QA.md), nicht als Releasebeleg.
- Paket `out/Studio-Windows-x64-20261216-121622`: Manifest-SHA256 `54e52e9f2e8d1c983015f7fd276aac7a83426ed98b3a7d106dd32bcabb88fcdc`, 5480 Dateien inkl. Manifest und Installer, 1169126012 Bytes, 5 Tool-Hashes geprüft ([package-33c2da1.txt](evidence/package-33c2da1.txt)).
- Neue private Testinstallation `../Studio-Test-20261216-121622` ([install-33c2da1.txt](evidence/install-33c2da1.txt)); die r2-Installation `../Foley Sound Studio` und die früheren Entwicklungsbuilds bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok` ([verify-33c2da1.txt](evidence/verify-33c2da1.txt)); Doctor Exit 0, `approved false`; Negativfall Exit 2.
- Installierter E2E Exit 0, 1 Test, 35 Schritte ([installed-33c2da1.txt](evidence/installed-33c2da1.txt)). Kein Hörtest.
- Installierter 201-Varianten-Export Exit 0, Vorschau 115,57 s, Export 220,24 s, 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-33c2da1.json)). Das belegt die 15-Minuten-Grenze aus B28 auf diesem Build; es bleibt ein synchroner Aufruf ohne Fortschrittskanal.
- Benchmark: keine vollständige 100/500-Gesamtmessung; nur der UI-Skalenlauf und frühere kleine synthetische Messungen.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-33c2da1.json](evidence/release-check-33c2da1.json)).

## Offene Lücken
1. P0a offen: Lizenzinventar und Paketentscheidung `approved false` ([inventory-33c2da1.txt](evidence/inventory-33c2da1.txt)), Abschluss in [decisions.md](decisions.md).
2. Formale P0/P1-Abnahme für G0 fehlt; G1 und G3 offen.
3. Vom Nutzer zurückgestellt: Hörtest, G2-Korpus, G4-Modell.
4. 97 not_run, 5 blocked; keine Clean-Windows- und Offline-Prüfung.
5. Die Dokumentations- und Evidenzdateien nach dem Laufzeit-Commit sind nicht erneut in das Paket gebaut; das Paket selbst ist über Commit und Manifest-Hash identifiziert.
6. T51 ist Versions- und Source-ID-Abgleich, kein vollständiges Security-Review.
7. Lange Importe und Exporte laufen weiterhin synchron; die Desktop-Grenze liegt seit B28 bei 15 Minuten pro Aufruf und ist kein Job-/Fortschrittsmodell.
8. Die Dialog-Sperre und Escape-Schließen blockieren globale Kürzel, ersetzen aber keine vollständige Fokusfalle; die Wiedergabestopp-Regel deckt Quellen-/Variantenwechsel, Ablehnen und Revisionen ab, keine darüber hinausgehenden Router-/Fokusfälle.
9. Ein paralleler E2E-Lauf zur vollen Python-Suite blieb an einer Warnungs-Checkbox im Vorschlagsdialog hängen; der isolierte Lauf bestand. Ursache nicht als Produktfehler bestätigt.

## Bedienung und Tests
Siehe [Anleitung](USER_GUIDE.md) und [Prüfbericht](QA.md).

## Gründe für ausbleibende Freigabe
1. P0a-Gate offen.
2. G0 nur technisch belegt, kein realer Hörtest.
3. G1-Recovery-Nachweis unvollständig.
4. Fehlende Performance- und Lizenznachweise für G5.
5. Keine Clean-Windows- und Offline-Prüfung.
