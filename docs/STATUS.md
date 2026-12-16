# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `ba8cc040691d75a3feb05ed2229d05d146c2f34e`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `ba8cc04`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-ba8cc04.txt](evidence/inventory-ba8cc04.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 77 protokollierte Befunde (B01–B77) am Quellstand geprüft und behoben. Neu in dieser Runde: Managed-Finish scheiterte bei geänderten Altpaaren vor bzw. nach der Veröffentlichung (B76/B77). Jetzt werden alte oder bereits neu veröffentlichte Dateien korrekt erkannt, und die Autorisierung wird über einen zielunabhängigen Kandidaten-Snapshot geprüft. Der Folder-Vollpreview wird dafür im Managed-Preview wiederverwendet.
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-ba8cc04.txt](evidence/target-ba8cc04.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-ba8cc04.txt](evidence/target-ba8cc04.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-ba8cc04-verify.json](evidence/studio-ba8cc04-verify.json), [reject-ba8cc04-verify.json](evidence/reject-ba8cc04-verify.json), [wal-ba8cc04.txt](evidence/wal-ba8cc04.txt)).
- **Python gesamt:** 259 gesammelt, 255 bestanden, 4 übersprungen, Exit 0 ([full-ba8cc04.txt](evidence/full-ba8cc04.txt)); Ziel-Suite 28/28 ([target-ba8cc04.txt](evidence/target-ba8cc04.txt)); SQLite-/WAL-Gate 19/19 ([wal-ba8cc04.txt](evidence/wal-ba8cc04.txt)).
- **Export-Suiten:** 32/32, inklusive Finish-, Altmanifest-, Pre-Publish- und Autorisierungsänderungstests ([export-tests-ba8cc04.txt](evidence/export-tests-ba8cc04.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-ba8cc04.txt](evidence/desktop-ba8cc04.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit 35 Schritten, Wiedergabe und Export bestanden; 500er-Skalenlauf mit p50 98 ms/p95 179 ms ([e2e-source-ba8cc04.txt](evidence/e2e-source-ba8cc04.txt), [installed-ba8cc04.txt](evidence/installed-ba8cc04.txt), [scale500-ba8cc04.txt](evidence/scale500-ba8cc04.txt)).
- **UI-Zusatzproben:** 201er-Review-/Requests-Probe in dieser Runde ([ui-review-requests-ba8cc04.json](evidence/ui-review-requests-ba8cc04.json)); Recovery-Einstieg und B72-Abbruch aus Vorrunden bleiben gültig.
- **Installierter 201-Varianten-Export:** Vorschau 143,79 s, Export 264,45 s, 201 WAVs rekursiv; Exit 0 ([Bericht](evidence/ui-export201-installed-ba8cc04.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-ba8cc04.json](evidence/release-check-ba8cc04.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig; Folder/ZIP-Staging-Recovery, Autoritätsverfall-Guard, UI-Einstieg, Managed-Rollback und Managed-Finish mit geänderten Paaren sind belegt, die vollständige Crash-Matrix steht aus.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-ba8cc04.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-192131`: Manifest-SHA256 `ef0ae949d7664ff0147665684fd982fccebee7f198d747bb0695cf18fe7806cc`, 5480 Dateien inkl. Manifest und Installer, 1169150392 Bytes, 5 Tool-Hashes geprüft ([package-ba8cc04.txt](evidence/package-ba8cc04.txt), [Paketinfo](evidence/package-ba8cc04-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-192131` ([install-ba8cc04.txt](evidence/install-ba8cc04.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-ba8cc04.txt](evidence/verify-ba8cc04.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-ba8cc04-verify.json](evidence/studio-ba8cc04-verify.json), [reject-ba8cc04-verify.json](evidence/reject-ba8cc04-verify.json)).
- Installierter E2E Exit 0, 35 Schritte; technische Wiedergabe 0 → 0,1269 s, 1 Export `foley-export-20261216T182344Z-eef31370`, 0 Page-Errors ([installed-ba8cc04.txt](evidence/installed-ba8cc04.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-ba8cc04.txt](evidence/desktop-ba8cc04.txt)).
- Das Paket wurde aus Laufzeit-Commit `ba8cc040691d75a3feb05ed2229d05d146c2f34e` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen. G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten pro Aufruf begrenzt; ein Job-/Fortschrittsweg ist offen.
5. Ein paralleler E2E-Lauf zur vollen Python-Suite blieb in einer Vorrunde an einer Warnungs-Checkbox im Vorschlagsdialog hängen; die isolierten Läufe bestanden. Ursache nicht als Produktfehler bestätigt.
6. Für Ordner/ZIP bietet die UI im gültigen Staging nur **Unterbrochenen Export auflösen**; ein freiwilliger Abbruch bei weiterhin gültiger Freigabe ist derzeit nur über den Engine-Aufruf `export.recover` mit `action=rollback` möglich. Nach `AUTHORIZATION_STALE` steht **Unterbrochenen Export verwerfen** zur Verfügung. Der Managed-Einstieg bei 0 akzeptierten Varianten ist auf Engine-/Vertragsebene getestet, aber nicht per UI-Probe.
