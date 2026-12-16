# Release-Status – Foley Sound Studio

**Kein Release.** Kein Gate bestanden, keine Karte done, keine Freigabe. Stand 2026-12-16, Laufzeit-Commit `4ab10bd05ccdc2b8b34b1e7bb1053a03c76f016c`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**P0a in_progress**; alle übrigen Karten sind durch das P0a-Gate blocked. Implementierter Code ist kein Kartenabschluss.

## Gate-Matrix (nicht bestanden)
| Gate | Erforderlich | Status |
|---|---|---|
| G0 | integrierte tatsächliche Windows-Wiedergabe, Decode, Export | integrierte Kette gelaufen, Audio-Timeline nur technisch, kein Hörtest, formale P0/P1-Abnahme offen |
| G1 | Recovery, Hash, Delta, ZIP, Provenance | unvollständig; Folder/ZIP-Staging-Recovery und Autoritätsverfall-Guard sind belegt, die vollständige Crash-Matrix steht aus |
| G2 | realer Holdout, Zertifikat | optional, vom Nutzer zurückgestellt |
| G3 | mathematische und reale Hörprüfung | realer Hörtest fehlt, vom Nutzer zurückgestellt |
| G4 | freigegebenes Modell mit Lizenz | optional, vom Nutzer zurückgestellt, kein Modell geprüft |
| G5 | Paket, Security, Windows, Lizenzen, Performance, Regression | braucht G0, G1, G3 plus Performance- und Lizenznachweise |

## Fortschritt
- **4 bestandene Kriterien:** T01 (101 identische Kopien, verschachtelter Ordner, Reimport), T13 und T58 (synthetisch, Frame-Ebene), T51 (installiertes SQLite 3.53.1, offizielle Source-ID bestätigt) ([target-4ab10bd.txt](evidence/target-4ab10bd.txt), [studio-4ab10bd-verify.json](evidence/studio-4ab10bd-verify.json), [wal-4ab10bd.txt](evidence/wal-4ab10bd.txt)).
- **Doctor-Ablehnungen:** SQLite 3.49.1 ([reject-4ab10bd-verify.json](evidence/reject-4ab10bd-verify.json)); Runtime lehnt 3.51.1 und 3.51.2 in beiden Pfaden ab ([wal-4ab10bd.txt](evidence/wal-4ab10bd.txt)).
- **5 blocked:** T19, T46, T47, T49, T74. **97 not_run** ohne vollständigen Nachweis ([acceptance.json](acceptance.json)).
- **Fehlerkorrekturen:** B01–B72 am Quellstand behoben; Details im [Projektstand](../../PROJEKTSTAND.md). Neu in dieser Runde: B72, die UI bietet nach `AUTHORIZATION_STALE` für Ordner/ZIP **Unterbrochenen Export verwerfen** an; der Guard ist per Fixture und Test belegt. B71 (Staging-Recovery) und B70 (zustandsbasierte Aktion) bleiben gültig.
- **Managed-Recovery:** Engine-Tests für Abschluss und Zurückrollen eines simulierten Managed-Absturzes; Managed-UI-Probe aus einer Vorrunde bleibt gültig.
- **Staging-Recovery:** Drei Engine-Tests; Orphan-Probe vor/nach dem Fix; UI-Probe ([export-tests-4ab10bd.txt](evidence/export-tests-4ab10bd.txt), [Staging-UI](evidence/staging-recovery-ui-ed4e94c.json)).
- **Guard-Test:** `test_recovery_requires_current_authorization` in isolierter Testklasse; 26/26 Export-Suiten; Guard-Fixture mit `AUTHORIZATION_STALE`, unverändertem Staging und erfolgreichem Rollback ([Log](evidence/authorization-stale-probe-4ab10bd.txt)).
- **Desktop:** 32/32 Node-Tests, Typprüfung und Build grün ([desktop-4ab10bd.txt](evidence/desktop-4ab10bd.txt)).
- **Python gesamt:** 253 gesammelt, 249 bestanden, 4 übersprungen ([full-4ab10bd.txt](evidence/full-4ab10bd.txt)).
- **Quell- und Skalen-E2E:** technisch bestanden; der Produkt-E2E umfasst 35 Schritte; 500er-UI-Lauf p50 96 ms/p95 194 ms ([e2e-source-4ab10bd.txt](evidence/e2e-source-4ab10bd.txt), [scale500-4ab10bd.txt](evidence/scale500-4ab10bd.txt)).
- **UI-Zusatzproben:** 201er-Review-/Requests-Probe; neu B72: Stale-Autorisierung → sichtbarer Abbruch → Ziel bereinigt ([Bericht](evidence/recovery-stale-ui-4ab10bd.json)).

## Nachweise (Entwicklung, kein Release)
- Ziel-Suite Exit 0, 28 passed ([target-4ab10bd.txt](evidence/target-4ab10bd.txt)); vollständige Suite nur in [QA.md](QA.md), nicht als Releasebeleg.
- Paket `out/Studio-Windows-x64-20261216-170411`: Manifest-SHA256 `5fc473ad6cf2269a1f113d883aff609ba96d30055de80c1d6b3183350a1180a7`, 5480 Dateien inkl. Manifest und Installer, 1169140704 Bytes, 5 Tool-Hashes geprüft ([package-4ab10bd.txt](evidence/package-4ab10bd.txt)).
- Neue private Testinstallation `../Studio-Test-20261216-170411` ([install-4ab10bd.txt](evidence/install-4ab10bd.txt)); die r2-Installation `../Foley Sound Studio` und die früheren Entwicklungsbuilds bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok` ([verify-4ab10bd.txt](evidence/verify-4ab10bd.txt)); Doctor Exit 0, `approved false`; Negativfall Exit 2.
- Installierter E2E Exit 0, 1 Test, 35 Schritte ([installed-4ab10bd.txt](evidence/installed-4ab10bd.txt)). Kein Hörtest.
- Installierter 201-Varianten-Export Exit 0, Vorschau 141,18 s, Export 265,05 s, 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-4ab10bd.json)). Beide RPC-Aufrufe liegen unter der 15-Minuten-Grenze; es bleibt ein synchroner Aufruf ohne Fortschrittskanal.
- Benchmark: keine vollständige 100/500-Gesamtmessung; nur der UI-Skalenlauf und frühere kleine synthetische Messungen.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-4ab10bd.json](evidence/release-check-4ab10bd.json)).

## Offene Lücken
1. P0a offen: Lizenzinventar und Paketentscheidung `approved false` ([inventory-4ab10bd.txt](evidence/inventory-4ab10bd.txt)), Abschluss in [decisions.md](decisions.md).
2. Formale P0/P1-Abnahme für G0 fehlt; G1 und G3 offen.
3. Vom Nutzer zurückgestellt: Hörtest, G2-Korpus, G4-Modell.
4. 97 not_run, 5 blocked; keine Clean-Windows- und Offline-Prüfung.
5. Die Dokumentations- und Evidenzdateien nach dem Laufzeit-Commit sind nicht erneut in das Paket gebaut; das Paket selbst ist über Commit und Manifest-Hash identifiziert.
6. T51 ist Versions- und Source-ID-Abgleich, kein vollständiges Security-Review.
7. Lange Importe und Exporte laufen weiterhin synchron; die Desktop-Grenze liegt seit B28 bei 15 Minuten pro Aufruf und ist kein Job-/Fortschrittsmodell.
8. Die Dialog-Sperre und Escape-Schließen blockieren globale Kürzel, ersetzen aber keine vollständige Fokusfalle; die Wiedergabestopp-Regel deckt Quellen-/Variantenwechsel, Ablehnen und Revisionen ab, keine darüber hinausgehenden Router-/Fokusfälle.
9. Ein paralleler E2E-Lauf zur vollen Python-Suite blieb in einer Vorrunde an einer Warnungs-Checkbox im Vorschlagsdialog hängen; die isolierten Läufe bestanden. Ursache nicht als Produktfehler bestätigt.
10. Recovery-Zugang: Der Dialog wird über einen erneuten Export-Start erreicht und setzt mindestens eine akzeptierte Variante voraus. Bei 0 akzeptierten Varianten ist der Export-Knopf deaktiviert und die Recovery aus der UI nicht erreichbar; ein lesender Pending-Einstieg ist offen.
11. Freiwilliger Abbruch eines gültigen Stagings bei weiterhin gültiger Freigabe ist für Ordner/ZIP nur über den Engine-Aufruf `export.recover` mit `action=rollback` möglich; nach `AUTHORIZATION_STALE` bietet die UI **Unterbrochenen Export verwerfen** an.

## Bedienung und Tests
Siehe [Anleitung](USER_GUIDE.md) und [Prüfbericht](QA.md).

## Gründe für ausbleibende Freigabe
1. P0a-Gate offen.
2. G0 nur technisch belegt, kein realer Hörtest.
3. G1-Recovery-Nachweis unvollständig.
4. Fehlende Performance- und Lizenznachweise für G5.
5. Keine Clean-Windows- und Offline-Prüfung.
