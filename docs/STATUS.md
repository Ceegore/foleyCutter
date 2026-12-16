# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `51bd38d5c19c566d4b523523c37f465eef4adc51`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `51bd38d`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-51bd38d.txt](evidence/inventory-51bd38d.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 73 protokollierte Befunde (B01–B73) am Quellstand geprüft und behoben. Neu in dieser Runde: Ein unterbrochener Export war bei 0 akzeptierten Varianten aus der UI nicht erreichbar, weil der Export-Knopf deaktiviert ist und die Recovery bislang nur über einen erneuten Export-Start erschien (B73). Jetzt gibt es den lesenden Status `export.status` und den Einstieg **Wiederherstellung** unabhängig von akzeptierten Varianten.
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-51bd38d.txt](evidence/target-51bd38d.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-51bd38d.txt](evidence/target-51bd38d.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-51bd38d-verify.json](evidence/studio-51bd38d-verify.json), [reject-51bd38d-verify.json](evidence/reject-51bd38d-verify.json), [wal-51bd38d.txt](evidence/wal-51bd38d.txt)).
- **Python gesamt:** 254 gesammelt, 250 bestanden, 4 übersprungen, Exit 0 ([full-51bd38d.txt](evidence/full-51bd38d.txt)); Ziel-Suite 28/28 ([target-51bd38d.txt](evidence/target-51bd38d.txt)); SQLite-/WAL-Gate 19/19 ([wal-51bd38d.txt](evidence/wal-51bd38d.txt)).
- **Export-Suiten:** 27/27, inklusive `export.status`, Staging-Recovery und Guard-Test ([export-tests-51bd38d.txt](evidence/export-tests-51bd38d.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-51bd38d.txt](evidence/desktop-51bd38d.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit 35 Schritten, Wiedergabe und Export bestanden; 500er-Skalenlauf mit p50 121 ms/p95 209 ms ([e2e-source-51bd38d.txt](evidence/e2e-source-51bd38d.txt), [installed-51bd38d.txt](evidence/installed-51bd38d.txt), [scale500-51bd38d.txt](evidence/scale500-51bd38d.txt)).
- **UI-Zusatzproben:** 201er-Review-/Requests-Probe; neu: Recovery-Einstieg bei 0 akzeptierten Varianten (Export-Knopf deaktiviert, **Wiederherstellung** aktiv, lesende Prüfung findet Pending, Stale-Abbruch bereinigt das Ziel) ([Bericht](evidence/recovery-entry-ui-51bd38d.json), [Fixture](evidence/recovery-entry-fixture-51bd38d.txt)).
- **Installierter 201-Varianten-Export:** Vorschau 142,11 s, Export 262,99 s, 201 WAVs rekursiv; Exit 0 ([Bericht](evidence/ui-export201-installed-51bd38d.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-51bd38d.json](evidence/release-check-51bd38d.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig; Folder/ZIP-Staging-Recovery, Autoritätsverfall-Guard und UI-Recovery-Einstieg ohne akzeptierte Varianten sind belegt, die vollständige Crash-Matrix steht aus.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-51bd38d.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-173745`: Manifest-SHA256 `9ff2fc496ba779f1114c4f9122684ea1967acda35f696280c3780229b4bf394b`, 5480 Dateien inkl. Manifest und Installer, 1169145244 Bytes, 5 Tool-Hashes geprüft ([package-51bd38d.txt](evidence/package-51bd38d.txt), [Paketinfo](evidence/package-51bd38d-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-173745` ([install-51bd38d.txt](evidence/install-51bd38d.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-51bd38d.txt](evidence/verify-51bd38d.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-51bd38d-verify.json](evidence/studio-51bd38d-verify.json), [reject-51bd38d-verify.json](evidence/reject-51bd38d-verify.json)).
- Installierter E2E Exit 0, 35 Schritte; technische Wiedergabe 0 → 0,1348 s, 1 Export `foley-export-20261216T163955Z-33803a35`, 0 Page-Errors ([installed-51bd38d.txt](evidence/installed-51bd38d.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-51bd38d.txt](evidence/desktop-51bd38d.txt)).
- Das Paket wurde aus Laufzeit-Commit `51bd38d5c19c566d4b523523c37f465eef4adc51` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen. G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten pro Aufruf begrenzt; ein Job-/Fortschrittsweg ist offen.
5. Ein paralleler E2E-Lauf zur vollen Python-Suite blieb in einer Vorrunde an einer Warnungs-Checkbox im Vorschlagsdialog hängen; die isolierten Läufe bestanden. Ursache nicht als Produktfehler bestätigt.
6. Für Ordner/ZIP bietet die UI im gültigen Staging nur **Unterbrochenen Export auflösen**; ein freiwilliger Abbruch bei weiterhin gültiger Freigabe ist derzeit nur über den Engine-Aufruf `export.recover` mit `action=rollback` möglich. Nach `AUTHORIZATION_STALE` steht **Unterbrochenen Export verwerfen** zur Verfügung. Der neue Status-Einstieg ist im UI für Ordner/ZIP belegt; Managed-Status ist auf Engine-/Vertragsebene getestet, der Managed-Wiederherstellungseinstieg bei 0 akzeptierten Varianten ist noch nicht per UI-Probe belegt.
