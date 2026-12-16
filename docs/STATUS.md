# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `c55d0008e0441168d7b28fd6b8121169270c31ea`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `c55d000`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-c55d000.txt](evidence/inventory-c55d000.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 60 protokollierte Befunde (B01–B60) am Quellstand geprüft und behoben. Neu in dieser Runde: **Sequenz** und **Endlos** waren deaktiviert, solange der aktuelle Filter leer war – auch wenn Varianten markiert waren, die laut Anleitung Vorrang haben und filterübergreifend gelten (B60). Die Buttons bleiben jetzt mit spielbaren markierten Varianten aktiv und starten die markierte Auswahl.
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-c55d000.txt](evidence/target-c55d000.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-c55d000.txt](evidence/target-c55d000.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-c55d000-verify.json](evidence/studio-c55d000-verify.json), [reject-c55d000-verify.json](evidence/reject-c55d000-verify.json), [wal-c55d000.txt](evidence/wal-c55d000.txt)).
- **Python gesamt:** 243 gesammelt, 239 bestanden, 4 übersprungen, Exit 0 ([full-c55d000.txt](evidence/full-c55d000.txt)); Ziel-Suite 28/28 ([target-c55d000.txt](evidence/target-c55d000.txt)); SQLite-/WAL-Gate 19/19 ([wal-c55d000.txt](evidence/wal-c55d000.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-c55d000.txt](evidence/desktop-c55d000.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit 31 Schritten, Wiedergabe und Export bestanden; inklusive Sequenz/Endlos mit markierter Variante bei leerer Suche, Wellenform-Zoom mit Auswahlerhalt, manueller Auflösung einer mehrdeutigen Zuordnung, Request-Vorschau-Invalidierung, Wiedergabeende, Stapel-Schließen/Wiederöffnen, Abbrechen ohne Wiederholen, Quellenwechsel, Variantenkopplung, Vorschlagsübernahme, Entwurfswiederherstellung, Loop-Render, Pfeiltasten-Quellenwechsel, Modal-/Bestätigungs-Tastensperre, Escape-Schließen, Wiedergabestopp, Sequenzstart, Endlos-Runden-Neuberechnung und Suche mit Unterstrich/Quellenangabe; 500er-Skalenlauf mit p50 88 ms/p95 201 ms ([e2e-source-c55d000.txt](evidence/e2e-source-c55d000.txt), [installed-c55d000.txt](evidence/installed-c55d000.txt), [scale500-c55d000.txt](evidence/scale500-c55d000.txt)).
- **UI-Zusatzproben:** 201 Varianten mit Tastatur A/D/S, Bulk/Undo, Auftrags-/Namenspagination, Markdown-Übernahme und manueller Zuordnung ([ui-review-requests-c55d000.json](evidence/ui-review-requests-c55d000.json)); Markierungsprobe vor dem Fix mit gesperrten Buttons ([Fehlerprobe](evidence/ui-seq-marks-before-c55d000.txt)) und nach dem Fix mit aktiven Buttons und gestarteter Wiedergabe ([Nachprobe](evidence/ui-seq-marks-after-c55d000.txt)); installierter 201-Varianten-Export mit Vorschau 92,19 s, Export 170,76 s und 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-c55d000.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-c55d000.json](evidence/release-check-c55d000.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-c55d000.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-081803`: Manifest-SHA256 `fd6260312c9a0a89f75e3a3109d115a9ec0f798f2b82c4f96cff4a2f43427a0b`, 5480 Dateien inkl. Manifest und Installer, 1169125304 Bytes, 5 Tool-Hashes geprüft ([package-c55d000.txt](evidence/package-c55d000.txt), [Paketinfo](evidence/package-c55d000-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-081803` ([install-c55d000.txt](evidence/install-c55d000.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-c55d000.txt](evidence/verify-c55d000.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-c55d000-verify.json](evidence/studio-c55d000-verify.json), [reject-c55d000-verify.json](evidence/reject-c55d000-verify.json)).
- Installierter E2E Exit 0, 31 Schritte; technische Wiedergabe 0 → 0,121007 s, 1 Export `foley-noise-01_v001.wav`, 0 Page-Errors ([installed-c55d000.txt](evidence/installed-c55d000.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-c55d000.txt](evidence/desktop-c55d000.txt)).
- Das Paket wurde aus Laufzeit-Commit `c55d0008e0441168d7b28fd6b8121169270c31ea` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen; G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten begrenzt; ein Job-/Fortschrittsweg für noch größere Läufe ist offen.
