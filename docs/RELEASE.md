# Release-Status – Foley Sound Studio

**Kein Release.** Kein Gate bestanden, keine Karte done, keine Freigabe. Stand 2026-12-16, Laufzeit-Commit `ed4e94cee40d4ef0539b627e3863ce3c362185ae`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**P0a in_progress**; alle übrigen Karten sind durch das P0a-Gate blocked. Implementierter Code ist kein Kartenabschluss.

## Gate-Matrix (nicht bestanden)
| Gate | Erforderlich | Status |
|---|---|---|
| G0 | integrierte tatsächliche Windows-Wiedergabe, Decode, Export | integrierte Kette gelaufen, Audio-Timeline nur technisch, kein Hörtest, formale P0/P1-Abnahme offen |
| G1 | Recovery, Hash, Delta, ZIP, Provenance | unvollständig, Recovery-Test nicht vollständig belegt; Folder/ZIP-Staging-Recovery jetzt belegt, Autoritätsverfall-Guard noch ohne Fixture |
| G2 | realer Holdout, Zertifikat | optional, vom Nutzer zurückgestellt |
| G3 | mathematische und reale Hörprüfung | realer Hörtest fehlt, vom Nutzer zurückgestellt |
| G4 | freigegebenes Modell mit Lizenz | optional, vom Nutzer zurückgestellt, kein Modell geprüft |
| G5 | Paket, Security, Windows, Lizenzen, Performance, Regression | braucht G0, G1, G3 plus Performance- und Lizenznachweise |

## Fortschritt
- **4 bestandene Kriterien:** T01 (101 identische Kopien, verschachtelter Ordner, Reimport), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-ed4e94c.txt](evidence/target-ed4e94c.txt), [studio-ed4e94c-verify.json](evidence/studio-ed4e94c-verify.json), [wal-ed4e94c.txt](evidence/wal-ed4e94c.txt)).
- **Doctor-Ablehnungen:** SQLite 3.49.1 ([reject-ed4e94c-verify.json](evidence/reject-ed4e94c-verify.json)); Runtime lehnt 3.51.1 und 3.51.2 in beiden Pfaden ab ([wal-ed4e94c.txt](evidence/wal-ed4e94c.txt)).
- **5 blocked:** T19, T46, T47, T49, T74. **97 not_run** ohne vollständigen Nachweis ([acceptance.json](acceptance.json)).
- **Fehlerkorrekturen:** B01–B71 am Quellstand behoben; Details im [Projektstand](../../PROJEKTSTAND.md). Neu in dieser Runde: B71, Folder-/ZIP-Recovery findet und veröffentlicht gültiges Staging nur bei weiterhin gültiger Freigabe und bereinigt es; Rollback entfernt es kontrolliert. B70 (zustandsbasierte Auflösen-Aktion für Ordner/ZIP) bleibt gültig.
- **Managed-Recovery:** Engine-Tests für Abschluss und Zurückrollen eines simulierten Managed-Absturzes; Managed-UI-Probe aus der Vorrunde bleibt gültig.
- **Staging-Recovery:** Drei neue Engine-Tests für Folder/ZIP-Veröffentlichung und Rollback; Orphan-Probe vor dem Fix (verlor Staging) und danach (veröffentlicht, bereinigt) sowie UI-Probe mit gültigem Staging ([export-tests-ed4e94c.txt](evidence/export-tests-ed4e94c.txt), [Fehlerprobe](evidence/staging-recovery-before-ed4e94c.txt), [nachher](evidence/staging-recovery-after-ed4e94c.txt), [UI](evidence/staging-recovery-ui-ed4e94c.json)).
- **Desktop:** 32/32 Node-Tests, Typprüfung und Build grün ([desktop-ed4e94c.txt](evidence/desktop-ed4e94c.txt)).
- **Python gesamt:** 252 gesammelt, 248 bestanden, 4 übersprungen ([full-ed4e94c.txt](evidence/full-ed4e94c.txt)).
- **Quell- und Skalen-E2E:** technisch bestanden; der Produkt-E2E umfasst 35 Schritte; 500er-UI-Lauf p50 96 ms/p95 196 ms ([e2e-source-ed4e94c.txt](evidence/e2e-source-ed4e94c.txt), [scale500-ed4e94c.txt](evidence/scale500-ed4e94c.txt)).
- **UI-Zusatzproben:** 201er-Review-/Requests-Probe; Ordner-Recovery mit Auflösen; Staging-Recovery-UI; Managed-Recovery-UI aus der Vorrunde ([ui-review-requests-ed4e94c.json](evidence/ui-review-requests-ed4e94c.json), [Staging](evidence/staging-recovery-ui-ed4e94c.json)).

## Nachweise (Entwicklung, kein Release)
- Ziel-Suite Exit 0, 28 passed ([target-ed4e94c.txt](evidence/target-ed4e94c.txt)); vollständige Suite nur in [QA.md](QA.md), nicht als Releasebeleg.
- Paket `out/Studio-Windows-x64-20261216-163129`: Manifest-SHA256 `92076da8712dc0ed7baf95173def391326f017e993cfe3f019751c48292d27d5`, 5480 Dateien inkl. Manifest und Installer, 1169139973 Bytes, 5 Tool-Hashes geprüft ([package-ed4e94c.txt](evidence/package-ed4e94c.txt)).
- Neue private Testinstallation `../Studio-Test-20261216-163129` ([install-ed4e94c.txt](evidence/install-ed4e94c.txt)); die r2-Installation `../Foley Sound Studio` und die früheren Entwicklungsbuilds bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok` ([verify-ed4e94c.txt](evidence/verify-ed4e94c.txt)); Doctor Exit 0, `approved false`; Negativfall Exit 2.
- Installierter E2E Exit 0, 1 Test, 35 Schritte ([installed-ed4e94c.txt](evidence/installed-ed4e94c.txt)). Kein Hörtest.
- Installierter 201-Varianten-Export Exit 0, Vorschau 137,20 s, Export 258,17 s, 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-ed4e94c.json)). Beide RPC-Aufrufe liegen unter der 15-Minuten-Grenze; es bleibt ein synchroner Aufruf ohne Fortschrittskanal.
- Benchmark: keine vollständige 100/500-Gesamtmessung; nur der UI-Skalenlauf und frühere kleine synthetische Messungen.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-ed4e94c.json](evidence/release-check-ed4e94c.json)).

## Offene Lücken
1. P0a offen: Lizenzinventar und Paketentscheidung `approved false` ([inventory-ed4e94c.txt](evidence/inventory-ed4e94c.txt)), Abschluss in [decisions.md](decisions.md).
2. Formale P0/P1-Abnahme für G0 fehlt; G1 und G3 offen.
3. Vom Nutzer zurückgestellt: Hörtest, G2-Korpus, G4-Modell.
4. 97 not_run, 5 blocked; keine Clean-Windows- und Offline-Prüfung.
5. Die Dokumentations- und Evidenzdateien nach dem Laufzeit-Commit sind nicht erneut in das Paket gebaut; das Paket selbst ist über Commit und Manifest-Hash identifiziert.
6. T51 ist Versions- und Source-ID-Abgleich, kein vollständiges Security-Review.
7. Lange Importe und Exporte laufen weiterhin synchron; die Desktop-Grenze liegt seit B28 bei 15 Minuten pro Aufruf und ist kein Job-/Fortschrittsmodell.
8. Die Dialog-Sperre und Escape-Schließen blockieren globale Kürzel, ersetzen aber keine vollständige Fokusfalle; die Wiedergabestopp-Regel deckt Quellen-/Variantenwechsel, Ablehnen und Revisionen ab, keine darüber hinausgehenden Router-/Fokusfälle.
9. Ein paralleler E2E-Lauf zur vollen Python-Suite blieb in einer Vorrunde an einer Warnungs-Checkbox im Vorschlagsdialog hängen; die isolierten Läufe bestanden. Ursache nicht als Produktfehler bestätigt.
10. Offene Recovery-Grenzen: Der Guard gegen veraltete Autorisierung (`AUTHORIZATION_STALE`) ist implementiert, aber noch nicht per Fixture belegt. Die UI bietet für Ordner/ZIP weiterhin nur **Unterbrochenen Export auflösen**; ein expliziter Abbruch eines gültigen Stagings ist derzeit nur über den Engine-Aufruf `export.recover` mit `action=rollback` möglich. Bei veralteter Autorisierung meldet die UI den Fehler und lässt das Staging unverändert.

## Bedienung und Tests
Siehe [Anleitung](USER_GUIDE.md) und [Prüfbericht](QA.md).

## Gründe für ausbleibende Freigabe
1. P0a-Gate offen.
2. G0 nur technisch belegt, kein realer Hörtest.
3. G1-Recovery-Nachweis unvollständig.
4. Fehlende Performance- und Lizenznachweise für G5.
5. Keine Clean-Windows- und Offline-Prüfung.
