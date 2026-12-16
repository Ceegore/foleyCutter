# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `4f90805afd4e75054a16c8020499a10ac1676bff`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `4f90805`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-4f90805.txt](evidence/inventory-4f90805.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 61 protokollierte Befunde (B01–B61) am Quellstand geprüft und behoben. Neu in dieser Runde: Gedrückt gehaltene Leertaste schaltete die Wiedergabe mehrfach um (B61), obwohl der Plan Tastenwiederholung nur für Navigation/Seek erlaubt. Der Leertasten-Zweig ignoriert jetzt Wiederholungen; die Anleitung nennt die Regel.
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-4f90805.txt](evidence/target-4f90805.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-4f90805.txt](evidence/target-4f90805.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-4f90805-verify.json](evidence/studio-4f90805-verify.json), [reject-4f90805-verify.json](evidence/reject-4f90805-verify.json), [wal-4f90805.txt](evidence/wal-4f90805.txt)).
- **Python gesamt:** 243 gesammelt, 239 bestanden, 4 übersprungen, Exit 0 ([full-4f90805.txt](evidence/full-4f90805.txt)); Ziel-Suite 28/28 ([target-4f90805.txt](evidence/target-4f90805.txt)); SQLite-/WAL-Gate 19/19 ([wal-4f90805.txt](evidence/wal-4f90805.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-4f90805.txt](evidence/desktop-4f90805.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit 32 Schritten, Wiedergabe und Export bestanden; inklusive Space-Wiederholung ohne Umschalten, Sequenz/Endlos mit markierter Variante bei leerer Suche, Wellenform-Zoom mit Auswahlerhalt, manueller Auflösung einer mehrdeutigen Zuordnung, Request-Vorschau-Invalidierung, Wiedergabeende, Stapel-Schließen/Wiederöffnen, Abbrechen ohne Wiederholen, Quellenwechsel, Variantenkopplung, Vorschlagsübernahme, Entwurfswiederherstellung, Loop-Render, Pfeiltasten-Quellenwechsel, Modal-/Bestätigungs-Tastensperre, Escape-Schließen, Wiedergabestopp, Sequenzstart, Endlos-Runden-Neuberechnung und Suche mit Unterstrich/Quellenangabe; 500er-Skalenlauf mit p50 93 ms/p95 207 ms ([e2e-source-4f90805.txt](evidence/e2e-source-4f90805.txt), [installed-4f90805.txt](evidence/installed-4f90805.txt), [scale500-4f90805.txt](evidence/scale500-4f90805.txt)).
- **UI-Zusatzproben:** 201 Varianten mit Tastatur A/D/S, Bulk/Undo, Auftrags-/Namenspagination, Markdown-Übernahme und manueller Zuordnung ([ui-review-requests-4f90805.json](evidence/ui-review-requests-4f90805.json)); Space-Wiederholungsprobe vor dem Fix mit Play-Aufrufen 1→2 ([Fehlerprobe](evidence/ui-space-repeat-before-4f90805.txt)) und nach dem Fix mit 1→1 bei weiterlaufender Wiedergabe ([Nachprobe](evidence/ui-space-repeat-after-4f90805.txt)); installierter 201-Varianten-Export mit Vorschau 122,21 s, Export 182,93 s und 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-4f90805.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-4f90805.json](evidence/release-check-4f90805.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-4f90805.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-084407`: Manifest-SHA256 `73d181e339fafa12377c3fc148caa702a7d6a8679bd806d4e00fa6e77c47447a`, 5480 Dateien inkl. Manifest und Installer, 1169125323 Bytes, 5 Tool-Hashes geprüft ([package-4f90805.txt](evidence/package-4f90805.txt), [Paketinfo](evidence/package-4f90805-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-084407` ([install-4f90805.txt](evidence/install-4f90805.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-4f90805.txt](evidence/verify-4f90805.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-4f90805-verify.json](evidence/studio-4f90805-verify.json), [reject-4f90805-verify.json](evidence/reject-4f90805-verify.json)).
- Installierter E2E Exit 0, 32 Schritte; technische Wiedergabe 0 → 0,131758 s, 1 Export `foley-noise-01_v001.wav`, 0 Page-Errors ([installed-4f90805.txt](evidence/installed-4f90805.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-4f90805.txt](evidence/desktop-4f90805.txt)).
- Das Paket wurde aus Laufzeit-Commit `4f90805afd4e75054a16c8020499a10ac1676bff` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen; G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten begrenzt; ein Job-/Fortschrittsweg für noch größere Läufe ist offen.
