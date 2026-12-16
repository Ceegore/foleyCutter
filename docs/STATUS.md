# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `85da898ffecc04d83632b4ada52f28cfeec0c325`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `85da898`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-85da898.txt](evidence/inventory-85da898.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 57 protokollierte Befunde (B01–B57) am Quellstand geprüft und behoben. Neu in dieser Runde: Nach dem Entfernen des letzten Treffers der aktuellen Seite aus einem Filter blieb die Liste auf der leeren Folgeseite stehen (B57). Der Seitenoffset wird jetzt auf die letzte gültige Seite geklemmt.
- **Test-Harness:** Der E2E prüfte den Export-Button unmittelbar nach „accept“ und konnte vor dem asynchronen Store-Update scheitern. Der Test wartet jetzt auf den aktiven Export-Button (Test-Commit `55bd4178b4a6bb24676bc9ff52884c50def9b185`, nicht Teil des Pakets).
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-85da898.txt](evidence/target-85da898.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-85da898.txt](evidence/target-85da898.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-85da898-verify.json](evidence/studio-85da898-verify.json), [reject-85da898-verify.json](evidence/reject-85da898-verify.json), [wal-85da898.txt](evidence/wal-85da898.txt)).
- **Python gesamt:** 243 gesammelt, 239 bestanden, 4 übersprungen, Exit 0 ([full-85da898.txt](evidence/full-85da898.txt)); Ziel-Suite 28/28 ([target-85da898.txt](evidence/target-85da898.txt)); SQLite-/WAL-Gate 19/19 ([wal-85da898.txt](evidence/wal-85da898.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-85da898.txt](evidence/desktop-85da898.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit 28 Schritten, Wiedergabe und Export bestanden; inklusive Filter-Seitenklemmung (UI-Probe), Request-Vorschau-Invalidierung, Wiedergabeende, Stapel-Schließen/Wiederöffnen, Abbrechen ohne Wiederholen, Quellenwechsel, Variantenkopplung, Vorschlagsübernahme, Entwurfswiederherstellung, Loop-Render, Pfeiltasten-Quellenwechsel, Modal-/Bestätigungs-Tastensperre, Escape-Schließen, Wiedergabestopp, Sequenzstart, Endlos-Runden-Neuberechnung und Suche mit Unterstrich/Quellenangabe; 500er-Skalenlauf mit p50 71 ms/p95 115 ms ([e2e-source-85da898.txt](evidence/e2e-source-85da898.txt), [installed-85da898.txt](evidence/installed-85da898.txt), [scale500-85da898.txt](evidence/scale500-85da898.txt)).
- **UI-Zusatzproben:** 201 Varianten mit Tastatur A/D/S, Bulk/Undo, Auftrags-/Namenspagination, Markdown-Übernahme und manueller Zuordnung ([ui-review-requests-85da898.json](evidence/ui-review-requests-85da898.json)); Filter-Probe: nach Wegfall des letzten Seiteneintrags 200 Zeilen und Pager „1–200 von 200“ ([Log](evidence/ui-filter-lastpage-85da898.txt)); installierter 201-Varianten-Export mit Vorschau 88,65 s, Export 169,77 s und 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-85da898.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-85da898.json](evidence/release-check-85da898.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-85da898.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-065921`: Manifest-SHA256 `068ba35b050d948ab6c92c66de8f56fe6c0776a6cfb7ef71938f97f73fb6cdfa`, 5480 Dateien inkl. Manifest und Installer, 1169125281 Bytes, 5 Tool-Hashes geprüft ([package-85da898.txt](evidence/package-85da898.txt), [Paketinfo](evidence/package-85da898-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-065921` ([install-85da898.txt](evidence/install-85da898.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-85da898.txt](evidence/verify-85da898.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-85da898-verify.json](evidence/studio-85da898-verify.json), [reject-85da898-verify.json](evidence/reject-85da898-verify.json)).
- Installierter E2E Exit 0, 28 Schritte; technische Wiedergabe 0 → 0,119981 s, 1 Export `foley-noise-01_v001.wav`, 0 Page-Errors; nach der Test-Harness-Stabilisierung ([installed-85da898.txt](evidence/installed-85da898.txt), erster Lauf mit Rennen: [installed-race-85da898.txt](evidence/installed-race-85da898.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-85da898.txt](evidence/desktop-85da898.txt)).
- Das Paket wurde aus Laufzeit-Commit `85da898ffecc04d83632b4ada52f28cfeec0c325` gebaut; der Testfix `55bd417…` und die nachfolgende Dokumentation sind nicht Teil des Pakets.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen; G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten begrenzt; ein Job-/Fortschrittsweg für noch größere Läufe ist offen.
