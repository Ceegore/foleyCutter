# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `b2917a81053f4f7d2ef7f3b40bf5316762d496cf`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `b2917a8`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-b2917a8.txt](evidence/inventory-b2917a8.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 48 protokollierte Befunde (B01–B48) am Quellstand geprüft und behoben. Neu in dieser Runde: Sequenz/Endlos spielten nur die aktuelle Seite und Endlos berechnete die Runde nicht neu (B48). Die Spielliste umfasst jetzt alle markierten bzw. gefilterten nicht abgelehnten Varianten über alle Seiten; Endlos bestimmt die Liste zu Beginn jeder Runde neu, lässt abgelehnte/entfernte Varianten aus und stoppt bei leerer Liste.
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-b2917a8.txt](evidence/target-b2917a8.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-b2917a8.txt](evidence/target-b2917a8.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-b2917a8-verify.json](evidence/studio-b2917a8-verify.json), [reject-b2917a8-verify.json](evidence/reject-b2917a8-verify.json), [wal-b2917a8.txt](evidence/wal-b2917a8.txt)).
- **Python gesamt:** 242 gesammelt, 238 bestanden, 4 übersprungen, Exit 0 ([full-b2917a8.txt](evidence/full-b2917a8.txt)); Ziel-Suite 28/28 ([target-b2917a8.txt](evidence/target-b2917a8.txt)); SQLite-/WAL-Gate 19/19 ([wal-b2917a8.txt](evidence/wal-b2917a8.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-b2917a8.txt](evidence/desktop-b2917a8.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit 23 Schritten, Wiedergabe und Export bestanden; inklusive Quellenwechsel, Variantenkopplung, Vorschlagsübernahme, Entwurfswiederherstellung, Loop-Render, Batch-Start, Pfeiltasten-Quellenwechsel, Modal-/Bestätigungs-Tastensperre, Wiedergabestopp bei neuer Revision/Ablehnen, Sequenzstart bei aktiver Variante und Endlos-Runden-Neuberechnung; 500er-Skalenlauf mit p50 85 ms/p95 138 ms ([e2e-source-b2917a8.txt](evidence/e2e-source-b2917a8.txt), [installed-b2917a8.txt](evidence/installed-b2917a8.txt), [scale500-b2917a8.txt](evidence/scale500-b2917a8.txt)).
- **UI-Zusatzproben:** 201 Varianten mit Tastatur A/D/S, Bulk/Undo, Auftrags-/Namenspagination, Markdown-Übernahme und manueller Zuordnung ([ui-review-requests-b2917a8.json](evidence/ui-review-requests-b2917a8.json)); Sequenz über zwei Seiten mit je einer markierten Variante (2 Play-Aufrufe, [Log](evidence/ui-sequence-pages-b2917a8.txt)); unmarkierte Sequenz über alle 201 Varianten ([Log](evidence/ui-sequence-allpages-b2917a8.txt)); Sequenzstart bei aktiver 0,5-s-Variante ([Log](evidence/ui-sequence-start-b2917a8.txt)); Endlos stoppt nach Wegfall der markierten Varianten ([Log](evidence/ui-sequence-rounds-b2917a8.txt)); installierter 201-Varianten-Export mit Vorschau 86,67 s, Export 168,76 s und 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-b2917a8.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-b2917a8.json](evidence/release-check-b2917a8.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-b2917a8.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-041750`: Manifest-SHA256 `00ab4c569b8e017f3941b1084ceeeaf18f4f1c21d32e06c05ecc608cdff7d513`, 5480 Dateien inkl. Manifest und Installer, 1169123892 Bytes, 5 Tool-Hashes geprüft ([package-b2917a8.txt](evidence/package-b2917a8.txt), [Paketinfo](evidence/package-b2917a8-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-041750` ([install-b2917a8.txt](evidence/install-b2917a8.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-b2917a8.txt](evidence/verify-b2917a8.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-b2917a8-verify.json](evidence/studio-b2917a8-verify.json), [reject-b2917a8-verify.json](evidence/reject-b2917a8-verify.json)).
- Installierter E2E Exit 0, 23 Schritte; technische Wiedergabe 0 → 0,111083 s, 1 Export `foley-noise-01_v001.wav`, 0 Page-Errors ([installed-b2917a8.txt](evidence/installed-b2917a8.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-b2917a8.txt](evidence/desktop-b2917a8.txt)).
- Das Paket wurde aus Laufzeit-Commit `b2917a81053f4f7d2ef7f3b40bf5316762d496cf` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen; G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten begrenzt; ein Job-/Fortschrittsweg für noch größere Läufe ist offen.
