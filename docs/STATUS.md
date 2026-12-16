# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `d2d2a48818561a9054e0c11cf122fdddf767c470`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `d2d2a48`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-d2d2a48.txt](evidence/inventory-d2d2a48.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 52 protokollierte Befunde (B01–B52) am Quellstand geprüft und behoben. Neu in dieser Runde: Escape schloss geöffnete Dialoge nicht (B52). Vorschläge, Loop, Stapel, Aufträge und die Bulk-Bestätigung schließen jetzt per Escape; gesperrte Dialoge ignorieren Escape, solange ihre Aktion läuft. Der Exportdialog behält seinen eigenen Handler.
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-d2d2a48.txt](evidence/target-d2d2a48.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-d2d2a48.txt](evidence/target-d2d2a48.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-d2d2a48-verify.json](evidence/studio-d2d2a48-verify.json), [reject-d2d2a48-verify.json](evidence/reject-d2d2a48-verify.json), [wal-d2d2a48.txt](evidence/wal-d2d2a48.txt)).
- **Python gesamt:** 243 gesammelt, 239 bestanden, 4 übersprungen, Exit 0 ([full-d2d2a48.txt](evidence/full-d2d2a48.txt)); Ziel-Suite 28/28 ([target-d2d2a48.txt](evidence/target-d2d2a48.txt)); SQLite-/WAL-Gate 19/19 ([wal-d2d2a48.txt](evidence/wal-d2d2a48.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-d2d2a48.txt](evidence/desktop-d2d2a48.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit 25 Schritten, Wiedergabe und Export bestanden; inklusive Quellenwechsel, Variantenkopplung, Vorschlagsübernahme, Entwurfswiederherstellung, Loop-Render, Batch-Start, Pfeiltasten-Quellenwechsel, Modal-/Bestätigungs-Tastensperre, Wiedergabestopp bei neuer Revision/Ablehnen, Sequenzstart bei aktiver Variante, Endlos-Runden-Neuberechnung, Suche mit Unterstrich/Quellenangabe und Dialog-Schließen per Escape; 500er-Skalenlauf mit p50 70 ms/p95 117 ms ([e2e-source-d2d2a48.txt](evidence/e2e-source-d2d2a48.txt), [installed-d2d2a48.txt](evidence/installed-d2d2a48.txt), [scale500-d2d2a48.txt](evidence/scale500-d2d2a48.txt)).
- **UI-Zusatzproben:** 201 Varianten mit Tastatur A/D/S, Bulk/Undo, Auftrags-/Namenspagination, Markdown-Übernahme und manueller Zuordnung ([ui-review-requests-d2d2a48.json](evidence/ui-review-requests-d2d2a48.json)); Escape-Probe schließt Vorschläge, Loop, Stapel, Aufträge und Bulk-Bestätigung ([Log](evidence/ui-escape-dialogs-d2d2a48.txt)); installierter 201-Varianten-Export mit Vorschau 86,82 s, Export 164,27 s und 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-d2d2a48.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-d2d2a48.json](evidence/release-check-d2d2a48.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-d2d2a48.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-050442`: Manifest-SHA256 `228e363aeb65d357a3fc95260983056b6acf725943ca88cc8956d25302f6aa2f`, 5480 Dateien inkl. Manifest und Installer, 1169124926 Bytes, 5 Tool-Hashes geprüft ([package-d2d2a48.txt](evidence/package-d2d2a48.txt), [Paketinfo](evidence/package-d2d2a48-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-050442` ([install-d2d2a48.txt](evidence/install-d2d2a48.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-d2d2a48.txt](evidence/verify-d2d2a48.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-d2d2a48-verify.json](evidence/studio-d2d2a48-verify.json), [reject-d2d2a48-verify.json](evidence/reject-d2d2a48-verify.json)).
- Installierter E2E Exit 0, 25 Schritte; technische Wiedergabe 0 → 0,114215 s, 1 Export `foley-noise-01_v001.wav`, 0 Page-Errors ([installed-d2d2a48.txt](evidence/installed-d2d2a48.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-d2d2a48.txt](evidence/desktop-d2d2a48.txt)).
- Das Paket wurde aus Laufzeit-Commit `d2d2a48818561a9054e0c11cf122fdddf767c470` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen; G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten begrenzt; ein Job-/Fortschrittsweg für noch größere Läufe ist offen.
