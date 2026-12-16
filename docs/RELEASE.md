# Release-Status – Foley Sound Studio

**Kein Release.** Kein Gate bestanden, keine Karte done, keine Freigabe. Stand 2026-12-16, Laufzeit-Commit `8c0b05472defed972b1d8fe798e3077fdaecb26e`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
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
- **4 bestandene Kriterien:** T01 (101 identische Kopien, verschachtelter Ordner, Reimport), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-8c0b054.txt](evidence/target-8c0b054.txt), [studio-8c0b054-verify.json](evidence/studio-8c0b054-verify.json), [wal-8c0b054.txt](evidence/wal-8c0b054.txt)).
- **Doctor-Ablehnungen:** SQLite 3.49.1 ([reject-8c0b054-verify.json](evidence/reject-8c0b054-verify.json)); Runtime lehnt 3.51.1 und 3.51.2 in beiden Pfaden ab ([wal-8c0b054.txt](evidence/wal-8c0b054.txt)).
- **5 blocked:** T19, T46, T47, T49, T74. **97 not_run** ohne vollständigen Nachweis ([acceptance.json](acceptance.json)).
- **Fehlerkorrekturen:** B01–B70 am Quellstand behoben; Details im [Projektstand](../../PROJEKTSTAND.md). Neu in dieser Runde: B70, bei Ordnern/ZIP gibt es nur noch die zustandsbasierte Aktion **Unterbrochenen Export auflösen**; Managed behält die echte Auswahl Abschließen/Zurückrollen.
- **Managed-Recovery:** Zwei neue Engine-Tests für Abschluss und Zurückrollen eines simulierten Managed-Absturzes; Managed-UI-Probe mit Ziel-/Arbeitsverzeichnis-Token bestanden ([Log](evidence/managed-recovery-tests-8c0b054.txt), [Bericht](evidence/ui-managed-recovery-8c0b054.json)).
- **Desktop:** 32/32 Node-Tests, Typprüfung und Build grün ([desktop-8c0b054.txt](evidence/desktop-8c0b054.txt)).
- **Python gesamt:** 249 gesammelt, 245 bestanden, 4 übersprungen ([full-8c0b054.txt](evidence/full-8c0b054.txt)).
- **Quell- und Skalen-E2E:** technisch bestanden; der Produkt-E2E umfasst 35 Schritte; 500er-UI-Lauf p50 103 ms/p95 198 ms ([e2e-source-8c0b054.txt](evidence/e2e-source-8c0b054.txt), [scale500-8c0b054.txt](evidence/scale500-8c0b054.txt)).
- **UI-Zusatzproben:** 201er-Review-/Requests-Probe; Ordner-Recovery mit Auflösen (gültiger Endstand → übernommen; fehlender Endstand → zurückgerollt) mit anschließendem Voll-Export; Managed-Recovery-UI-Probe ([ui-review-requests-8c0b054.json](evidence/ui-review-requests-8c0b054.json), [Abschluss](evidence/ui-recovery-finish-8c0b054.json), [Zurückrollen](evidence/ui-recovery-rollback-8c0b054.json), [Managed](evidence/ui-managed-recovery-8c0b054.json)).

## Nachweise (Entwicklung, kein Release)
- Ziel-Suite Exit 0, 28 passed ([target-8c0b054.txt](evidence/target-8c0b054.txt)); vollständige Suite nur in [QA.md](QA.md), nicht als Releasebeleg.
- Paket `out/Studio-Windows-x64-20261216-155348`: Manifest-SHA256 `42fc3e12a3ab82b201b8f7271dd7df40450e5cd21b67c3b649b67e35de1f03c9`, 5480 Dateien inkl. Manifest und Installer, 1169130382 Bytes, 5 Tool-Hashes geprüft ([package-8c0b054.txt](evidence/package-8c0b054.txt)).
- Neue private Testinstallation `../Studio-Test-20261216-155348` ([install-8c0b054.txt](evidence/install-8c0b054.txt)); die r2-Installation `../Foley Sound Studio` und die früheren Entwicklungsbuilds bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok` ([verify-8c0b054.txt](evidence/verify-8c0b054.txt)); Doctor Exit 0, `approved false`; Negativfall Exit 2.
- Installierter E2E Exit 0, 1 Test, 35 Schritte ([installed-8c0b054.txt](evidence/installed-8c0b054.txt)). Kein Hörtest.
- Installierter 201-Varianten-Export Exit 0, Vorschau 142,23 s, Export 265,97 s, 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-8c0b054.json)). Beide RPC-Aufrufe liegen unter der 15-Minuten-Grenze; es bleibt ein synchroner Aufruf ohne Fortschrittskanal.
- Benchmark: keine vollständige 100/500-Gesamtmessung; nur der UI-Skalenlauf und frühere kleine synthetische Messungen.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-8c0b054.json](evidence/release-check-8c0b054.json)).

## Offene Lücken
1. P0a offen: Lizenzinventar und Paketentscheidung `approved false` ([inventory-8c0b054.txt](evidence/inventory-8c0b054.txt)), Abschluss in [decisions.md](decisions.md).
2. Formale P0/P1-Abnahme für G0 fehlt; G1 und G3 offen.
3. Vom Nutzer zurückgestellt: Hörtest, G2-Korpus, G4-Modell.
4. 97 not_run, 5 blocked; keine Clean-Windows- und Offline-Prüfung.
5. Die Dokumentations- und Evidenzdateien nach dem Laufzeit-Commit sind nicht erneut in das Paket gebaut; das Paket selbst ist über Commit und Manifest-Hash identifiziert.
6. T51 ist Versions- und Source-ID-Abgleich, kein vollständiges Security-Review.
7. Lange Importe und Exporte laufen weiterhin synchron; die Desktop-Grenze liegt seit B28 bei 15 Minuten pro Aufruf und ist kein Job-/Fortschrittsmodell.
8. Die Dialog-Sperre und Escape-Schließen blockieren globale Kürzel, ersetzen aber keine vollständige Fokusfalle; die Wiedergabestopp-Regel deckt Quellen-/Variantenwechsel, Ablehnen und Revisionen ab, keine darüber hinausgehenden Router-/Fokusfälle.
9. Ein paralleler E2E-Lauf zur vollen Python-Suite blieb in einer Vorrunde an einer Warnungs-Checkbox im Vorschlagsdialog hängen; die isolierten Läufe bestanden. Ursache nicht als Produktfehler bestätigt.
10. Offener Prüfpunkt Recovery-Zwischenzustand: Für Ordner/ZIP mit gültigem Staging und fehlendem Endstand liefert `recover_target` die Aktion `publish_after_guard`; der öffentliche Recovery-Aufruf normalisiert den Fall zu `invalid` und bietet kein kontrolliertes Veröffentlichen oder Verwerfen. Aus dem Code abgeleitet, noch nicht mit Fixture belegt.

## Bedienung und Tests
Siehe [Anleitung](USER_GUIDE.md) und [Prüfbericht](QA.md).

## Gründe für ausbleibende Freigabe
1. P0a-Gate offen.
2. G0 nur technisch belegt, kein realer Hörtest.
3. G1-Recovery-Nachweis unvollständig.
4. Fehlende Performance- und Lizenznachweise für G5.
5. Keine Clean-Windows- und Offline-Prüfung.
