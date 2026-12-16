# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `9d08883b2e4f5c9b74c4fca4cfe13a14a088d1d1`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `9d08883`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-9d08883.txt](evidence/inventory-9d08883.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 65 protokollierte Befunde (B01–B65) am Quellstand geprüft und behoben. Neu in dieser Runde: Ein fehlgeschlagenes „Projekt schließen“ wurde als Erfolg gemeldet; die App leerte den Zustand und zeigte den Startbildschirm samt „Projekt geschlossen“, obwohl der Controller-Aufruf mit `CONTROLLER_UNAVAILABLE` gescheitert war (B65). `closeProject` reicht den Fehler jetzt weiter, der Header bleibt im Projekt und meldet ihn; die Anleitung beschreibt das.
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-9d08883.txt](evidence/target-9d08883.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-9d08883.txt](evidence/target-9d08883.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-9d08883-verify.json](evidence/studio-9d08883-verify.json), [reject-9d08883-verify.json](evidence/reject-9d08883-verify.json), [wal-9d08883.txt](evidence/wal-9d08883.txt)).
- **Python gesamt:** 244 gesammelt, 240 bestanden, 4 übersprungen, Exit 0 ([full-9d08883.txt](evidence/full-9d08883.txt)); Ziel-Suite 28/28 ([target-9d08883.txt](evidence/target-9d08883.txt)); SQLite-/WAL-Gate 19/19 ([wal-9d08883.txt](evidence/wal-9d08883.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-9d08883.txt](evidence/desktop-9d08883.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit 35 Schritten, Wiedergabe und Export bestanden; inklusive Request-Vorschau-Invalidierung nach Commit, Loop-Vorschlags-Invalidierung, Loop-Vorschlag mit Default-Crossfade, Space-Wiederholung ohne Umschalten, Sequenz/Endlos mit markierter Variante bei leerer Suche, Wellenform-Zoom mit Auswahlerhalt, manueller Auflösung einer mehrdeutigen Zuordnung, Request-Vorschau-Invalidierung bei Textänderung, Wiedergabeende, Stapel-Schließen/Wiederöffnen, Abbrechen ohne Wiederholen, Quellenwechsel, Variantenkopplung, Vorschlagsübernahme, Entwurfswiederherstellung, Loop-Render, Pfeiltasten-Quellenwechsel, Modal-/Bestätigungs-Tastensperre, Escape-Schließen, Wiedergabestopp, Sequenzstart, Endlos-Runden-Neuberechnung und Suche mit Unterstrich/Quellenangabe; 500er-Skalenlauf mit p50 114 ms/p95 291 ms ([e2e-source-9d08883.txt](evidence/e2e-source-9d08883.txt), [installed-9d08883.txt](evidence/installed-9d08883.txt), [scale500-9d08883.txt](evidence/scale500-9d08883.txt)).
- **UI-Zusatzproben:** 201 Varianten mit Tastatur A/D/S, Bulk/Undo, Auftrags-/Namenspagination, Markdown-Übernahme und manueller Zuordnung ([ui-review-requests-9d08883.json](evidence/ui-review-requests-9d08883.json)); Close-Failure-Probe per Controller-Kill: vor dem Fix Fehler- und Erfolgsmeldung plus Startbildschirm ([Fehlerprobe](evidence/ui-close-failure-before-9d08883.txt)), nach dem Fix bleibt die Projektansicht geöffnet ([Nachprobe](evidence/ui-close-failure-after-9d08883.txt)); installierter 201-Varianten-Export mit Vorschau 180,68 s, Export 240,66 s und 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-9d08883.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-9d08883.json](evidence/release-check-9d08883.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-9d08883.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-110549`: Manifest-SHA256 `8002ce97f863bdacf64f7ffe4d34a534f8a8f3b1d86b40245cfd949d04d3fd0b`, 5480 Dateien inkl. Manifest und Installer, 1169125759 Bytes, 5 Tool-Hashes geprüft ([package-9d08883.txt](evidence/package-9d08883.txt), [Paketinfo](evidence/package-9d08883-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-110549` ([install-9d08883.txt](evidence/install-9d08883.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-9d08883.txt](evidence/verify-9d08883.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-9d08883-verify.json](evidence/studio-9d08883-verify.json), [reject-9d08883-verify.json](evidence/reject-9d08883-verify.json)).
- Installierter E2E Exit 0, 35 Schritte; technische Wiedergabe 0 → 0,142482 s, 1 Export `foley-noise-01_v001.wav`, 0 Page-Errors ([installed-9d08883.txt](evidence/installed-9d08883.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-9d08883.txt](evidence/desktop-9d08883.txt)).
- Das Paket wurde aus Laufzeit-Commit `9d08883b2e4f5c9b74c4fca4cfe13a14a088d1d1` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen; G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten begrenzt; ein Job-/Fortschrittsweg für noch größere Läufe ist offen.
