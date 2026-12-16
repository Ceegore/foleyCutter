# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `00dfd6e8cb7022d0c2a6e4d7697e1af485789ff8`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `00dfd6e`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-00dfd6e.txt](evidence/inventory-00dfd6e.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 78 protokollierte Befunde (B01–B78) am Quellstand geprüft und behoben. Neu in dieser Runde: Managed-Rollback verlangte bei einer Baseline, deren Paar im alten Zustand fehlte (Reparatur startete, Lauf wurde abgebrochen), eine nicht vorhandene Sicherung und endete mit `BACKUP_MISSING` (B78). Jetzt bleibt ein fehlendes Baseline-Paar nach dem Entfernen neuer Bytes fehlend; das alte Manifest wird wiederhergestellt. Für vorhandene Altpaare bleibt `BACKUP_MISSING` die harte Meldung.
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-00dfd6e.txt](evidence/target-00dfd6e.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-00dfd6e.txt](evidence/target-00dfd6e.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-00dfd6e-verify.json](evidence/studio-00dfd6e-verify.json), [reject-00dfd6e-verify.json](evidence/reject-00dfd6e-verify.json), [wal-00dfd6e.txt](evidence/wal-00dfd6e.txt)).
- **Python gesamt:** 260 gesammelt, 256 bestanden, 4 übersprungen, Exit 0 ([full-00dfd6e.txt](evidence/full-00dfd6e.txt)); Ziel-Suite 28/28 ([target-00dfd6e.txt](evidence/target-00dfd6e.txt)); SQLite-/WAL-Gate 19/19 ([wal-00dfd6e.txt](evidence/wal-00dfd6e.txt)).
- **Export-Suiten:** 33/33 ([export-tests-00dfd6e.txt](evidence/export-tests-00dfd6e.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-00dfd6e.txt](evidence/desktop-00dfd6e.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit 35 Schritten, Wiedergabe und Export bestanden; 500er-Skalenlauf mit p50 149 ms/p95 322 ms ([e2e-source-00dfd6e.txt](evidence/e2e-source-00dfd6e.txt), [installed-00dfd6e.txt](evidence/installed-00dfd6e.txt), [scale500-00dfd6e.txt](evidence/scale500-00dfd6e.txt)).
- **UI-Zusatzproben:** 201er-Review-/Requests-Probe in dieser Runde ([Bericht](evidence/ui-review-requests-00dfd6e.json)); die UI-Änderungen aus B70–B73 bleiben unverändert gültig.
- **Installierter 201-Varianten-Export:** Vorschau 276,37 s, Export 381,73 s, 201 WAVs rekursiv; Exit 0 ([Bericht](evidence/ui-export201-installed-00dfd6e.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-00dfd6e.json](evidence/release-check-00dfd6e.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig; Folder/ZIP-Staging-Recovery, Autoritätsverfall-Guard, UI-Einstieg, Managed-Rollback, Managed-Finish und der Fehlend-Reparaturfall sind belegt, die vollständige Crash-Matrix steht aus.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-00dfd6e.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-195727`: Manifest-SHA256 `1d33f4788f9a0799e8c39abe3c9cd77bbe55e8b64544a8cd47270ba778381fb2`, 5480 Dateien inkl. Manifest und Installer, 1169150621 Bytes, 5 Tool-Hashes geprüft ([package-00dfd6e.txt](evidence/package-00dfd6e.txt), [Paketinfo](evidence/package-00dfd6e-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-195727` ([install-00dfd6e.txt](evidence/install-00dfd6e.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-00dfd6e.txt](evidence/verify-00dfd6e.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-00dfd6e-verify.json](evidence/studio-00dfd6e-verify.json), [reject-00dfd6e-verify.json](evidence/reject-00dfd6e-verify.json)).
- Installierter E2E Exit 0, 35 Schritte; technische Wiedergabe 0 → 0,1154 s, 1 Export `foley-export-20261216T190031Z-c9cc21b7`, 0 Page-Errors ([installed-00dfd6e.txt](evidence/installed-00dfd6e.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-00dfd6e.txt](evidence/desktop-00dfd6e.txt)).
- Das Paket wurde aus Laufzeit-Commit `00dfd6e8cb7022d0c2a6e4d7697e1af485789ff8` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen. G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten pro Aufruf begrenzt; ein Job-/Fortschrittsweg ist offen.
5. Ein paralleler E2E-Lauf zur vollen Python-Suite blieb in einer Vorrunde an einer Warnungs-Checkbox im Vorschlagsdialog hängen; die isolierten Läufe bestanden. Ursache nicht als Produktfehler bestätigt.
6. Für Ordner/ZIP bietet die UI im gültigen Staging nur **Unterbrochenen Export auflösen**; ein freiwilliger Abbruch bei weiterhin gültiger Freigabe ist derzeit nur über den Engine-Aufruf `export.recover` mit `action=rollback` möglich. Nach `AUTHORIZATION_STALE` steht **Unterbrochenen Export verwerfen** zur Verfügung. Der Managed-Einstieg bei 0 akzeptierten Varianten ist auf Engine-/Vertragsebene getestet, aber nicht per UI-Probe.
