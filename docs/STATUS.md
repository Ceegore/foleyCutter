# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `ae1a7ec2964c727625d1585a3d682c7793d5317d`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `ae1a7ec`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-ae1a7ec.txt](evidence/inventory-ae1a7ec.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 45 protokollierte Befunde (B01–B45) am Quellstand geprüft und behoben. Neu in dieser Runde: Laufende Loop-Wiedergabe wurde bei Ablehnen der aktiven Variante oder beim Aktivieren einer neuen Revision nicht beendet (B45, T21). Der Wiedergabeschutz umfasst jetzt auch Revisions-ID und Ablehnungsstatus; die Anleitung beschreibt das Ende der Wiedergabe bei Quellen-/Variantenwechsel, Ablehnen und neuer Revision.
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-ae1a7ec.txt](evidence/target-ae1a7ec.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-ae1a7ec.txt](evidence/target-ae1a7ec.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-ae1a7ec-verify.json](evidence/studio-ae1a7ec-verify.json), [reject-ae1a7ec-verify.json](evidence/reject-ae1a7ec-verify.json), [wal-ae1a7ec.txt](evidence/wal-ae1a7ec.txt)).
- **Python gesamt:** 242 gesammelt, 238 bestanden, 4 übersprungen, Exit 0 ([full-ae1a7ec.txt](evidence/full-ae1a7ec.txt)); Ziel-Suite 28/28 ([target-ae1a7ec.txt](evidence/target-ae1a7ec.txt)); SQLite-/WAL-Gate 19/19 ([wal-ae1a7ec.txt](evidence/wal-ae1a7ec.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-ae1a7ec.txt](evidence/desktop-ae1a7ec.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit 20 Schritten, Wiedergabe und Export bestanden; inklusive Quellenwechsel, Variantenkopplung, Vorschlagsübernahme, Entwurfswiederherstellung, Loop-Render, Batch-Start, Pfeiltasten-Quellenwechsel, Modal-Tastensperre sowie Wiedergabestopp bei neuer Revision und Ablehnen; 500er-Skalenlauf mit p50 70 ms/p95 110 ms ([e2e-source-ae1a7ec.txt](evidence/e2e-source-ae1a7ec.txt), [installed-ae1a7ec.txt](evidence/installed-ae1a7ec.txt), [scale500-ae1a7ec.txt](evidence/scale500-ae1a7ec.txt)).
- **UI-Zusatzproben:** 201 Varianten mit Tastatur A/D/S, Bulk/Undo, Auftrags-/Namenspagination, Markdown-Übernahme und manueller Zuordnung; Wiedergabestopp nach Ablehnen bzw. neuer Revision inklusive stagnierender Play-Aufrufe ([ui-review-requests-ae1a7ec.json](evidence/ui-review-requests-ae1a7ec.json), [Ablehnungsprobe](evidence/ui-playback-reject-ae1a7ec.txt), [Revisionsprobe](evidence/ui-playback-revision-ae1a7ec.txt)); installierter 201-Varianten-Export mit Vorschau 87,82 s, Export 166,69 s und 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-ae1a7ec.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-ae1a7ec.json](evidence/release-check-ae1a7ec.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-ae1a7ec.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-025855`: Manifest-SHA256 `0f96c447e8936529abd34347a07cbd50cd4594d81ae241401f72600d32c9cf1b`, 5480 Dateien inkl. Manifest und Installer, 1169122837 Bytes, 5 Tool-Hashes geprüft ([package-ae1a7ec.txt](evidence/package-ae1a7ec.txt), [Paketinfo](evidence/package-ae1a7ec-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-025855` ([install-ae1a7ec.txt](evidence/install-ae1a7ec.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-ae1a7ec.txt](evidence/verify-ae1a7ec.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-ae1a7ec-verify.json](evidence/studio-ae1a7ec-verify.json), [reject-ae1a7ec-verify.json](evidence/reject-ae1a7ec-verify.json)).
- Installierter E2E Exit 0, 20 Schritte; technische Wiedergabe 0 → 0,131177 s, 1 Export `foley-noise-01_v001.wav`, 0 Page-Errors ([installed-ae1a7ec.txt](evidence/installed-ae1a7ec.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-ae1a7ec.txt](evidence/desktop-ae1a7ec.txt)).
- Das Paket wurde aus Laufzeit-Commit `ae1a7ec2964c727625d1585a3d682c7793d5317d` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen; G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten begrenzt; ein Job-/Fortschrittsweg für noch größere Läufe ist offen.
