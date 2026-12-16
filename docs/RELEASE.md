# Release-Status – Foley Sound Studio

**Kein Release.** Kein Gate bestanden, keine Karte done, keine Freigabe. Stand 2026-12-16, Laufzeit-Commit `3e984220ddff98b85d4495bc5557f6a123c91c04`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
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
- **4 bestandene Kriterien:** T01 (101 identische Kopien, verschachtelter Ordner, Reimport), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-3e98422.txt](evidence/target-3e98422.txt), [studio-3e98422-verify.json](evidence/studio-3e98422-verify.json), [wal-3e98422.txt](evidence/wal-3e98422.txt)).
- **Doctor-Ablehnungen:** SQLite 3.49.1 ([reject-3e98422-verify.json](evidence/reject-3e98422-verify.json)); Runtime lehnt 3.51.1 und 3.51.2 in beiden Pfaden ab ([wal-3e98422.txt](evidence/wal-3e98422.txt)).
- **5 blocked:** T19, T46, T47, T49, T74. **97 not_run** ohne vollständigen Nachweis ([acceptance.json](acceptance.json)).
- **Fehlerkorrekturen:** B01–B68 am Quellstand behoben; Details im [Projektstand](../../PROJEKTSTAND.md). Neu in dieser Runde: B68, der Exportdialog bietet nach einem unterbrochenen Export jetzt Abschließen oder Zurückrollen an. **B69 ist offen:** Ein Voll-Export mit vorhandener Baseline endet bei unverändertem Bestand mit `NOTHING_TO_EXPORT`.
- **Desktop:** 32/32 Node-Tests, Typprüfung und Build grün ([desktop-3e98422.txt](evidence/desktop-3e98422.txt)).
- **Python gesamt:** 240 bestanden, 4 übersprungen; 244 gesammelt ([full-3e98422.txt](evidence/full-3e98422.txt)).
- **Quell- und Skalen-E2E:** technisch bestanden; der Produkt-E2E umfasst 35 Schritte; 500er-UI-Lauf p50 109 ms/p95 193 ms ([e2e-source-3e98422.txt](evidence/e2e-source-3e98422.txt), [scale500-3e98422.txt](evidence/scale500-3e98422.txt)).
- **UI-Zusatzproben:** 201er-Review-/Requests-Probe und Recovery-Proben (vorher kein Angebot, nachher Abschluss und Zurückrollen mit anschließender Delta-Wiederverwendung) bestanden ([ui-review-requests-3e98422.json](evidence/ui-review-requests-3e98422.json), [Recovery vorher](evidence/ui-export-recovery-before-3e98422.json), [Abschluss](evidence/ui-export-recovery-finish-3e98422.json), [Zurückrollen](evidence/ui-export-recovery-rollback-3e98422.json)).

## Nachweise (Entwicklung, kein Release)
- Ziel-Suite Exit 0, 28 passed ([target-3e98422.txt](evidence/target-3e98422.txt)); vollständige Suite nur in [QA.md](QA.md), nicht als Releasebeleg.
- Paket `out/Studio-Windows-x64-20261216-142134`: Manifest-SHA256 `322602af541214105f926bd77417cd5763a1ec1f5dea7dcd2ecc2253c41bba47`, 5480 Dateien inkl. Manifest und Installer, 1169129329 Bytes, 5 Tool-Hashes geprüft ([package-3e98422.txt](evidence/package-3e98422.txt)).
- Neue private Testinstallation `../Studio-Test-20261216-142134` ([install-3e98422.txt](evidence/install-3e98422.txt)); die r2-Installation `../Foley Sound Studio` und die früheren Entwicklungsbuilds bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok` ([verify-3e98422.txt](evidence/verify-3e98422.txt)); Doctor Exit 0, `approved false`; Negativfall Exit 2.
- Installierter E2E Exit 0, 1 Test, 35 Schritte ([installed-3e98422.txt](evidence/installed-3e98422.txt)). Kein Hörtest.
- Installierter 201-Varianten-Export Exit 0, Vorschau 378,40 s, Export 519,28 s (zusammen 897,68 s), 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-3e98422.json)). Beide RPC-Aufrufe liegen unter der 15-Minuten-Grenze; der Gesamtlauf ist nahe an 900 s, und es bleibt ein synchroner Aufruf ohne Fortschrittskanal. Ein erster Probeversuch brach nach 300 s Preview-Wartezeit ab und wurde mit längerer Wartezeit wiederholt; kein Produktfehler.
- Benchmark: keine vollständige 100/500-Gesamtmessung; nur der UI-Skalenlauf und frühere kleine synthetische Messungen.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-3e98422.json](evidence/release-check-3e98422.json)).

## Offene Lücken
1. **B69 (offen):** `delivery.preview` klassifiziert auch bei `mode=full` gegen die Baseline; ein bewusst angeforderten Voll-Export nach vorhandener Baseline endet mit `NOTHING_TO_EXPORT` und lässt unveränderte Varianten aus. Der Masterplan verlangt, dass ein Voll-Export erlaubt bleibt. In Folder/ZIP und Managed untersuchen und mit Tests beheben.
2. P0a offen: Lizenzinventar und Paketentscheidung `approved false` ([inventory-3e98422.txt](evidence/inventory-3e98422.txt)), Abschluss in [decisions.md](decisions.md).
3. Formale P0/P1-Abnahme für G0 fehlt; G1 und G3 offen.
4. Vom Nutzer zurückgestellt: Hörtest, G2-Korpus, G4-Modell.
5. 97 not_run, 5 blocked; keine Clean-Windows- und Offline-Prüfung.
6. Die Dokumentations- und Evidenzdateien nach dem Laufzeit-Commit sind nicht erneut in das Paket gebaut; das Paket selbst ist über Commit und Manifest-Hash identifiziert.
7. T51 ist Versions- und Source-ID-Abgleich, kein vollständiges Security-Review.
8. Lange Importe und Exporte laufen weiterhin synchron; die Desktop-Grenze liegt seit B28 bei 15 Minuten pro Aufruf und ist kein Job-/Fortschrittsmodell. Der 201er-Lauf lag mit Vorschau und Export zusammen bei 897,68 s.
9. Die Dialog-Sperre und Escape-Schließen blockieren globale Kürzel, ersetzen aber keine vollständige Fokusfalle; die Wiedergabestopp-Regel deckt Quellen-/Variantenwechsel, Ablehnen und Revisionen ab, keine darüber hinausgehenden Router-/Fokusfälle.
10. Ein paralleler E2E-Lauf zur vollen Python-Suite blieb an einer Warnungs-Checkbox im Vorschlagsdialog hängen; die isolierten Läufe bestanden. Ursache nicht als Produktfehler bestätigt.
11. Die Managed-Recovery ist im Dialog über Ziel- und Arbeitsverzeichnis-Token verdrahtet, aber nicht mit einem Crash-Fixture end-to-end getestet.

## Bedienung und Tests
Siehe [Anleitung](USER_GUIDE.md) und [Prüfbericht](QA.md).

## Gründe für ausbleibende Freigabe
1. P0a-Gate offen.
2. G0 nur technisch belegt, kein realer Hörtest.
3. G1-Recovery-Nachweis unvollständig.
4. Fehlende Performance- und Lizenznachweise für G5.
5. Keine Clean-Windows- und Offline-Prüfung.
6. Offener Engine-Befund B69 beim Voll-Export mit Baseline.
