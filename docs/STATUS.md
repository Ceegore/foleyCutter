# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `40b60ed5b09b04e09c09fe57b1586809a0928edb`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `40b60ed`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-40b60ed.txt](evidence/inventory-40b60ed.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 42 protokollierte Befunde (B01–B42) am Quellstand geprüft und behoben. Neu in dieser Runde: Das RPC-Ergebnisschema von `candidates.detail` erlaubte im Revisionsverlauf den gültigen Status `deferred` nicht; der Controller lieferte ihn und die Vertragsprüfung wies die Antwort zurück. Die UI nutzt diesen Aufruf u. a. vor `review.undo`. Der Vertrag erlaubt `deferred` nun, und der RPC-Test deckt Zurückstellen plus Detailabruf ab.
- **Zusätzliche UI-Abdeckung:** ZIP- und verwalteter Export über den echten Dialog mit einer akzeptierten Variante bestanden; Loop-Vorschlag und anschließender Render bestanden.
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-40b60ed.txt](evidence/target-40b60ed.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-40b60ed.txt](evidence/target-40b60ed.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-40b60ed-verify.json](evidence/studio-40b60ed-verify.json), [reject-40b60ed-verify.json](evidence/reject-40b60ed-verify.json), [wal-40b60ed.txt](evidence/wal-40b60ed.txt)).
- **Python gesamt:** 242 gesammelt, 238 bestanden, 4 übersprungen, Exit 0 ([full-40b60ed.txt](evidence/full-40b60ed.txt)); inklusive B42-Regression. Ziel-Suite 28/28 ([target-40b60ed.txt](evidence/target-40b60ed.txt)); SQLite-/WAL-Gate 19/19 ([wal-40b60ed.txt](evidence/wal-40b60ed.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-40b60ed.txt](evidence/desktop-40b60ed.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit 16 Schritten, Wiedergabe und Export bestanden; inklusive Quellenwechsel, Variantenkopplung, Vorschlagsübernahme, Entwurfswiederherstellung, Loop-Render und Batch-Start; 500er-Skalenlauf mit p50 70 ms/p95 109 ms ([e2e-source-40b60ed.txt](evidence/e2e-source-40b60ed.txt), [installed-40b60ed.txt](evidence/installed-40b60ed.txt), [scale500-40b60ed.txt](evidence/scale500-40b60ed.txt)).
- **UI-Zusatzproben:** 201 Varianten mit Tastatur A/D/S, Bulk/Undo, Auftrags-/Namenspagination, Markdown-Übernahme und manueller Zuordnung; Loop-Vorschlag/-Render mit erhaltenem Bereich; ZIP- und verwalteter Export; installierter 201-Varianten-Export mit Vorschau 85,86 s, Export 160,52 s und 201 WAVs rekursiv ([ui-review-requests-40b60ed.json](evidence/ui-review-requests-40b60ed.json), [ui-loop-propose-40b60ed.txt](evidence/ui-loop-propose-40b60ed.txt), [ui-export-formats-40b60ed.txt](evidence/ui-export-formats-40b60ed.txt), [ui-export201-installed-40b60ed.json](evidence/ui-export201-installed-40b60ed.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-40b60ed.json](evidence/release-check-40b60ed.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-40b60ed.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-012509`: Manifest-SHA256 `d2111ed56d91c755b5f99107e4cd0d9706436749bd04d4e6c471f0baa89add6b`, 5480 Dateien inkl. Manifest und Installer, 1169122509 Bytes, 5 Tool-Hashes geprüft ([package-40b60ed.txt](evidence/package-40b60ed.txt), [Paketinfo](evidence/package-40b60ed-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-012509` ([install-40b60ed.txt](evidence/install-40b60ed.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-40b60ed.txt](evidence/verify-40b60ed.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-40b60ed-verify.json](evidence/studio-40b60ed-verify.json), [reject-40b60ed-verify.json](evidence/reject-40b60ed-verify.json)).
- Installierter E2E Exit 0, 16 Schritte; technische Wiedergabe 0 → 0,126059 s, 1 Export `foley-noise-01_v001.wav`, 0 Page-Errors ([installed-40b60ed.txt](evidence/installed-40b60ed.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-40b60ed.txt](evidence/desktop-40b60ed.txt)).
- Das Paket wurde aus Laufzeit-Commit `40b60ed5b09b04e09c09fe57b1586809a0928edb` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen; G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten begrenzt; ein Job-/Fortschrittsweg für noch größere Läufe ist offen.
