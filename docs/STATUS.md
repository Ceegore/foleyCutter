# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `7199e5d003d26fe1675769e7880bdba374023581`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `7199e5d`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-7199e5d.txt](evidence/inventory-7199e5d.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 41 protokollierte Befunde (B01–B41) am Quellstand geprüft und behoben. Neu in dieser Runde: Loop-Render setzt Quellen-/Editorzustand nun korrekt fort (B40), Batch-Start/-Ende lässt die aktive Quelle unverändert (B41). Zusätzlich prüft der Produkt-E2E jetzt Loop-Render und Batch-Start.
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-7199e5d.txt](evidence/target-7199e5d.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-7199e5d.txt](evidence/target-7199e5d.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-7199e5d-verify.json](evidence/studio-7199e5d-verify.json), [reject-7199e5d-verify.json](evidence/reject-7199e5d-verify.json), [wal-7199e5d.txt](evidence/wal-7199e5d.txt)).
- **Python gesamt:** 242 gesammelt, 238 bestanden, 4 übersprungen, Exit 0 ([full-7199e5d.txt](evidence/full-7199e5d.txt)). Ziel-Suite 28/28 ([target-7199e5d.txt](evidence/target-7199e5d.txt)); SQLite-/WAL-Gate 19/19 ([wal-7199e5d.txt](evidence/wal-7199e5d.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-7199e5d.txt](evidence/desktop-7199e5d.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit Wiedergabe und Export bestanden; der Produkt-E2E prüft nun 16 Schritte inklusive Quellenwechsel, Variantenkopplung, Vorschlagsübernahme, Entwurfswiederherstellung, Loop-Render und Batch-Start; 500er-Skalenlauf mit p50 75 ms/p95 119 ms ([e2e-source-7199e5d.txt](evidence/e2e-source-7199e5d.txt), [installed-7199e5d.txt](evidence/installed-7199e5d.txt), [scale500-7199e5d.txt](evidence/scale500-7199e5d.txt)).
- **UI-Zusatzproben:** 201 Varianten mit Tastatur A/D/S, Bulk/Undo, Auftrags-/Namenspagination, Markdown-Übernahme und manueller Zuordnung; Loop- und Batch-Proben mit erhaltenem Zustand ([ui-review-requests-7199e5d.json](evidence/ui-review-requests-7199e5d.json), [ui-loop-7199e5d.txt](evidence/ui-loop-7199e5d.txt), [ui-batch-start-7199e5d.txt](evidence/ui-batch-start-7199e5d.txt)). Installierter 201-Varianten-Export: Vorschau 92,45 s, Export 182,66 s, 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-7199e5d.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-7199e5d.json](evidence/release-check-7199e5d.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-7199e5d.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-010346`: Manifest-SHA256 `7076e1a526a23b3948f069249757c9eeaf1676a7bbbbb5dc595ad66f03b5fa44`, 5480 Dateien inkl. Manifest und Installer, 1169122456 Bytes, 5 Tool-Hashes geprüft ([package-7199e5d.txt](evidence/package-7199e5d.txt), [Paketinfo](evidence/package-7199e5d-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-010346` ([install-7199e5d.txt](evidence/install-7199e5d.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-7199e5d.txt](evidence/verify-7199e5d.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-7199e5d-verify.json](evidence/studio-7199e5d-verify.json), [reject-7199e5d-verify.json](evidence/reject-7199e5d-verify.json)).
- Installierter E2E Exit 0, 16 Schritte; technische Wiedergabe 0 → 0,128227 s, 1 Export `foley-noise-01_v001.wav`, 0 Page-Errors ([installed-7199e5d.txt](evidence/installed-7199e5d.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-7199e5d.txt](evidence/desktop-7199e5d.txt)).
- Das Paket wurde aus Laufzeit-Commit `7199e5d003d26fe1675769e7880bdba374023581` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen; G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten begrenzt; ein Job-/Fortschrittsweg für noch größere Läufe ist offen.
