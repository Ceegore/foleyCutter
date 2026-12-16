# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `52cd8ab7f40aa6e519be90424a24e2c85de9621d`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `52cd8ab`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-52cd8ab.txt](evidence/inventory-52cd8ab.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 63 protokollierte Befunde (B01–B63) am Quellstand geprüft und behoben. Neu in dieser Runde: Nach einem Loop-Vorschlag blieben dessen Naht-/Crossfade-Kennwerte sichtbar, auch wenn der Nutzer Start, Ende oder Crossfade manuell änderte (B63). Die manuellen Handler invalidieren jetzt den Vorschlag; die Anleitung erklärt es.
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-52cd8ab.txt](evidence/target-52cd8ab.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-52cd8ab.txt](evidence/target-52cd8ab.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-52cd8ab-verify.json](evidence/studio-52cd8ab-verify.json), [reject-52cd8ab-verify.json](evidence/reject-52cd8ab-verify.json), [wal-52cd8ab.txt](evidence/wal-52cd8ab.txt)).
- **Python gesamt:** 244 gesammelt, 240 bestanden, 4 übersprungen, Exit 0 ([full-52cd8ab.txt](evidence/full-52cd8ab.txt)); Ziel-Suite 28/28 ([target-52cd8ab.txt](evidence/target-52cd8ab.txt)); SQLite-/WAL-Gate 19/19 ([wal-52cd8ab.txt](evidence/wal-52cd8ab.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-52cd8ab.txt](evidence/desktop-52cd8ab.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit 34 Schritten, Wiedergabe und Export bestanden; inklusive Loop-Vorschlags-Invalidierung nach manuellen Änderungen, Loop-Vorschlag mit Default-Crossfade, Space-Wiederholung ohne Umschalten, Sequenz/Endlos mit markierter Variante bei leerer Suche, Wellenform-Zoom mit Auswahlerhalt, manueller Auflösung einer mehrdeutigen Zuordnung, Request-Vorschau-Invalidierung, Wiedergabeende, Stapel-Schließen/Wiederöffnen, Abbrechen ohne Wiederholen, Quellenwechsel, Variantenkopplung, Vorschlagsübernahme, Entwurfswiederherstellung, Loop-Render, Pfeiltasten-Quellenwechsel, Modal-/Bestätigungs-Tastensperre, Escape-Schließen, Wiedergabestopp, Sequenzstart, Endlos-Runden-Neuberechnung und Suche mit Unterstrich/Quellenangabe; 500er-Skalenlauf mit p50 104 ms/p95 225 ms ([e2e-source-52cd8ab.txt](evidence/e2e-source-52cd8ab.txt), [installed-52cd8ab.txt](evidence/installed-52cd8ab.txt), [scale500-52cd8ab.txt](evidence/scale500-52cd8ab.txt)).
- **UI-Zusatzproben:** 201 Varianten mit Tastatur A/D/S, Bulk/Undo, Auftrags-/Namenspagination, Markdown-Übernahme und manueller Zuordnung ([ui-review-requests-52cd8ab.json](evidence/ui-review-requests-52cd8ab.json)); Vorschlagsprobe vor dem Fix mit altem `L = 1200` trotz Render-Crossfade 600 ([Fehlerprobe](evidence/ui-loop-proposal-stale-before-52cd8ab.txt)) und nach dem Fix mit ausgeblendetem Vorschlag ([Nachprobe](evidence/ui-loop-proposal-stale-after-52cd8ab.txt)); installierter 201-Varianten-Export mit Vorschau 198,40 s, Export 336,66 s und 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-52cd8ab.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-52cd8ab.json](evidence/release-check-52cd8ab.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-52cd8ab.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-095253`: Manifest-SHA256 `e8a3707c07b469e6872cf5ce75040b4583c03a181cd3349d5711ac8dcd8a96f7`, 5480 Dateien inkl. Manifest und Installer, 1169125714 Bytes, 5 Tool-Hashes geprüft ([package-52cd8ab.txt](evidence/package-52cd8ab.txt), [Paketinfo](evidence/package-52cd8ab-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-095253` ([install-52cd8ab.txt](evidence/install-52cd8ab.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-52cd8ab.txt](evidence/verify-52cd8ab.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-52cd8ab-verify.json](evidence/studio-52cd8ab-verify.json), [reject-52cd8ab-verify.json](evidence/reject-52cd8ab-verify.json)).
- Installierter E2E Exit 0, 34 Schritte; technische Wiedergabe 0 → 0,10384 s, 1 Export `foley-noise-01_v001.wav`, 0 Page-Errors ([installed-52cd8ab.txt](evidence/installed-52cd8ab.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-52cd8ab.txt](evidence/desktop-52cd8ab.txt)).
- Das Paket wurde aus Laufzeit-Commit `52cd8ab7f40aa6e519be90424a24e2c85de9621d` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen; G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten begrenzt; ein Job-/Fortschrittsweg für noch größere Läufe ist offen.
