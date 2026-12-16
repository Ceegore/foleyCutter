# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `6309dade2a0d28b9af1ea4a1ea75af8c08c5a83a`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `6309dad`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-6309dad.txt](evidence/inventory-6309dad.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 80 protokollierte Befunde (B01–B80) am Quellstand geprüft und behoben. Neu in dieser Runde: Ein extern verändertes Ziel-Manifest wurde beim Managed-Finish still beiseitegeschoben und durch das neue Manifest ersetzt (B80). Jetzt werden vor jeder sichtbaren Änderung nur das bekannte alte oder das erwartete neue Manifest akzeptiert; fremde Manifestbytes blockieren mit `FOREIGN_BYTES`. Zusätzlich decken zwei neue Tests Teilschreibfehler beim Managed-Publish ab (Finish und Rollback).
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-6309dad.txt](evidence/target-6309dad.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-6309dad.txt](evidence/target-6309dad.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-6309dad-verify.json](evidence/studio-6309dad-verify.json), [reject-6309dad-verify.json](evidence/reject-6309dad-verify.json), [wal-6309dad.txt](evidence/wal-6309dad.txt)).
- **Python gesamt:** 264 gesammelt, 260 bestanden, 4 übersprungen, Exit 0 ([full-6309dad.txt](evidence/full-6309dad.txt)); Ziel-Suite 28/28 ([target-6309dad.txt](evidence/target-6309dad.txt)); SQLite-/WAL-Gate 19/19 ([wal-6309dad.txt](evidence/wal-6309dad.txt)).
- **Export-Suiten:** 37/37 ([export-tests-6309dad.txt](evidence/export-tests-6309dad.txt)); die beiden Teil-Publish-Tests bestehen ebenfalls ([Log](evidence/managed-partial-publish-tests-6309dad.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-6309dad.txt](evidence/desktop-6309dad.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit 35 Schritten, Wiedergabe und Export bestanden; 500er-Skalenlauf mit p50 221 ms/p95 350 ms ([e2e-source-6309dad.txt](evidence/e2e-source-6309dad.txt), [installed-6309dad.txt](evidence/installed-6309dad.txt), [scale500-6309dad.txt](evidence/scale500-6309dad.txt)).
- **UI-Zusatzproben:** 201er-Review-/Requests-Probe in dieser Runde ([Bericht](evidence/ui-review-requests-6309dad.json)); die UI-Änderungen aus B70–B73 bleiben unverändert gültig.
- **Installierter 201-Varianten-Export:** Vorschau 141,94 s, Export 175,45 s, 201 WAVs rekursiv; Exit 0 ([Bericht](evidence/ui-export201-installed-6309dad.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-6309dad.json](evidence/release-check-6309dad.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig; Folder/ZIP-Staging-Recovery, Autoritätsverfall-Guard, UI-Einstieg, Managed-Rollback, Managed-Finish, Teil-Publish-Fälle und Fremdmanifest-Abwehr sind belegt, die vollständige Crash-Matrix steht aus.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-6309dad.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-214157`: Manifest-SHA256 `8466b4ad7018594718d99de008e324f3c63f71c28e168974c35c82b93a01972e`, 5480 Dateien inkl. Manifest und Installer, 1169151799 Bytes, 5 Tool-Hashes geprüft ([package-6309dad.txt](evidence/package-6309dad.txt), [Paketinfo](evidence/package-6309dad-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-214157` ([install-6309dad.txt](evidence/install-6309dad.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-6309dad.txt](evidence/verify-6309dad.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-6309dad-verify.json](evidence/studio-6309dad-verify.json), [reject-6309dad-verify.json](evidence/reject-6309dad-verify.json)).
- Installierter E2E Exit 0, 35 Schritte; technische Wiedergabe 0 → 0,1113 s, 1 Export `foley-export-20261216T204503Z-c02f8698`, 0 Page-Errors ([installed-6309dad.txt](evidence/installed-6309dad.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-6309dad.txt](evidence/desktop-6309dad.txt)).
- Das Paket wurde aus Laufzeit-Commit `6309dade2a0d28b9af1ea4a1ea75af8c08c5a83a` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Offene T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket belegen oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen. G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten pro Aufruf begrenzt; ein Job-/Fortschrittsweg ist offen.
5. Ein paralleler E2E-Lauf zur vollen Python-Suite blieb in einer Vorrunde an einer Warnungs-Checkbox im Vorschlagsdialog hängen; die isolierten Läufe bestanden. Ursache nicht als Produktfehler bestätigt.
6. Für Ordner/ZIP bietet die UI im gültigen Staging nur **Unterbrochenen Export auflösen**; ein freiwilliger Abbruch bei weiterhin gültiger Freigabe ist derzeit nur über den Engine-Aufruf `export.recover` mit `action=rollback` möglich. Der Managed-Einstieg bei 0 akzeptierten Varianten ist auf Engine-/Vertragsebene getestet, aber nicht per UI-Probe.
