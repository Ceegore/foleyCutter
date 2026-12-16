# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `a199ed62eef146cfab5bb76b0701369b49cba6f0`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `a199ed6`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-a199ed6.txt](evidence/inventory-a199ed6.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 79 protokollierte Befunde (B01–B79) am Quellstand geprüft und behoben. Neu in dieser Runde: Managed-Finish verlangte Sicherungen für unveränderte Baseline-Varianten und scheiterte mit `BACKUP_MISSING` (B79). Jetzt prüft die Sicherungsprüfung nur tatsächlich geänderte Einträge; unveränderte Paare bleiben unangetastet.
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-a199ed6.txt](evidence/target-a199ed6.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-a199ed6.txt](evidence/target-a199ed6.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-a199ed6-verify.json](evidence/studio-a199ed6-verify.json), [reject-a199ed6-verify.json](evidence/reject-a199ed6-verify.json), [wal-a199ed6.txt](evidence/wal-a199ed6.txt)).
- **Python gesamt:** 261 gesammelt, 257 bestanden, 4 übersprungen, Exit 0 ([full-a199ed6.txt](evidence/full-a199ed6.txt)); Ziel-Suite 28/28 ([target-a199ed6.txt](evidence/target-a199ed6.txt)); SQLite-/WAL-Gate 19/19 ([wal-a199ed6.txt](evidence/wal-a199ed6.txt)).
- **Export-Suiten:** 34/34 ([export-tests-a199ed6.txt](evidence/export-tests-a199ed6.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-a199ed6.txt](evidence/desktop-a199ed6.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit 35 Schritten, Wiedergabe und Export bestanden; 500er-Skalenlauf mit p50 146 ms/p95 420 ms ([e2e-source-a199ed6.txt](evidence/e2e-source-a199ed6.txt), [installed-a199ed6.txt](evidence/installed-a199ed6.txt), [scale500-a199ed6.txt](evidence/scale500-a199ed6.txt)).
- **UI-Zusatzproben:** 201er-Review-/Requests-Probe in dieser Runde ([Bericht](evidence/ui-review-requests-a199ed6.json)); die UI-Änderungen aus B70–B73 bleiben unverändert gültig.
- **Installierter 201-Varianten-Export:** Vorschau 252,85 s, Export 451,95 s, 201 WAVs rekursiv; Exit 0, beide Aufrufe unter 15 Minuten ([Bericht](evidence/ui-export201-installed-a199ed6.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-a199ed6.json](evidence/release-check-a199ed6.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig; Folder/ZIP-Staging-Recovery, Autoritätsverfall-Guard, UI-Einstieg, Managed-Rollback, Managed-Finish und unveränderte-Einträge-Finish sind belegt, die vollständige Crash-Matrix steht aus.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-a199ed6.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-205234`: Manifest-SHA256 `8748d2720d975d7d15663fa60729a0eeebe7402136f5908cd2ab7b844ef4c74f`, 5480 Dateien inkl. Manifest und Installer, 1169151051 Bytes, 5 Tool-Hashes geprüft ([package-a199ed6.txt](evidence/package-a199ed6.txt), [Paketinfo](evidence/package-a199ed6-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-205234` ([install-a199ed6.txt](evidence/install-a199ed6.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-a199ed6.txt](evidence/verify-a199ed6.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-a199ed6-verify.json](evidence/studio-a199ed6-verify.json), [reject-a199ed6-verify.json](evidence/reject-a199ed6-verify.json)).
- Installierter E2E Exit 0, 35 Schritte; technische Wiedergabe 0 → 0,1071 s, 1 Export `foley-export-20261216T195507Z-85cb8d80`, 0 Page-Errors ([installed-a199ed6.txt](evidence/installed-a199ed6.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-a199ed6.txt](evidence/desktop-a199ed6.txt)).
- Das Paket wurde aus Laufzeit-Commit `a199ed62eef146cfab5bb76b0701369b49cba6f0` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Offene T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket belegen oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen. G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten pro Aufruf begrenzt; ein Job-/Fortschrittsweg ist offen. Der 201er-Export lag in dieser Runde bei 252,85 s Vorschau und 451,95 s Export.
5. Ein paralleler E2E-Lauf zur vollen Python-Suite blieb in einer Vorrunde an einer Warnungs-Checkbox im Vorschlagsdialog hängen; die isolierten Läufe bestanden. Ursache nicht als Produktfehler bestätigt.
6. Für Ordner/ZIP bietet die UI im gültigen Staging nur **Unterbrochenen Export auflösen**; ein freiwilliger Abbruch bei weiterhin gültiger Freigabe ist derzeit nur über den Engine-Aufruf `export.recover` mit `action=rollback` möglich. Der Managed-Einstieg bei 0 akzeptierten Varianten ist auf Engine-/Vertragsebene getestet, aber nicht per UI-Probe.
