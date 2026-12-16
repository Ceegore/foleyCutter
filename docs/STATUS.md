# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `eee8df72a0413d1b9133ef80a3fbb0e8cb24213a`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `eee8df7`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-eee8df7.txt](evidence/inventory-eee8df7.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 46 protokollierte Befunde (B01–B46) am Quellstand geprüft und behoben. Neu in dieser Runde: Sequenz/Endlos starteten immer bei der ersten sichtbaren Variante statt bei der ausgewählten Variante bzw. der ersten gefilterten (B46). Die Spielliste wird jetzt für die Runde auf die ausgewählte Variante rotiert, sofern sie enthalten ist; die Bedienungsanleitung beschreibt den Start.
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-eee8df7.txt](evidence/target-eee8df7.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-eee8df7.txt](evidence/target-eee8df7.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-eee8df7-verify.json](evidence/studio-eee8df7-verify.json), [reject-eee8df7-verify.json](evidence/reject-eee8df7-verify.json), [wal-eee8df7.txt](evidence/wal-eee8df7.txt)).
- **Python gesamt:** 242 gesammelt, 238 bestanden, 4 übersprungen, Exit 0 ([full-eee8df7.txt](evidence/full-eee8df7.txt)); Ziel-Suite 28/28 ([target-eee8df7.txt](evidence/target-eee8df7.txt)); SQLite-/WAL-Gate 19/19 ([wal-eee8df7.txt](evidence/wal-eee8df7.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-eee8df7.txt](evidence/desktop-eee8df7.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit 21 Schritten, Wiedergabe und Export bestanden; inklusive Quellenwechsel, Variantenkopplung, Vorschlagsübernahme, Entwurfswiederherstellung, Loop-Render, Batch-Start, Pfeiltasten-Quellenwechsel, Modal-Tastensperre, Wiedergabestopp bei neuer Revision/Ablehnen und Sequenzstart bei aktiver Variante; 500er-Skalenlauf mit p50 71 ms/p95 127 ms ([e2e-source-eee8df7.txt](evidence/e2e-source-eee8df7.txt), [installed-eee8df7.txt](evidence/installed-eee8df7.txt), [scale500-eee8df7.txt](evidence/scale500-eee8df7.txt)).
- **UI-Zusatzproben:** 201 Varianten mit Tastatur A/D/S, Bulk/Undo, Auftrags-/Namenspagination, Markdown-Übernahme und manueller Zuordnung; Sequenzstart mit ausgewählter 0,5-s-Variante statt erster 0,121-s-Variante ([ui-review-requests-eee8df7.json](evidence/ui-review-requests-eee8df7.json), [Sequenzprobe](evidence/ui-sequence-start-eee8df7.txt)); installierter 201-Varianten-Export mit Vorschau 84,00 s, Export 164,25 s und 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-eee8df7.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-eee8df7.json](evidence/release-check-eee8df7.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-eee8df7.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-032327`: Manifest-SHA256 `1d006ecc7dd0a36e4f69cc0c72aba390ef013f390dfabf538f98b2dba2b6dad0`, 5480 Dateien inkl. Manifest und Installer, 1169122923 Bytes, 5 Tool-Hashes geprüft ([package-eee8df7.txt](evidence/package-eee8df7.txt), [Paketinfo](evidence/package-eee8df7-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-032327` ([install-eee8df7.txt](evidence/install-eee8df7.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-eee8df7.txt](evidence/verify-eee8df7.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-eee8df7-verify.json](evidence/studio-eee8df7-verify.json), [reject-eee8df7-verify.json](evidence/reject-eee8df7-verify.json)).
- Installierter E2E Exit 0, 21 Schritte; technische Wiedergabe 0 → 0,105919 s, 1 Export `foley-noise-01_v001.wav`, 0 Page-Errors ([installed-eee8df7.txt](evidence/installed-eee8df7.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-eee8df7.txt](evidence/desktop-eee8df7.txt)).
- Das Paket wurde aus Laufzeit-Commit `eee8df72a0413d1b9133ef80a3fbb0e8cb24213a` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen; G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten begrenzt; ein Job-/Fortschrittsweg für noch größere Läufe ist offen.
