# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `8470cf90e0678b7b58bef15d4db9024e2c34b755`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `8470cf9`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-8470cf9.txt](evidence/inventory-8470cf9.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 47 protokollierte Befunde (B01–B47) am Quellstand geprüft und behoben. Neu in dieser Runde: Globale Review-Tasten änderten Bewertungen bei geöffneter nicht-modaler Bulk-Bestätigung (B47). Die CenterView-Sperre umfasst jetzt jeden `role="dialog"` bzw. jedes `aria-modal="true"`-Element.
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-8470cf9.txt](evidence/target-8470cf9.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-8470cf9.txt](evidence/target-8470cf9.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-8470cf9-verify.json](evidence/studio-8470cf9-verify.json), [reject-8470cf9-verify.json](evidence/reject-8470cf9-verify.json), [wal-8470cf9.txt](evidence/wal-8470cf9.txt)).
- **Python gesamt:** 242 gesammelt, 238 bestanden, 4 übersprungen, Exit 0 ([full-8470cf9.txt](evidence/full-8470cf9.txt)); Ziel-Suite 28/28 ([target-8470cf9.txt](evidence/target-8470cf9.txt)); SQLite-/WAL-Gate 19/19 ([wal-8470cf9.txt](evidence/wal-8470cf9.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-8470cf9.txt](evidence/desktop-8470cf9.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit 22 Schritten, Wiedergabe und Export bestanden; inklusive Quellenwechsel, Variantenkopplung, Vorschlagsübernahme, Entwurfswiederherstellung, Loop-Render, Batch-Start, Pfeiltasten-Quellenwechsel, Modal-/Bestätigungs-Tastensperre, Wiedergabestopp bei neuer Revision/Ablehnen und Sequenzstart bei aktiver Variante; 500er-Skalenlauf mit p50 73 ms/p95 106 ms ([e2e-source-8470cf9.txt](evidence/e2e-source-8470cf9.txt), [installed-8470cf9.txt](evidence/installed-8470cf9.txt), [scale500-8470cf9.txt](evidence/scale500-8470cf9.txt)).
- **UI-Zusatzproben:** 201 Varianten mit Tastatur A/D/S, Bulk/Undo, Auftrags-/Namenspagination, Markdown-Übernahme und manueller Zuordnung; Bulk-Bestätigung mit unveränderter Bewertung bei `D` ([ui-review-requests-8470cf9.json](evidence/ui-review-requests-8470cf9.json), [Bulk-Probe](evidence/ui-bulk-confirm-8470cf9.txt)); installierter 201-Varianten-Export mit Vorschau 84,39 s, Export 159,99 s und 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-8470cf9.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-8470cf9.json](evidence/release-check-8470cf9.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-8470cf9.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-034405`: Manifest-SHA256 `0c7d1ebb27a661c60da1c24010e6fd86e2003d60d945d3b567e2b021ae294c25`, 5480 Dateien inkl. Manifest und Installer, 1169122925 Bytes, 5 Tool-Hashes geprüft ([package-8470cf9.txt](evidence/package-8470cf9.txt), [Paketinfo](evidence/package-8470cf9-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-034405` ([install-8470cf9.txt](evidence/install-8470cf9.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-8470cf9.txt](evidence/verify-8470cf9.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-8470cf9-verify.json](evidence/studio-8470cf9-verify.json), [reject-8470cf9-verify.json](evidence/reject-8470cf9-verify.json)).
- Installierter E2E Exit 0, 22 Schritte; technische Wiedergabe 0 → 0,122271 s, 1 Export `foley-noise-01_v001.wav`, 0 Page-Errors ([installed-8470cf9.txt](evidence/installed-8470cf9.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-8470cf9.txt](evidence/desktop-8470cf9.txt)).
- Das Paket wurde aus Laufzeit-Commit `8470cf90e0678b7b58bef15d4db9024e2c34b755` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen; G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten begrenzt; ein Job-/Fortschrittsweg für noch größere Läufe ist offen.
