# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `48a017c27fc1d36b393ebf506ab4619ff2353a74`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `48a017c`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-48a017c.txt](evidence/inventory-48a017c.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 44 protokollierte Befunde (B01–B44) am Quellstand geprüft und behoben. Neu in dieser Runde: Globale Review-Tasten änderten bei geöffnetem Dialog Bewertungen im Hintergrund, wenn der Fokus auf dem Auslöser außerhalb lag (B44). Der CenterView ignoriert globale Review-/Wiedergabetasten jetzt bei jedem offenen Modal unabhängig vom Fokus; die Bedienungsanleitung ist klargestellt.
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-48a017c.txt](evidence/target-48a017c.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-48a017c.txt](evidence/target-48a017c.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-48a017c-verify.json](evidence/studio-48a017c-verify.json), [reject-48a017c-verify.json](evidence/reject-48a017c-verify.json), [wal-48a017c.txt](evidence/wal-48a017c.txt)).
- **Python gesamt:** 242 gesammelt, 238 bestanden, 4 übersprungen, Exit 0 ([full-48a017c.txt](evidence/full-48a017c.txt)); Ziel-Suite 28/28 ([target-48a017c.txt](evidence/target-48a017c.txt)); SQLite-/WAL-Gate 19/19 ([wal-48a017c.txt](evidence/wal-48a017c.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-48a017c.txt](evidence/desktop-48a017c.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit 18 Schritten, Wiedergabe und Export bestanden; inklusive Quellenwechsel, Variantenkopplung, Vorschlagsübernahme, Entwurfswiederherstellung, Loop-Render, Batch-Start, Pfeiltasten-Quellenwechsel und Modal-Tastensperre; 500er-Skalenlauf mit p50 79 ms/p95 154 ms ([e2e-source-48a017c.txt](evidence/e2e-source-48a017c.txt), [installed-48a017c.txt](evidence/installed-48a017c.txt), [scale500-48a017c.txt](evidence/scale500-48a017c.txt)).
- **UI-Zusatzproben:** 201 Varianten mit Tastatur A/D/S, Bulk/Undo, Auftrags-/Namenspagination, Markdown-Übernahme und manueller Zuordnung; Modal-Sperre mit unveränderter Bewertung bei geöffnetem Vorschlagsdialog und Fokus außerhalb ([ui-review-requests-48a017c.json](evidence/ui-review-requests-48a017c.json), [ui-modal-shortcut-48a017c.txt](evidence/ui-modal-shortcut-48a017c.txt)); installierter 201-Varianten-Export mit Vorschau 85,09 s, Export 169,26 s und 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-48a017c.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-48a017c.json](evidence/release-check-48a017c.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-48a017c.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-022157`: Manifest-SHA256 `3556be5d32be06b49269ff862bb568e8d789fabad2bc4812cf8601d80d20888a`, 5480 Dateien inkl. Manifest und Installer, 1169122767 Bytes, 5 Tool-Hashes geprüft ([package-48a017c.txt](evidence/package-48a017c.txt), [Paketinfo](evidence/package-48a017c-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-022157` ([install-48a017c.txt](evidence/install-48a017c.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-48a017c.txt](evidence/verify-48a017c.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-48a017c-verify.json](evidence/studio-48a017c-verify.json), [reject-48a017c-verify.json](evidence/reject-48a017c-verify.json)).
- Installierter E2E Exit 0, 18 Schritte; technische Wiedergabe 0 → 0,086568 s, 1 Export `foley-noise-01_v001.wav`, 0 Page-Errors ([installed-48a017c.txt](evidence/installed-48a017c.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-48a017c.txt](evidence/desktop-48a017c.txt)).
- Das Paket wurde aus Laufzeit-Commit `48a017c27fc1d36b393ebf506ab4619ff2353a74` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen; G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten begrenzt; ein Job-/Fortschrittsweg für noch größere Läufe ist offen.
