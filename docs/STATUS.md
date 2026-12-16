# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `ed4e94cee40d4ef0539b627e3863ce3c362185ae`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `ed4e94c`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-ed4e94c.txt](evidence/inventory-ed4e94c.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 71 protokollierte Befunde (B01–B71) am Quellstand geprüft und behoben. Neu in dieser Runde: Der Folder-/ZIP-Start speicherte Staging-Ort und Auswahl nicht im Intent; nach einem Absturz vor der Veröffentlichung fand die Recovery das gültige Staging nicht, meldete „zurückgerollt“ und ließ die Staging-Dateien liegen (B71). Jetzt wird das Staging anhand der gespeicherten Referenz gefunden, vor Veröffentlichung gegen die aktuelle Freigabe geprüft und nur dann veröffentlicht; Rollback entfernt es sauber. Die UI-Aktion „Unterbrochenen Export auflösen“ nutzt dies und die Anleitung ist angepasst.
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-ed4e94c.txt](evidence/target-ed4e94c.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-ed4e94c.txt](evidence/target-ed4e94c.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-ed4e94c-verify.json](evidence/studio-ed4e94c-verify.json), [reject-ed4e94c-verify.json](evidence/reject-ed4e94c-verify.json), [wal-ed4e94c.txt](evidence/wal-ed4e94c.txt)).
- **Python gesamt:** 252 gesammelt, 248 bestanden, 4 übersprungen, Exit 0 ([full-ed4e94c.txt](evidence/full-ed4e94c.txt)); Ziel-Suite 28/28 ([target-ed4e94c.txt](evidence/target-ed4e94c.txt)); SQLite-/WAL-Gate 19/19 ([wal-ed4e94c.txt](evidence/wal-ed4e94c.txt)).
- **Export-Suiten:** Folder/ZIP und Managed 25/25 ([export-tests-ed4e94c.txt](evidence/export-tests-ed4e94c.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-ed4e94c.txt](evidence/desktop-ed4e94c.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit 35 Schritten, Wiedergabe und Export bestanden; 500er-Skalenlauf mit p50 96 ms/p95 196 ms ([e2e-source-ed4e94c.txt](evidence/e2e-source-ed4e94c.txt), [installed-ed4e94c.txt](evidence/installed-ed4e94c.txt), [scale500-ed4e94c.txt](evidence/scale500-ed4e94c.txt)).
- **UI-Zusatzproben:** 201er-Review-/Requests-Probe; Ordner-Recovery mit Auflösen und anschließendem Voll-Export; neu: Staging-Recovery im UI (gültiges Staging, fehlender Endstand) ([Abschluss](evidence/staging-recovery-ui-ed4e94c.json), [Fehlerprobe vor B71](evidence/staging-recovery-before-ed4e94c.txt), [Engine-Probe danach](evidence/staging-recovery-after-ed4e94c.txt)).
- **Installierter 201-Varianten-Export:** Vorschau 137,20 s, Export 258,17 s, 201 WAVs rekursiv; Exit 0 ([Bericht](evidence/ui-export201-installed-ed4e94c.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-ed4e94c.json](evidence/release-check-ed4e94c.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig; Folder/ZIP-Staging-Recovery ist jetzt belegt, die vollständige Crash-Matrix und ein Nachweis für veraltete Autorisierung stehen aus.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-ed4e94c.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-163129`: Manifest-SHA256 `92076da8712dc0ed7baf95173def391326f017e993cfe3f019751c48292d27d5`, 5480 Dateien inkl. Manifest und Installer, 1169139973 Bytes, 5 Tool-Hashes geprüft ([package-ed4e94c.txt](evidence/package-ed4e94c.txt), [Paketinfo](evidence/package-ed4e94c-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-163129` ([install-ed4e94c.txt](evidence/install-ed4e94c.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-ed4e94c.txt](evidence/verify-ed4e94c.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-ed4e94c-verify.json](evidence/studio-ed4e94c-verify.json), [reject-ed4e94c-verify.json](evidence/reject-ed4e94c-verify.json)).
- Installierter E2E Exit 0, 35 Schritte; technische Wiedergabe 0 → 0,1221 s, 1 Export `foley-export-20261216T153335Z-fc8fb603`, 0 Page-Errors ([installed-ed4e94c.txt](evidence/installed-ed4e94c.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-ed4e94c.txt](evidence/desktop-ed4e94c.txt)).
- Das Paket wurde aus Laufzeit-Commit `ed4e94cee40d4ef0539b627e3863ce3c362185ae` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen; veraltete Autorisierung beim Veröffentlichen eines Stagings ist als Guard implementiert, aber noch nicht per Fixture belegt. G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten pro Aufruf begrenzt; ein Job-/Fortschrittsweg ist offen.
5. Ein paralleler E2E-Lauf zur vollen Python-Suite blieb in einer Vorrunde an einer Warnungs-Checkbox im Vorschlagsdialog hängen; die isolierten Läufe bestanden. Ursache nicht als Produktfehler bestätigt.
6. Für Ordner/ZIP bietet die Oberfläche weiterhin nur **Unterbrochenen Export auflösen**; ein expliziter Abbruch eines gültigen Stagings ist derzeit nur über den Engine-Aufruf `export.recover` mit `action=rollback` möglich. Bei veralteter Autorisierung meldet die UI den Fehler und lässt das Staging unverändert.
