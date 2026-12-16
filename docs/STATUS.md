# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `33c2da1d90a984fca75cbe172206d78980d57193`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `33c2da1`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-33c2da1.txt](evidence/inventory-33c2da1.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 66 protokollierte Befunde (B01–B66) am Quellstand geprüft und behoben. Neu in dieser Runde: Eine während der Vorschau geänderte Exporteinstellung (z. B. Wechsel auf ZIP) ließ die alte Ordner-Vorschau später als gültig erscheinen (B66). Laufende Vorschauen werden jetzt per Sequenz entwertet; Einstellungsänderungen setzen die Phase zurück, Zieltyp/Modus sind während eines laufenden Exports gesperrt.
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-33c2da1.txt](evidence/target-33c2da1.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-33c2da1.txt](evidence/target-33c2da1.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-33c2da1-verify.json](evidence/studio-33c2da1-verify.json), [reject-33c2da1-verify.json](evidence/reject-33c2da1-verify.json), [wal-33c2da1.txt](evidence/wal-33c2da1.txt)).
- **Python gesamt:** 244 gesammelt, 240 bestanden, 4 übersprungen, Exit 0 ([full-33c2da1.txt](evidence/full-33c2da1.txt)); Ziel-Suite 28/28 ([target-33c2da1.txt](evidence/target-33c2da1.txt)); SQLite-/WAL-Gate 19/19 ([wal-33c2da1.txt](evidence/wal-33c2da1.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-33c2da1.txt](evidence/desktop-33c2da1.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit 35 Schritten, Wiedergabe und Export bestanden; 500er-Skalenlauf mit p50 118 ms/p95 232 ms ([e2e-source-33c2da1.txt](evidence/e2e-source-33c2da1.txt), [installed-33c2da1.txt](evidence/installed-33c2da1.txt), [scale500-33c2da1.txt](evidence/scale500-33c2da1.txt)).
- **UI-Zusatzproben:** 201 Varianten mit Tastatur A/D/S, Bulk/Undo, Auftrags-/Namenspagination, Markdown-Übernahme und manueller Zuordnung ([ui-review-requests-33c2da1.json](evidence/ui-review-requests-33c2da1.json)); Exportvorschau-Race mit 201 Varianten: vor dem Fix erschien nach Wechsel auf ZIP die alte Ordner-Vorschau mit aktivem Bestätigen ([Bericht](evidence/ui-export-preview-race-before-33c2da1.json), [Bild](evidence/ui-export-preview-race-before-33c2da1.png)), nach dem Fix blieb die Vorschau auch nach der alten Wartezeit leer ([Bericht](evidence/ui-export-preview-race-after-33c2da1.json)); Batch-Pause/Wiederöffnen/Fortsetzen/Abbruch bestanden ([Bericht](evidence/ui-batch-pause-33c2da1.json)); installierter 201-Varianten-Export mit Vorschau 115,57 s, Export 220,24 s und 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-33c2da1.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-33c2da1.json](evidence/release-check-33c2da1.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-33c2da1.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-121622`: Manifest-SHA256 `54e52e9f2e8d1c983015f7fd276aac7a83426ed98b3a7d106dd32bcabb88fcdc`, 5480 Dateien inkl. Manifest und Installer, 1169126012 Bytes, 5 Tool-Hashes geprüft ([package-33c2da1.txt](evidence/package-33c2da1.txt), [Paketinfo](evidence/package-33c2da1-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-121622` ([install-33c2da1.txt](evidence/install-33c2da1.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-33c2da1.txt](evidence/verify-33c2da1.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-33c2da1-verify.json](evidence/studio-33c2da1-verify.json), [reject-33c2da1-verify.json](evidence/reject-33c2da1-verify.json)).
- Installierter E2E Exit 0, 35 Schritte; technische Wiedergabe 0 → 0,080154 s, 1 Export `foley-noise-01_v001.wav`, 0 Page-Errors ([installed-33c2da1.txt](evidence/installed-33c2da1.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-33c2da1.txt](evidence/desktop-33c2da1.txt)).
- Das Paket wurde aus Laufzeit-Commit `33c2da1d90a984fca75cbe172206d78980d57193` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen; G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten begrenzt; ein Job-/Fortschrittsweg für noch größere Läufe ist offen.
5. Ein paralleler E2E-Lauf zur vollen Python-Suite blieb unter Last an einer Warnungs-Checkbox im Vorschlagsdialog hängen; der isolierte Lauf bestand. Ursache nicht als Produktfehler bestätigt, im nächsten Lauf beobachten.
