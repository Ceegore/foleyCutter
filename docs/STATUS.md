# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `c84bfbf22b41391d08d4636765d25e80b3587755`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `c84bfbf`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-c84bfbf.txt](evidence/inventory-c84bfbf.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 51 protokollierte Befunde (B01–B51) am Quellstand geprüft und behoben. Neu in dieser Runde: Die Suche fand Namen mit Unterstrichen und Quellenangaben nicht (B49). Sie arbeitet jetzt als literale Teilstringsuche auf Kandidatenname, Quellenname und Quellen-Alias. Zwei Anleitungskorrekturen: 500 Quellen pro Stapel statt 32 (B50); „Verwerfen“ verwirft und belässt den Eintrag sichtbar, statt zu löschen (B51).
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-c84bfbf.txt](evidence/target-c84bfbf.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-c84bfbf.txt](evidence/target-c84bfbf.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-c84bfbf-verify.json](evidence/studio-c84bfbf-verify.json), [reject-c84bfbf-verify.json](evidence/reject-c84bfbf-verify.json), [wal-c84bfbf.txt](evidence/wal-c84bfbf.txt)).
- **Python gesamt:** 243 gesammelt, 239 bestanden, 4 übersprungen, Exit 0 ([full-c84bfbf.txt](evidence/full-c84bfbf.txt)); Ziel-Suite 28/28 ([target-c84bfbf.txt](evidence/target-c84bfbf.txt)); SQLite-/WAL-Gate 19/19 ([wal-c84bfbf.txt](evidence/wal-c84bfbf.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-c84bfbf.txt](evidence/desktop-c84bfbf.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit 24 Schritten, Wiedergabe und Export bestanden; inklusive Quellenwechsel, Variantenkopplung, Vorschlagsübernahme, Entwurfswiederherstellung, Loop-Render, Batch-Start, Pfeiltasten-Quellenwechsel, Modal-/Bestätigungs-Tastensperre, Wiedergabestopp bei neuer Revision/Ablehnen, Sequenzstart bei aktiver Variante, Endlos-Runden-Neuberechnung und Suche mit Unterstrich/Quellenangabe; 500er-Skalenlauf mit p50 70 ms/p95 100 ms ([e2e-source-c84bfbf.txt](evidence/e2e-source-c84bfbf.txt), [installed-c84bfbf.txt](evidence/installed-c84bfbf.txt), [scale500-c84bfbf.txt](evidence/scale500-c84bfbf.txt)).
- **UI-Zusatzproben:** 201 Varianten mit Tastatur A/D/S, Bulk/Undo, Auftrags-/Namenspagination, Markdown-Übernahme und manueller Zuordnung ([ui-review-requests-c84bfbf.json](evidence/ui-review-requests-c84bfbf.json)); installierter 201-Varianten-Export mit Vorschau 83,80 s, Export 161,58 s und 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-c84bfbf.json)); Engine-Suchtest bestanden ([Log](evidence/search-test-c84bfbf.txt)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-c84bfbf.json](evidence/release-check-c84bfbf.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-c84bfbf.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-044218`: Manifest-SHA256 `a66f6f0d17624da01c2abc6e602ff71fcd182d2999a6f60d0f8aa80721341607`, 5480 Dateien inkl. Manifest und Installer, 1169124492 Bytes, 5 Tool-Hashes geprüft ([package-c84bfbf.txt](evidence/package-c84bfbf.txt), [Paketinfo](evidence/package-c84bfbf-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-044218` ([install-c84bfbf.txt](evidence/install-c84bfbf.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-c84bfbf.txt](evidence/verify-c84bfbf.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-c84bfbf-verify.json](evidence/studio-c84bfbf-verify.json), [reject-c84bfbf-verify.json](evidence/reject-c84bfbf-verify.json)).
- Installierter E2E Exit 0, 24 Schritte; technische Wiedergabe 0 → 0,129889 s, 1 Export `foley-noise-01_v001.wav`, 0 Page-Errors ([installed-c84bfbf.txt](evidence/installed-c84bfbf.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-c84bfbf.txt](evidence/desktop-c84bfbf.txt)).
- Das Paket wurde aus Laufzeit-Commit `c84bfbf22b41391d08d4636765d25e80b3587755` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen; G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten begrenzt; ein Job-/Fortschrittsweg für noch größere Läufe ist offen.
