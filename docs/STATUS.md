# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `f1760fab90960f247933c9314e6f5d7b493b9d75`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `f1760fa`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-f1760fa.txt](evidence/inventory-f1760fa.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 56 protokollierte Befunde (B01–B56) am Quellstand geprüft und behoben. Neu in dieser Runde: Nach einer Textänderung im Auftragseditor blieben die alte Request-Vorschau und ein aktiver „Übernehmen“-Button stehen (B56). Jede Textänderung invalidiert jetzt Vorschau, Warnungsbestätigung und Commit-Meldung.
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-f1760fa.txt](evidence/target-f1760fa.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-f1760fa.txt](evidence/target-f1760fa.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-f1760fa-verify.json](evidence/studio-f1760fa-verify.json), [reject-f1760fa-verify.json](evidence/reject-f1760fa-verify.json), [wal-f1760fa.txt](evidence/wal-f1760fa.txt)).
- **Python gesamt:** 243 gesammelt, 239 bestanden, 4 übersprungen, Exit 0 ([full-f1760fa.txt](evidence/full-f1760fa.txt)); Ziel-Suite 28/28 ([target-f1760fa.txt](evidence/target-f1760fa.txt)); SQLite-/WAL-Gate 19/19 ([wal-f1760fa.txt](evidence/wal-f1760fa.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-f1760fa.txt](evidence/desktop-f1760fa.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit 28 Schritten, Wiedergabe und Export bestanden; inklusive Request-Vorschau-Invalidierung nach Textänderung, Leertaste nach Wiedergabeende, Stapel-Schließen/Wiederöffnen, Abbrechen ohne Wiederholen, Quellenwechsel, Variantenkopplung, Vorschlagsübernahme, Entwurfswiederherstellung, Loop-Render, Pfeiltasten-Quellenwechsel, Modal-/Bestätigungs-Tastensperre, Escape-Schließen, Wiedergabestopp, Sequenzstart, Endlos-Runden-Neuberechnung und Suche mit Unterstrich/Quellenangabe; 500er-Skalenlauf mit p50 73 ms/p95 122 ms ([e2e-source-f1760fa.txt](evidence/e2e-source-f1760fa.txt), [installed-f1760fa.txt](evidence/installed-f1760fa.txt), [scale500-f1760fa.txt](evidence/scale500-f1760fa.txt)).
- **UI-Zusatzproben:** 201 Varianten mit Tastatur A/D/S, Bulk/Undo, Auftrags-/Namenspagination, Markdown-Übernahme und manueller Zuordnung ([ui-review-requests-f1760fa.json](evidence/ui-review-requests-f1760fa.json)); der neue E2E-Schritt scheitert am zuvor installierten Paket `20261216-061259` nach 27 Schritten und besteht am Quellstand ([Negativlauf](evidence/e2e-oldinstall-f1760fa.txt)); installierter 201-Varianten-Export mit Vorschau 88,77 s, Export 168,74 s und 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-f1760fa.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-f1760fa.json](evidence/release-check-f1760fa.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-f1760fa.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-063542`: Manifest-SHA256 `d7934d7f3c68f150ace075caa1041dd474de31fdec463d13973b6c49b5d38eef`, 5480 Dateien inkl. Manifest und Installer, 1169125207 Bytes, 5 Tool-Hashes geprüft ([package-f1760fa.txt](evidence/package-f1760fa.txt), [Paketinfo](evidence/package-f1760fa-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-063542` ([install-f1760fa.txt](evidence/install-f1760fa.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-f1760fa.txt](evidence/verify-f1760fa.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-f1760fa-verify.json](evidence/studio-f1760fa-verify.json), [reject-f1760fa-verify.json](evidence/reject-f1760fa-verify.json)).
- Installierter E2E Exit 0, 28 Schritte; technische Wiedergabe 0 → 0,118534 s, 1 Export `foley-noise-01_v001.wav`, 0 Page-Errors ([installed-f1760fa.txt](evidence/installed-f1760fa.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-f1760fa.txt](evidence/desktop-f1760fa.txt)).
- Das Paket wurde aus Laufzeit-Commit `f1760fab90960f247933c9314e6f5d7b493b9d75` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen; G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten begrenzt; ein Job-/Fortschrittsweg für noch größere Läufe ist offen.
