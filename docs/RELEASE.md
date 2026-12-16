# Release-Status – Foley Sound Studio

**Kein Release.** Kein Gate bestanden, keine Karte done, keine Freigabe. Stand 2026-12-16, Laufzeit-Commit `37cd937b5f284e52d66a0409e1e1071a23d00f7d`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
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
- **4 bestandene Kriterien:** T01 (101 identische Kopien, verschachtelter Ordner, Reimport), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-37cd937.txt](evidence/target-37cd937.txt), [studio-37cd937-verify.json](evidence/studio-37cd937-verify.json), [wal-37cd937.txt](evidence/wal-37cd937.txt)).
- **Doctor-Ablehnungen:** SQLite 3.49.1 ([reject-37cd937-verify.json](evidence/reject-37cd937-verify.json)); Runtime lehnt 3.51.1 und 3.51.2 in beiden Pfaden ab ([wal-37cd937.txt](evidence/wal-37cd937.txt)).
- **5 blocked:** T19, T46, T47, T49, T74. **97 not_run** ohne vollständigen Nachweis ([acceptance.json](acceptance.json)).
- **Fehlerkorrekturen:** B01–B67 am Quellstand behoben; Details im [Projektstand](../../PROJEKTSTAND.md). Neu in dieser Runde: B67, ZIP-Namensvalidierung der UI war schwächer als die Engine.
- **Desktop:** 32/32 Node-Tests, Typprüfung und Build grün ([desktop-37cd937.txt](evidence/desktop-37cd937.txt)).
- **Python gesamt:** 240 bestanden, 4 übersprungen; 244 gesammelt ([full-37cd937.txt](evidence/full-37cd937.txt)).
- **Quell- und Skalen-E2E:** technisch bestanden; der Produkt-E2E umfasst 35 Schritte; 500er-UI-Lauf p50 131 ms/p95 224 ms ([e2e-source-37cd937.txt](evidence/e2e-source-37cd937.txt), [scale500-37cd937.txt](evidence/scale500-37cd937.txt)).
- **UI-Zusatzproben:** 201er-Review-/Requests-Probe und ZIP-Namensprobe (vorher ungültiger Name mit Vorschau und `BAD_ZIP_NAME`, nachher deaktiviert mit Hinweis) bestanden ([ui-review-requests-37cd937.json](evidence/ui-review-requests-37cd937.json), [ZIP vorher](evidence/ui-zip-name-probe-before-37cd937.json), [ZIP nachher](evidence/ui-zip-name-probe-after-37cd937.json)).

## Nachweise (Entwicklung, kein Release)
- Ziel-Suite Exit 0, 28 passed ([target-37cd937.txt](evidence/target-37cd937.txt)); vollständige Suite nur in [QA.md](QA.md), nicht als Releasebeleg.
- Paket `out/Studio-Windows-x64-20261216-131233`: Manifest-SHA256 `c9940e8a39f35111673a3653c447b427fc6b9456b9970443bfd16cfa0bf827be`, 5480 Dateien inkl. Manifest und Installer, 1169126595 Bytes, 5 Tool-Hashes geprüft ([package-37cd937.txt](evidence/package-37cd937.txt)).
- Neue private Testinstallation `../Studio-Test-20261216-131233` ([install-37cd937.txt](evidence/install-37cd937.txt)); die r2-Installation `../Foley Sound Studio` und die früheren Entwicklungsbuilds bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok` ([verify-37cd937.txt](evidence/verify-37cd937.txt)); Doctor Exit 0, `approved false`; Negativfall Exit 2.
- Installierter E2E Exit 0, 1 Test, 35 Schritte ([installed-37cd937.txt](evidence/installed-37cd937.txt)). Kein Hörtest.
- Installierter 201-Varianten-Export Exit 0, Vorschau 278,64 s, Export 524,70 s, 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-37cd937.json)). Beide RPC-Aufrufe zusammen dauern 803,34 s; das belegt die 15-Minuten-Grenze aus B28 auf diesem Build, bleibt aber ein synchroner Aufruf ohne Fortschrittskanal und liegt nahe an der Grenze.
- Benchmark: keine vollständige 100/500-Gesamtmessung; nur der UI-Skalenlauf und frühere kleine synthetische Messungen.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-37cd937.json](evidence/release-check-37cd937.json)).

## Offene Lücken
1. P0a offen: Lizenzinventar und Paketentscheidung `approved false` ([inventory-37cd937.txt](evidence/inventory-37cd937.txt)), Abschluss in [decisions.md](decisions.md).
2. Formale P0/P1-Abnahme für G0 fehlt; G1 und G3 offen.
3. Vom Nutzer zurückgestellt: Hörtest, G2-Korpus, G4-Modell.
4. 97 not_run, 5 blocked; keine Clean-Windows- und Offline-Prüfung.
5. Die Dokumentations- und Evidenzdateien nach dem Laufzeit-Commit sind nicht erneut in das Paket gebaut; das Paket selbst ist über Commit und Manifest-Hash identifiziert.
6. T51 ist Versions- und Source-ID-Abgleich, kein vollständiges Security-Review.
7. Lange Importe und Exporte laufen weiterhin synchron; die Desktop-Grenze liegt seit B28 bei 15 Minuten pro Aufruf und ist kein Job-/Fortschrittsmodell. Der 201er-Export lag mit Vorschau und Export zusammen bei 803 s.
8. Die Dialog-Sperre und Escape-Schließen blockieren globale Kürzel, ersetzen aber keine vollständige Fokusfalle; die Wiedergabestopp-Regel deckt Quellen-/Variantenwechsel, Ablehnen und Revisionen ab, keine darüber hinausgehenden Router-/Fokusfälle.
9. Ein paralleler E2E-Lauf zur vollen Python-Suite blieb an einer Warnungs-Checkbox im Vorschlagsdialog hängen; die isolierten Läufe bestanden. Ursache nicht als Produktfehler bestätigt.
10. Nach einem Export-Absturz blockiert ein offener Delivery-Intent das erneute Exportieren an dasselbe Ziel mit `DELIVERY_PENDING`; die Anleitung empfiehlt das derzeit fälschlich, und eine UI-Recovery fehlt. Als nächster Doku-/UI-Punkt vorgemerkt.

## Bedienung und Tests
Siehe [Anleitung](USER_GUIDE.md) und [Prüfbericht](QA.md).

## Gründe für ausbleibende Freigabe
1. P0a-Gate offen.
2. G0 nur technisch belegt, kein realer Hörtest.
3. G1-Recovery-Nachweis unvollständig.
4. Fehlende Performance- und Lizenznachweise für G5.
5. Keine Clean-Windows- und Offline-Prüfung.
