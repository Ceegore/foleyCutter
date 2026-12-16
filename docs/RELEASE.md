# Release-Status – Foley Sound Studio

**Kein Release.** Kein Gate bestanden, keine Karte done, keine Freigabe. Stand 2026-12-16, Laufzeit-Commit `48a017c27fc1d36b393ebf506ab4619ff2353a74`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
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
- **4 bestandene Kriterien:** T01 (101 identische Kopien, verschachtelter Ordner, Reimport), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-48a017c.txt](evidence/target-48a017c.txt), [studio-48a017c-verify.json](evidence/studio-48a017c-verify.json), [wal-48a017c.txt](evidence/wal-48a017c.txt)).
- **Doctor-Ablehnungen:** SQLite 3.49.1 ([reject-48a017c-verify.json](evidence/reject-48a017c-verify.json)); Runtime lehnt 3.51.1 und 3.51.2 in beiden Pfaden ab ([wal-48a017c.txt](evidence/wal-48a017c.txt)).
- **5 blocked:** T19, T46, T47, T49, T74. **97 not_run** ohne vollständigen Nachweis ([acceptance.json](acceptance.json)).
- **Fehlerkorrekturen:** B01–B44 am Quellstand behoben, mit Regressionstests; Details im [Projektstand](../../PROJEKTSTAND.md). Neu in dieser Runde: B44, globale Review-Tasten änderten bei geöffnetem Dialog Bewertungen hinter dem Modal.
- **Desktop:** 32/32 Node-Tests, Typprüfung und Build grün ([desktop-48a017c.txt](evidence/desktop-48a017c.txt)).
- **Python gesamt:** 238 bestanden, 4 übersprungen ([full-48a017c.txt](evidence/full-48a017c.txt)).
- **Quell- und Skalen-E2E:** technisch bestanden; der Produkt-E2E umfasst 18 Schritte und prüft Mehrquellen-/Vorschlags-/Entwurfszustände, Loop-Render, Batch-Start, Pfeiltasten-Quellenwechsel und Modal-Tastensperre; 500er-UI-Lauf p50 79 ms/p95 154 ms ([e2e-source-48a017c.txt](evidence/e2e-source-48a017c.txt), [scale500-48a017c.txt](evidence/scale500-48a017c.txt)).
- **UI-Zusatzproben:** 201er-Review-/Requests-Probe und Modal-Tastensperre bestanden ([ui-review-requests-48a017c.json](evidence/ui-review-requests-48a017c.json), [ui-modal-shortcut-48a017c.txt](evidence/ui-modal-shortcut-48a017c.txt)).

## Nachweise (Entwicklung, kein Release)
- Ziel-Suite Exit 0, 28 passed ([target-48a017c.txt](evidence/target-48a017c.txt)); vollständige Suite nur in [QA.md](QA.md), nicht als Releasebeleg.
- Paket `out/Studio-Windows-x64-20261216-022157`: Manifest-SHA256 `3556be5d32be06b49269ff862bb568e8d789fabad2bc4812cf8601d80d20888a`, 5480 Dateien inkl. Manifest und Installer, 1169122767 Bytes, 5 Tool-Hashes geprüft ([package-48a017c.txt](evidence/package-48a017c.txt)).
- Neue private Testinstallation `../Studio-Test-20261216-022157` ([install-48a017c.txt](evidence/install-48a017c.txt)); die r2-Installation `../Foley Sound Studio` und die früheren Entwicklungsbuilds bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok` ([verify-48a017c.txt](evidence/verify-48a017c.txt)); Doctor Exit 0, `approved false`; Negativfall Exit 2.
- Installierter E2E Exit 0, 1 Test, 18 Schritte: technische Wiedergabe, Export, Mehrquellen-/Vorschlags-/Entwurfs-, Loop-/Batch-, Pfeiltasten- und Modal-Schritte ([installed-48a017c.txt](evidence/installed-48a017c.txt)). Kein Hörtest.
- Installierter 201-Varianten-Export Exit 0, Vorschau 85,09 s, Export 169,26 s, 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-48a017c.json)). Das belegt die 15-Minuten-Grenze aus B28 auf diesem Build; es bleibt ein synchroner Aufruf ohne Fortschrittskanal.
- Benchmark: keine vollständige 100/500-Gesamtmessung; nur der UI-Skalenlauf und frühere kleine synthetische Messungen.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-48a017c.json](evidence/release-check-48a017c.json)).

## Offene Lücken
1. P0a offen: Lizenzinventar und Paketentscheidung `approved false` ([inventory-48a017c.txt](evidence/inventory-48a017c.txt)), Abschluss in [decisions.md](decisions.md).
2. Formale P0/P1-Abnahme für G0 fehlt; G1 und G3 offen.
3. Vom Nutzer zurückgestellt: Hörtest, G2-Korpus, G4-Modell.
4. 97 not_run, 5 blocked; keine Clean-Windows- und Offline-Prüfung.
5. Die Dokumentations- und Evidenzdateien nach dem Laufzeit-Commit sind nicht erneut in das Paket gebaut; das Paket selbst ist über Commit und Manifest-Hash identifiziert.
6. T51 ist Versions- und Source-ID-Abgleich, kein vollständiges Security-Review.
7. Lange Importe und Exporte laufen weiterhin synchron; die Desktop-Grenze liegt seit B28 bei 15 Minuten pro Aufruf und ist kein Job-/Fortschrittsmodell.
8. Die Modal-Sperre blockiert globale Kürzel, ersetzt aber keine vollständige Fokusfalle und keine automatische Fokussierung aller Dialoge.

## Bedienung und Tests
Siehe [Anleitung](USER_GUIDE.md) und [Prüfbericht](QA.md).

## Gründe für ausbleibende Freigabe
1. P0a-Gate offen.
2. G0 nur technisch belegt, kein realer Hörtest.
3. G1-Recovery-Nachweis unvollständig.
4. Fehlende Performance- und Lizenznachweise für G5.
5. Keine Clean-Windows- und Offline-Prüfung.
