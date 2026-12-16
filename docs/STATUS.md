# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `d5a1308e1106f205223e4b5a52cc14d140e0b539`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `d5a1308`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-d5a1308.txt](evidence/inventory-d5a1308.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 62 protokollierte Befunde (B01–B62) am Quellstand geprüft und behoben. Neu in dieser Runde: **Vorschlag berechnen** im Loop-Dialog scheiterte mit dem voreingestellten Crossfade (25 ms = 1200 Frames bei 48 kHz) immer an `BAD_CROSSFADE` (B62). Der Engine-Vorschlag nutzte ein Fenster `N = 2L` statt `N ≥ 2L+1`, und `_crossfade` lehnte gültige ungerade Fenster `N = 2L+1` ab. Beide Grenzen sind an den Vertrag/die Render-Seite angeglichen; ein Engine-Test und ein E2E-Schritt sichern den Default-Crossfade.
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-d5a1308.txt](evidence/target-d5a1308.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-d5a1308.txt](evidence/target-d5a1308.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-d5a1308-verify.json](evidence/studio-d5a1308-verify.json), [reject-d5a1308-verify.json](evidence/reject-d5a1308-verify.json), [wal-d5a1308.txt](evidence/wal-d5a1308.txt)).
- **Python gesamt:** 244 gesammelt, 240 bestanden, 4 übersprungen, Exit 0 ([full-d5a1308.txt](evidence/full-d5a1308.txt)); Ziel-Suite 28/28 ([target-d5a1308.txt](evidence/target-d5a1308.txt)); SQLite-/WAL-Gate 19/19 ([wal-d5a1308.txt](evidence/wal-d5a1308.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-d5a1308.txt](evidence/desktop-d5a1308.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit 33 Schritten, Wiedergabe und Export bestanden; inklusive Loop-Vorschlag mit Default-Crossfade, Space-Wiederholung ohne Umschalten, Sequenz/Endlos mit markierter Variante bei leerer Suche, Wellenform-Zoom mit Auswahlerhalt, manueller Auflösung einer mehrdeutigen Zuordnung, Request-Vorschau-Invalidierung, Wiedergabeende, Stapel-Schließen/Wiederöffnen, Abbrechen ohne Wiederholen, Quellenwechsel, Variantenkopplung, Vorschlagsübernahme, Entwurfswiederherstellung, Loop-Render, Pfeiltasten-Quellenwechsel, Modal-/Bestätigungs-Tastensperre, Escape-Schließen, Wiedergabestopp, Sequenzstart, Endlos-Runden-Neuberechnung und Suche mit Unterstrich/Quellenangabe; 500er-Skalenlauf mit p50 86 ms/p95 183 ms ([e2e-source-d5a1308.txt](evidence/e2e-source-d5a1308.txt), [installed-d5a1308.txt](evidence/installed-d5a1308.txt), [scale500-d5a1308.txt](evidence/scale500-d5a1308.txt)).
- **UI-Zusatzproben:** 201 Varianten mit Tastatur A/D/S, Bulk/Undo, Auftrags-/Namenspagination, Markdown-Übernahme und manueller Zuordnung ([ui-review-requests-d5a1308.json](evidence/ui-review-requests-d5a1308.json)); Loop-Vorschlagsprobe vor dem Fix mit `BAD_CROSSFADE` ([Fehlerprobe](evidence/ui-loop-propose-before-d5a1308.txt)) und nach dem Fix mit gültigem Vorschlag ([Nachprobe](evidence/ui-loop-propose-after-d5a1308.txt)); installierter 201-Varianten-Export mit Vorschau 175,03 s, Export 229,95 s und 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-d5a1308.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-d5a1308.json](evidence/release-check-d5a1308.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-d5a1308.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-091744`: Manifest-SHA256 `90ad007c8d8796bfa584d78a3d499e9739746083e17c1f3003628ca4cf254e70`, 5480 Dateien inkl. Manifest und Installer, 1169125684 Bytes, 5 Tool-Hashes geprüft ([package-d5a1308.txt](evidence/package-d5a1308.txt), [Paketinfo](evidence/package-d5a1308-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-091744` ([install-d5a1308.txt](evidence/install-d5a1308.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-d5a1308.txt](evidence/verify-d5a1308.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-d5a1308-verify.json](evidence/studio-d5a1308-verify.json), [reject-d5a1308-verify.json](evidence/reject-d5a1308-verify.json)).
- Installierter E2E Exit 0, 33 Schritte; technische Wiedergabe 0 → 0,105608 s, 1 Export `foley-noise-01_v001.wav`, 0 Page-Errors ([installed-d5a1308.txt](evidence/installed-d5a1308.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-d5a1308.txt](evidence/desktop-d5a1308.txt)).
- Das Paket wurde aus Laufzeit-Commit `d5a1308e1106f205223e4b5a52cc14d140e0b539` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen; G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten begrenzt; ein Job-/Fortschrittsweg für noch größere Läufe ist offen.
