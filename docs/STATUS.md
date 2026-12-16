# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `90262759ee27dfc1532697032652e075c664e7cb`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `9026275`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-9026275.txt](evidence/inventory-9026275.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 75 protokollierte Befunde (B01–B75) am Quellstand geprüft und behoben. Neu in dieser Runde: Managed-Rollback verlor bei vorhandenem Altbestand das alte Manifest (B74); bei geändertem Altpaar und Absturz vor sichtbarer Veröffentlichung brach der Rollback mit `TARGET_EXISTS` ab (B75). Jetzt wird das alte Manifest verifiziert gesichert und no-replace wiederhergestellt; bereits korrekte Altdateien werden übersprungen, fehlende Sicherungen klar gemeldet.
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-9026275.txt](evidence/target-9026275.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-9026275.txt](evidence/target-9026275.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-9026275-verify.json](evidence/studio-9026275-verify.json), [reject-9026275-verify.json](evidence/reject-9026275-verify.json), [wal-9026275.txt](evidence/wal-9026275.txt)).
- **Python gesamt:** 256 gesammelt, 252 bestanden, 4 übersprungen, Exit 0 ([full-9026275.txt](evidence/full-9026275.txt)); Ziel-Suite 28/28 ([target-9026275.txt](evidence/target-9026275.txt)); SQLite-/WAL-Gate 19/19 ([wal-9026275.txt](evidence/wal-9026275.txt)).
- **Export-Suiten:** 29/29, inklusive Managed-Altmanifest- und Pre-Publish-Rollback-Test ([export-tests-9026275.txt](evidence/export-tests-9026275.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-9026275.txt](evidence/desktop-9026275.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit 35 Schritten, Wiedergabe und Export bestanden; 500er-Skalenlauf mit p50 99 ms/p95 205 ms ([e2e-source-9026275.txt](evidence/e2e-source-9026275.txt), [installed-9026275.txt](evidence/installed-9026275.txt), [scale500-9026275.txt](evidence/scale500-9026275.txt)).
- **UI-Zusatzproben:** 201er-Review-/Requests-Probe; Recovery-Einstieg aus der Vorrunde bleibt gültig ([Bericht](evidence/recovery-entry-ui-51bd38d.json)). In dieser Runde keine UI-Änderung.
- **Installierter 201-Varianten-Export:** Vorschau 142,22 s, Export 277,67 s, 201 WAVs rekursiv; Exit 0 ([Bericht](evidence/ui-export201-installed-9026275.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-9026275.json](evidence/release-check-9026275.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig; Folder/ZIP-Staging-Recovery, Autoritätsverfall-Guard, UI-Recovery-Einstieg und zwei Managed-Rollback-Fälle sind belegt, die vollständige Crash-Matrix steht aus.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-9026275.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-181352`: Manifest-SHA256 `ebfded85acb770a185da38e96c0b3576a9b2b35350ed8ef093fde0955844979e`, 5480 Dateien inkl. Manifest und Installer, 1169148169 Bytes, 5 Tool-Hashes geprüft ([package-9026275.txt](evidence/package-9026275.txt), [Paketinfo](evidence/package-9026275-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-181352` ([install-9026275.txt](evidence/install-9026275.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-9026275.txt](evidence/verify-9026275.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-9026275-verify.json](evidence/studio-9026275-verify.json), [reject-9026275-verify.json](evidence/reject-9026275-verify.json)).
- Installierter E2E Exit 0, 35 Schritte; technische Wiedergabe 0 → 0,1462 s, 1 Export `foley-export-20261216T171555Z-c6af2a7e`, 0 Page-Errors ([installed-9026275.txt](evidence/installed-9026275.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-9026275.txt](evidence/desktop-9026275.txt)).
- Das Paket wurde aus Laufzeit-Commit `90262759ee27dfc1532697032652e075c664e7cb` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen. G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten pro Aufruf begrenzt; ein Job-/Fortschrittsweg ist offen.
5. Ein paralleler E2E-Lauf zur vollen Python-Suite blieb in einer Vorrunde an einer Warnungs-Checkbox im Vorschlagsdialog hängen; die isolierten Läufe bestanden. Ursache nicht als Produktfehler bestätigt.
6. Für Ordner/ZIP bietet die UI im gültigen Staging nur **Unterbrochenen Export auflösen**; ein freiwilliger Abbruch bei weiterhin gültiger Freigabe ist derzeit nur über den Engine-Aufruf `export.recover` mit `action=rollback` möglich. Nach `AUTHORIZATION_STALE` steht **Unterbrochenen Export verwerfen** zur Verfügung. Der Pending-Einstieg ist im UI für Ordner/ZIP belegt; der Managed-Einstieg bei 0 akzeptierten Varianten ist auf Engine-/Vertragsebene getestet, aber nicht per UI-Probe.
