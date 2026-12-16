# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `dceafcc1dc170f16c681394432a002351f70463b`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `dceafcc`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-dceafcc.txt](evidence/inventory-dceafcc.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 54 protokollierte Befunde (B01–B54) am Quellstand geprüft und behoben. Neu in dieser Runde: „Wiederholen“ war für endgültig abgebrochene Stapel aktiv; ein Klick lief in `BATCH_STATE` (B54). `cancelled` ist aus den Retry-Bedingungen entfernt.
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-dceafcc.txt](evidence/target-dceafcc.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-dceafcc.txt](evidence/target-dceafcc.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-dceafcc-verify.json](evidence/studio-dceafcc-verify.json), [reject-dceafcc-verify.json](evidence/reject-dceafcc-verify.json), [wal-dceafcc.txt](evidence/wal-dceafcc.txt)).
- **Python gesamt:** 243 gesammelt, 239 bestanden, 4 übersprungen, Exit 0 ([full-dceafcc.txt](evidence/full-dceafcc.txt)); Ziel-Suite 28/28 ([target-dceafcc.txt](evidence/target-dceafcc.txt)); SQLite-/WAL-Gate 19/19 ([wal-dceafcc.txt](evidence/wal-dceafcc.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-dceafcc.txt](evidence/desktop-dceafcc.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit 26 Schritten, Wiedergabe und Export bestanden; inklusive Stapel-Schließen/Wiederöffnen, Abbrechen mit deaktiviertem Wiederholen, Quellenwechsel, Variantenkopplung, Vorschlagsübernahme, Entwurfswiederherstellung, Loop-Render, Pfeiltasten-Quellenwechsel, Modal-/Bestätigungs-Tastensperre, Escape-Schließen, Wiedergabestopp bei neuer Revision/Ablehnen, Sequenzstart bei aktiver Variante, Endlos-Runden-Neuberechnung und Suche mit Unterstrich/Quellenangabe; 500er-Skalenlauf mit p50 79 ms/p95 126 ms ([e2e-source-dceafcc.txt](evidence/e2e-source-dceafcc.txt), [installed-dceafcc.txt](evidence/installed-dceafcc.txt), [scale500-dceafcc.txt](evidence/scale500-dceafcc.txt)).
- **UI-Zusatzproben:** 201 Varianten mit Tastatur A/D/S, Bulk/Undo, Auftrags-/Namenspagination, Markdown-Übernahme und manueller Zuordnung ([ui-review-requests-dceafcc.json](evidence/ui-review-requests-dceafcc.json)); Abbruch-Probe: „Wiederholen“ bei `ABGEBROCHEN` deaktiviert ([Log](evidence/ui-batch-cancel-retry-dceafcc.txt)); installierter 201-Varianten-Export mit Vorschau 89,96 s, Export 177,52 s und 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-dceafcc.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-dceafcc.json](evidence/release-check-dceafcc.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-dceafcc.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-055000`: Manifest-SHA256 `053a8ac43c0937935381468c0f6cbb35f2db13642cc85c2d57dc43a2a08ab734`, 5480 Dateien inkl. Manifest und Installer, 1169125163 Bytes, 5 Tool-Hashes geprüft ([package-dceafcc.txt](evidence/package-dceafcc.txt), [Paketinfo](evidence/package-dceafcc-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-055000` ([install-dceafcc.txt](evidence/install-dceafcc.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-dceafcc.txt](evidence/verify-dceafcc.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-dceafcc-verify.json](evidence/studio-dceafcc-verify.json), [reject-dceafcc-verify.json](evidence/reject-dceafcc-verify.json)).
- Installierter E2E Exit 0, 26 Schritte; technische Wiedergabe 0 → 0,109488 s, 1 Export `foley-noise-01_v001.wav`, 0 Page-Errors ([installed-dceafcc.txt](evidence/installed-dceafcc.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-dceafcc.txt](evidence/desktop-dceafcc.txt)).
- Das Paket wurde aus Laufzeit-Commit `dceafcc1dc170f16c681394432a002351f70463b` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen; G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten begrenzt; ein Job-/Fortschrittsweg für noch größere Läufe ist offen.
