# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `1ddc5398dea1f85b91e730402f6178f2afe1fb92`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `1ddc539`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-1ddc539.txt](evidence/inventory-1ddc539.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 64 protokollierte Befunde (B01–B64) am Quellstand geprüft und behoben. Neu in dieser Runde: Nach erfolgreichem „Übernehmen“ im Auftragsdialog blieben die alte Vorschau und der aktive Button stehen; ein zweiter Klick scheiterte mit `STALE_REQUEST_CATALOG` (B64). Nach dem Commit werden Vorschau und Warnungsbestätigung gelöscht; die Anleitung nennt die erneute Prüfpflicht.
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-1ddc539.txt](evidence/target-1ddc539.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-1ddc539.txt](evidence/target-1ddc539.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-1ddc539-verify.json](evidence/studio-1ddc539-verify.json), [reject-1ddc539-verify.json](evidence/reject-1ddc539-verify.json), [wal-1ddc539.txt](evidence/wal-1ddc539.txt)).
- **Python gesamt:** 244 gesammelt, 240 bestanden, 4 übersprungen, Exit 0 ([full-1ddc539.txt](evidence/full-1ddc539.txt)); Ziel-Suite 28/28 ([target-1ddc539.txt](evidence/target-1ddc539.txt)); SQLite-/WAL-Gate 19/19 ([wal-1ddc539.txt](evidence/wal-1ddc539.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-1ddc539.txt](evidence/desktop-1ddc539.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit 35 Schritten, Wiedergabe und Export bestanden; inklusive Request-Vorschau-Invalidierung nach Commit, Loop-Vorschlags-Invalidierung, Loop-Vorschlag mit Default-Crossfade, Space-Wiederholung ohne Umschalten, Sequenz/Endlos mit markierter Variante bei leerer Suche, Wellenform-Zoom mit Auswahlerhalt, manueller Auflösung einer mehrdeutigen Zuordnung, Stapel-Schließen/Wiederöffnen, Abbrechen ohne Wiederholen, Quellenwechsel, Variantenkopplung, Vorschlagsübernahme, Entwurfswiederherstellung, Loop-Render, Pfeiltasten-Quellenwechsel, Modal-/Bestätigungs-Tastensperre, Escape-Schließen, Wiedergabestopp, Sequenzstart, Endlos-Runden-Neuberechnung und Suche mit Unterstrich/Quellenangabe; 500er-Skalenlauf mit p50 283 ms/p95 506 ms ([e2e-source-1ddc539.txt](evidence/e2e-source-1ddc539.txt), [installed-1ddc539.txt](evidence/installed-1ddc539.txt), [scale500-1ddc539.txt](evidence/scale500-1ddc539.txt)).
- **UI-Zusatzproben:** 201 Varianten mit Tastatur A/D/S, Bulk/Undo, Auftrags-/Namenspagination, Markdown-Übernahme und manueller Zuordnung ([ui-review-requests-1ddc539.json](evidence/ui-review-requests-1ddc539.json)); Commit-Probe vor dem Fix mit aktiver Vorschau und `STALE_REQUEST_CATALOG` beim zweiten Klick ([Fehlerprobe](evidence/ui-request-commit-stale-before-1ddc539.txt)) und nach dem Fix mit leerer Vorschau und deaktiviertem Button ([Nachprobe](evidence/ui-request-commit-stale-after-1ddc539.txt)); installierter 201-Varianten-Export mit Vorschau 118,17 s, Export 234,57 s und 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-1ddc539.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-1ddc539.json](evidence/release-check-1ddc539.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-1ddc539.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-103311`: Manifest-SHA256 `52cd3d49cf0c6ba873e794f1860e3128e85456635393c2e85452da5c65182f70`, 5480 Dateien inkl. Manifest und Installer, 1169125730 Bytes, 5 Tool-Hashes geprüft ([package-1ddc539.txt](evidence/package-1ddc539.txt), [Paketinfo](evidence/package-1ddc539-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-103311` ([install-1ddc539.txt](evidence/install-1ddc539.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-1ddc539.txt](evidence/verify-1ddc539.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-1ddc539-verify.json](evidence/studio-1ddc539-verify.json), [reject-1ddc539-verify.json](evidence/reject-1ddc539-verify.json)).
- Installierter E2E Exit 0, 35 Schritte; technische Wiedergabe 0 → 0,114592 s, 1 Export `foley-noise-01_v001.wav`, 0 Page-Errors ([installed-1ddc539.txt](evidence/installed-1ddc539.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-1ddc539.txt](evidence/desktop-1ddc539.txt)).
- Das Paket wurde aus Laufzeit-Commit `1ddc5398dea1f85b91e730402f6178f2afe1fb92` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen; G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten begrenzt; ein Job-/Fortschrittsweg für noch größere Läufe ist offen.
