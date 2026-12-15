# Release-Status – Foley Sound Studio

**Kein Release.** Kein Gate bestanden, keine Karte done, keine Freigabe. Stand 2026-12-15, Laufzeit-Commit `98d0766781462db0f5f3dd2f13eca5ce2a27caa5`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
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
- **4 bestandene Kriterien:** T01 (101 identische Kopien, verschachtelter Ordner, Reimport), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-98d0766.txt](evidence/target-98d0766.txt), [studio-98d0766-verify.json](evidence/studio-98d0766-verify.json), [wal-98d0766.txt](evidence/wal-98d0766.txt)).
- **Doctor-Ablehnungen:** SQLite 3.49.1 ([reject-98d0766-verify.json](evidence/reject-98d0766-verify.json)); Runtime lehnt 3.51.1 und 3.51.2 in beiden Pfaden ab ([wal-98d0766.txt](evidence/wal-98d0766.txt)).
- **5 blocked:** T19, T46, T47, T49, T74. **97 not_run** ohne vollständigen Nachweis ([acceptance.json](acceptance.json)).
- **Fehlerkorrekturen:** B01–B33 am Quellstand behoben, mit Regressionstests; Details im [Projektstand](../../PROJEKTSTAND.md).
- **Desktop:** 32/32 Node-Tests, Typprüfung und Build grün ([desktop-98d0766.txt](evidence/desktop-98d0766.txt)).
- **Python gesamt:** 238 bestanden, 4 übersprungen ([full-98d0766.txt](evidence/full-98d0766.txt)).
- **Quell- und Skalen-E2E:** technisch bestanden, 500er-UI-Lauf p50 85 ms/p95 125 ms ([e2e-source-98d0766.txt](evidence/e2e-source-98d0766.txt), [scale500-98d0766.txt](evidence/scale500-98d0766.txt)).
- **UI-Zusatzproben:** 201 Varianten (Review, Tastatur A/D/S, Bulk/Undo, Aufträge, Markdown, manuelle Zuordnung, Namenspagination), Stapelverlauf mit 61 Einträgen und Teilrender eines 24.000-Frame-Ausschnitts ([ui-review-requests-98d0766.json](evidence/ui-review-requests-98d0766.json), [ui-batch-history-98d0766.json](evidence/ui-batch-history-98d0766.json), [ui-render-probe-98d0766.json](evidence/ui-render-probe-98d0766.json)).

## Nachweise (Entwicklung, kein Release)
- Ziel-Suite Exit 0, 28 passed ([target-98d0766.txt](evidence/target-98d0766.txt)); vollständige Suite nur in [QA.md](QA.md), nicht als Releasebeleg.
- Paket `out/Studio-Windows-x64-20261215-234820`: Manifest-SHA256 `2204c9f00e0ab72128eb7d8b92f6d425804f91b35f67f4af6035743297462e81`, 5480 Dateien inkl. Manifest und Installer, 1169121824 Bytes, 5 Tool-Hashes geprüft ([package-98d0766.txt](evidence/package-98d0766.txt)).
- Neue private Testinstallation `../Studio-Test-20261215-234820` ([install-98d0766.txt](evidence/install-98d0766.txt)); die r2-Installation `../Foley Sound Studio` und der frühere Entwicklungsbuild bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok` ([verify-98d0766.txt](evidence/verify-98d0766.txt)); Doctor Exit 0, `approved false`; Negativfall Exit 2.
- Installierter E2E Exit 0, 1 Test, 11 Schritte: nur technische Wiedergabe und Export ([installed-98d0766.txt](evidence/installed-98d0766.txt)). Kein Hörtest.
- Benchmark: keine vollständige 100/500-Gesamtmessung; nur der UI-Skalenlauf und frühere kleine synthetische Messungen.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-98d0766.json](evidence/release-check-98d0766.json)).

## Offene Lücken
1. P0a offen: Lizenzinventar und Paketentscheidung `approved false` ([inventory-98d0766.txt](evidence/inventory-98d0766.txt)), Abschluss in [decisions.md](decisions.md).
2. Formale P0/P1-Abnahme für G0 fehlt; G1 und G3 offen.
3. Vom Nutzer zurückgestellt: Hörtest, G2-Korpus, G4-Modell.
4. 97 not_run, 5 blocked; keine Clean-Windows- und Offline-Prüfung.
5. Die Dokumentations- und Evidenzdateien nach dem Laufzeit-Commit sind nicht erneut in das Paket gebaut; das Paket selbst ist über Commit und Manifest-Hash identifiziert.
6. T51 ist Versions- und Source-ID-Abgleich, kein vollständiges Security-Review.
7. Lange Importe und Exporte laufen weiterhin synchron; die Desktop-Grenze liegt seit B28 bei 15 Minuten pro Aufruf und ist kein Job-/Fortschrittsmodell.

## Bedienung und Tests
Siehe [Anleitung](USER_GUIDE.md) und [Prüfbericht](QA.md).

## Gründe für ausbleibende Freigabe
1. P0a-Gate offen.
2. G0 nur technisch belegt, kein realer Hörtest.
3. G1-Recovery-Nachweis unvollständig.
4. Fehlende Performance- und Lizenznachweise für G5.
5. Keine Clean-Windows- und Offline-Prüfung.
