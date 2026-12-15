# Foley Sound Studio – Status

Stand 2026-12-15, Laufzeit-Commit `98d0766781462db0f5f3dd2f13eca5ce2a27caa5`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `98d0766`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-98d0766.txt](evidence/inventory-98d0766.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 33 protokollierte Befunde (B01–B33) am Quellstand geprüft und behoben. Zusätzlich zu B01–B24 wurden manuelle Auftragszuordnung, Stapelverlauf-Pagination, Editor-Tastatur/Review-Aktualisierung, lange Export-/Import-Zeitfenster, Undo-Vertragswerte, Proposal-Übernahme mit Entscheidung, Wellenform nach Teilrender, Loop-Erfolgsanzeige und der serverseitige „Alle gefilterten“-Scope korrigiert.
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-98d0766.txt](evidence/target-98d0766.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-98d0766.txt](evidence/target-98d0766.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-98d0766-verify.json](evidence/studio-98d0766-verify.json), [reject-98d0766-verify.json](evidence/reject-98d0766-verify.json), [wal-98d0766.txt](evidence/wal-98d0766.txt)).
- **Python gesamt:** 242 gesammelt, 238 bestanden, 4 übersprungen, Exit 0 ([full-98d0766.txt](evidence/full-98d0766.txt)). Ziel-Suite 28/28 ([target-98d0766.txt](evidence/target-98d0766.txt)); SQLite-/WAL-Gate 19/19 ([wal-98d0766.txt](evidence/wal-98d0766.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-98d0766.txt](evidence/desktop-98d0766.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit Wiedergabe und Export bestanden; 500er-Skalenlauf mit p50 85 ms/p95 125 ms bestanden ([e2e-source-98d0766.txt](evidence/e2e-source-98d0766.txt), [installed-98d0766.txt](evidence/installed-98d0766.txt), [scale500-98d0766.txt](evidence/scale500-98d0766.txt)).
- **UI-Zusatzproben:** 201 Varianten mit Tastatur A/D/S, Bulk 201 inklusive Undo, Auftrags-/Namenspagination, Markdown-Übernahme und manueller Zuordnung; Stapelverlauf 61 Einträge über zwei Seiten; Teilrender eines 24.000-Frame-Ausschnitts ohne Wellenformfehler ([ui-review-requests-98d0766.json](evidence/ui-review-requests-98d0766.json), [ui-batch-history-98d0766.json](evidence/ui-batch-history-98d0766.json), [ui-render-probe-98d0766.json](evidence/ui-render-probe-98d0766.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-98d0766.json](evidence/release-check-98d0766.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-98d0766.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261215-234820`: Manifest-SHA256 `2204c9f00e0ab72128eb7d8b92f6d425804f91b35f67f4af6035743297462e81`, 5480 Dateien inkl. Manifest und Installer, 1169121824 Bytes, 5 Tool-Hashes geprüft ([package-98d0766.txt](evidence/package-98d0766.txt), [Paketinfo](evidence/package-98d0766-info.json)).
- Neue private Testinstallation `../Studio-Test-20261215-234820` ([install-98d0766.txt](evidence/install-98d0766.txt)); die bisherigen Installationen `../Foley Sound Studio` (r2) und `../Studio-Test-20261215-221717` bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-98d0766.txt](evidence/verify-98d0766.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-98d0766-verify.json](evidence/studio-98d0766-verify.json), [reject-98d0766-verify.json](evidence/reject-98d0766-verify.json)).
- Installierter E2E Exit 0, 11 Schritte; technische Wiedergabe 0 → 0,116897 s, 1 Export `foley-noise-01_v001.wav`, 0 Page-Errors ([installed-98d0766.txt](evidence/installed-98d0766.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-98d0766.txt](evidence/desktop-98d0766.txt)).
- Das Paket wurde aus Laufzeit-Commit `98d0766781462db0f5f3dd2f13eca5ce2a27caa5` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen; G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten begrenzt; ein Job-/Fortschrittsweg für noch größere Läufe ist offen.
