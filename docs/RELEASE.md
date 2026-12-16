# Release-Status – Foley Sound Studio

**Kein Release.** Kein Gate bestanden, keine Karte done, keine Freigabe. Stand 2026-12-16, Laufzeit-Commit `a199ed62eef146cfab5bb76b0701369b49cba6f0`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**P0a in_progress**; alle übrigen Karten sind durch das P0a-Gate blocked. Implementierter Code ist kein Kartenabschluss.

## Gate-Matrix (nicht bestanden)
| Gate | Erforderlich | Status |
|---|---|---|
| G0 | integrierte tatsächliche Windows-Wiedergabe, Decode, Export | integrierte Kette gelaufen, Audio-Timeline nur technisch, kein Hörtest, formale P0/P1-Abnahme offen |
| G1 | Recovery, Hash, Delta, ZIP, Provenance | unvollständig; Folder/ZIP-Staging-Recovery, Autoritätsverfall-Guard, UI-Einstieg, Managed-Rollback, Managed-Finish und unveränderte-Einträge-Finish sind belegt, die vollständige Crash-Matrix steht aus |
| G2 | realer Holdout, Zertifikat | optional, vom Nutzer zurückgestellt |
| G3 | mathematische und reale Hörprüfung | realer Hörtest fehlt, vom Nutzer zurückgestellt |
| G4 | freigegebenes Modell mit Lizenz | optional, vom Nutzer zurückgestellt, kein Modell geprüft |
| G5 | Paket, Security, Windows, Lizenzen, Performance, Regression | braucht G0, G1, G3 plus Performance- und Lizenznachweise |

## Fortschritt
- **4 bestandene Kriterien:** T01 (101 identische Kopien, verschachtelter Ordner, Reimport), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-a199ed6.txt](evidence/target-a199ed6.txt), [studio-a199ed6-verify.json](evidence/studio-a199ed6-verify.json), [wal-a199ed6.txt](evidence/wal-a199ed6.txt)).
- **Doctor-Ablehnungen:** SQLite 3.49.1 ([reject-a199ed6-verify.json](evidence/reject-a199ed6-verify.json)); Runtime lehnt 3.51.1 und 3.51.2 in beiden Pfaden ab ([wal-a199ed6.txt](evidence/wal-a199ed6.txt)).
- **5 blocked:** T19, T46, T47, T49, T74. **97 not_run** ohne vollständigen Nachweis ([acceptance.json](acceptance.json)).
- **Fehlerkorrekturen:** B01–B79 am Quellstand behoben; Details im [Projektstand](../../PROJEKTSTAND.md). Neu in dieser Runde: B79, Managed-Finish überspringt Sicherungen für unveränderte Baseline-Varianten; unveränderte Paare bleiben geschützt. B70–B78 bleiben gültig.
- **Managed-Recovery:** Managed-Finish mit geänderten Paaren und unveränderten Baseline-Varianten abgedeckt; Manifest-, Altpaar- und Fehlend-Reparaturfälle getestet.
- **Fehlend-Reparatur:** Rollback lässt ein zuvor fehlendes Baseline-Paar fehlend und stellt das alte Manifest wieder her (B78).
- **Recovery-Einstieg:** UI-Probe ohne akzeptierte Varianten aus der Vorrunde bleibt gültig; `export.status` auf Engine-/Vertragsebene getestet.
- **Desktop:** 32/32 Node-Tests, Typprüfung und Build grün ([desktop-a199ed6.txt](evidence/desktop-a199ed6.txt)).
- **Python gesamt:** 261 gesammelt, 257 bestanden, 4 übersprungen ([full-a199ed6.txt](evidence/full-a199ed6.txt)).
- **Quell- und Skalen-E2E:** technisch bestanden; der Produkt-E2E umfasst 35 Schritte; 500er-UI-Lauf p50 146 ms/p95 420 ms ([e2e-source-a199ed6.txt](evidence/e2e-source-a199ed6.txt), [scale500-a199ed6.txt](evidence/scale500-a199ed6.txt)).
- **UI-Zusatzproben:** 201er-Review-/Requests-Probe in dieser Runde ([ui-review-requests-a199ed6.json](evidence/ui-review-requests-a199ed6.json)).

## Nachweise (Entwicklung, kein Release)
- Ziel-Suite Exit 0, 28 passed ([target-a199ed6.txt](evidence/target-a199ed6.txt)); vollständige Suite nur in [QA.md](QA.md), nicht als Releasebeleg.
- Paket `out/Studio-Windows-x64-20261216-205234`: Manifest-SHA256 `8748d2720d975d7d15663fa60729a0eeebe7402136f5908cd2ab7b844ef4c74f`, 5480 Dateien inkl. Manifest und Installer, 1169151051 Bytes, 5 Tool-Hashes geprüft ([package-a199ed6.txt](evidence/package-a199ed6.txt)).
- Neue private Testinstallation `../Studio-Test-20261216-205234` ([install-a199ed6.txt](evidence/install-a199ed6.txt)); die r2-Installation `../Foley Sound Studio` und die früheren Entwicklungsbuilds bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok` ([verify-a199ed6.txt](evidence/verify-a199ed6.txt)); Doctor Exit 0, `approved false`; Negativfall Exit 2.
- Installierter E2E Exit 0, 1 Test, 35 Schritte ([installed-a199ed6.txt](evidence/installed-a199ed6.txt)). Kein Hörtest.
- Installierter 201-Varianten-Export Exit 0, Vorschau 252,85 s, Export 451,95 s, 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-a199ed6.json)). Beide RPC-Aufrufe liegen unter der 15-Minuten-Grenze; es bleibt ein synchroner Aufruf ohne Fortschrittskanal.
- Benchmark: keine vollständige 100/500-Gesamtmessung; nur der UI-Skalenlauf und frühere kleine synthetische Messungen.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-a199ed6.json](evidence/release-check-a199ed6.json)).

## Offene Lücken
1. P0a offen: Lizenzinventar und Paketentscheidung `approved false` ([inventory-a199ed6.txt](evidence/inventory-a199ed6.txt)), Abschluss in [decisions.md](decisions.md).
2. Formale P0/P1-Abnahme für G0 fehlt; G1 und G3 offen.
3. Vom Nutzer zurückgestellt: Hörtest, G2-Korpus, G4-Modell.
4. 97 not_run, 5 blocked; keine Clean-Windows- und Offline-Prüfung.
5. Die Dokumentations- und Evidenzdateien nach dem Laufzeit-Commit sind nicht erneut in das Paket gebaut; das Paket selbst ist über Commit und Manifest-Hash identifiziert.
6. T51 ist Versions- und Source-ID-Abgleich, kein vollständiges Security-Review.
7. Lange Importe und Exporte laufen weiterhin synchron; die Desktop-Grenze liegt seit B28 bei 15 Minuten pro Aufruf und ist kein Job-/Fortschrittsmodell.
8. Die Dialog-Sperre und Escape-Schließen blockieren globale Kürzel, ersetzen aber keine vollständige Fokusfalle; die Wiedergabestopp-Regel deckt Quellen-/Variantenwechsel, Ablehnen und Revisionen ab, keine darüber hinausgehenden Router-/Fokusfälle.
9. Ein paralleler E2E-Lauf zur vollen Python-Suite blieb in einer Vorrunde an einer Warnungs-Checkbox im Vorschlagsdialog hängen; die isolierten Läufe bestanden. Ursache nicht als Produktfehler bestätigt.
10. Der Pending-Einstieg ist im UI für Ordner/ZIP belegt; der Managed-Einstieg bei 0 akzeptierten Varianten ist auf Engine-/Vertragsebene getestet, aber nicht per UI-Probe.
11. Freiwilliger Abbruch eines gültigen Stagings bei weiterhin gültiger Freigabe ist für Ordner/ZIP nur über den Engine-Aufruf `export.recover` mit `action=rollback` möglich; nach `AUTHORIZATION_STALE` bietet die UI **Unterbrochenen Export verwerfen** an.

## Bedienung und Tests
Siehe [Anleitung](USER_GUIDE.md) und [Prüfbericht](QA.md).

## Gründe für ausbleibende Freigabe
1. P0a-Gate offen.
2. G0 nur technisch belegt, kein realer Hörtest.
3. G1-Recovery-Nachweis unvollständig.
4. Fehlende Performance- und Lizenznachweise für G5.
5. Keine Clean-Windows- und Offline-Prüfung.
