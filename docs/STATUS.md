# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `0e718cc9d7b84effaab626f25eea5941e9fc39a4`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `0e718cc`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-0e718cc.txt](evidence/inventory-0e718cc.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 43 protokollierte Befunde (B01–B43) am Quellstand geprüft und behoben. Neu in dieser Runde: Die Pfeiltasten im CenterView aktivierten eine Variante aus einer anderen Quelle, ohne die Quelle mitzuziehen (B43). Der Produkt-E2E prüft das jetzt als Schritt `arrow-cross-source`.
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-0e718cc.txt](evidence/target-0e718cc.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-0e718cc.txt](evidence/target-0e718cc.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-0e718cc-verify.json](evidence/studio-0e718cc-verify.json), [reject-0e718cc-verify.json](evidence/reject-0e718cc-verify.json), [wal-0e718cc.txt](evidence/wal-0e718cc.txt)).
- **Python gesamt:** 242 gesammelt, 238 bestanden, 4 übersprungen, Exit 0 ([full-0e718cc.txt](evidence/full-0e718cc.txt)); Ziel-Suite 28/28 ([target-0e718cc.txt](evidence/target-0e718cc.txt)); SQLite-/WAL-Gate 19/19 ([wal-0e718cc.txt](evidence/wal-0e718cc.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-0e718cc.txt](evidence/desktop-0e718cc.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit 17 Schritten, Wiedergabe und Export bestanden; inklusive Quellenwechsel, Variantenkopplung, Vorschlagsübernahme, Entwurfswiederherstellung, Loop-Render, Batch-Start und Pfeiltasten-Quellenwechsel; 500er-Skalenlauf mit p50 76 ms/p95 104 ms ([e2e-source-0e718cc.txt](evidence/e2e-source-0e718cc.txt), [installed-0e718cc.txt](evidence/installed-0e718cc.txt), [scale500-0e718cc.txt](evidence/scale500-0e718cc.txt)).
- **UI-Zusatzproben:** 201 Varianten mit Tastatur A/D/S, Bulk/Undo, Auftrags-/Namenspagination, Markdown-Übernahme und manueller Zuordnung; Pfeiltasten von Quelle 094 nach 072 mit korrektem Kandidaten; „Nur übernehmen“ und „Neue Variante“ ([ui-review-requests-0e718cc.json](evidence/ui-review-requests-0e718cc.json), [ui-arrow-source-0e718cc.txt](evidence/ui-arrow-source-0e718cc.txt), [ui-revision-probe-0e718cc.txt](evidence/ui-revision-probe-0e718cc.txt)); installierter 201-Varianten-Export mit Vorschau 85,70 s, Export 160,53 s und 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-0e718cc.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-0e718cc.json](evidence/release-check-0e718cc.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-0e718cc.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-015802`: Manifest-SHA256 `87cdb290f65f9356fcb222996e74a37de0ebf1e05a952c9114f0f7529751209a`, 5480 Dateien inkl. Manifest und Installer, 1169122705 Bytes, 5 Tool-Hashes geprüft ([package-0e718cc.txt](evidence/package-0e718cc.txt), [Paketinfo](evidence/package-0e718cc-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-015802` ([install-0e718cc.txt](evidence/install-0e718cc.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-0e718cc.txt](evidence/verify-0e718cc.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-0e718cc-verify.json](evidence/studio-0e718cc-verify.json), [reject-0e718cc-verify.json](evidence/reject-0e718cc-verify.json)).
- Installierter E2E Exit 0, 17 Schritte; technische Wiedergabe 0 → 0,122016 s, 1 Export `foley-noise-01_v001.wav`, 0 Page-Errors ([installed-0e718cc.txt](evidence/installed-0e718cc.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-0e718cc.txt](evidence/desktop-0e718cc.txt)).
- Das Paket wurde aus Laufzeit-Commit `0e718cc9d7b84effaab626f25eea5941e9fc39a4` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen; G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten begrenzt; ein Job-/Fortschrittsweg für noch größere Läufe ist offen.
