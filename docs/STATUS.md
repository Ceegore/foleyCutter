# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `7855e6919baf954bd72f51f38664142db0810c60`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `7855e69`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-7855e69.txt](evidence/inventory-7855e69.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 53 protokollierte Befunde (B01–B53) am Quellstand geprüft und behoben. Neu in dieser Runde: Ein laufender Stapel wurde nach Schließen und Wiederöffnen des Dialogs nicht weiterverfolgt; die Anzeige blieb auf dem Stand vor dem Schließen, die Abschlussmeldung fehlte (B53). Beim Öffnen wird der aktive, noch nicht terminale Stapel wieder verbunden; terminale Abschlussmeldungen sind über das Dashboard wieder abrufbar.
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-7855e69.txt](evidence/target-7855e69.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-7855e69.txt](evidence/target-7855e69.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-7855e69-verify.json](evidence/studio-7855e69-verify.json), [reject-7855e69-verify.json](evidence/reject-7855e69-verify.json), [wal-7855e69.txt](evidence/wal-7855e69.txt)).
- **Python gesamt:** 243 gesammelt, 239 bestanden, 4 übersprungen, Exit 0 ([full-7855e69.txt](evidence/full-7855e69.txt)); Ziel-Suite 28/28 ([target-7855e69.txt](evidence/target-7855e69.txt)); SQLite-/WAL-Gate 19/19 ([wal-7855e69.txt](evidence/wal-7855e69.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-7855e69.txt](evidence/desktop-7855e69.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit 25 Schritten, Wiedergabe und Export bestanden; inklusive Stapel-Schließen und Wiederöffnen während des Laufs, Quellenwechsel, Variantenkopplung, Vorschlagsübernahme, Entwurfswiederherstellung, Loop-Render, Pfeiltasten-Quellenwechsel, Modal-/Bestätigungs-Tastensperre, Escape-Schließen, Wiedergabestopp bei neuer Revision/Ablehnen, Sequenzstart bei aktiver Variante, Endlos-Runden-Neuberechnung und Suche mit Unterstrich/Quellenangabe; 500er-Skalenlauf mit p50 76 ms/p95 123 ms ([e2e-source-7855e69.txt](evidence/e2e-source-7855e69.txt), [installed-7855e69.txt](evidence/installed-7855e69.txt), [scale500-7855e69.txt](evidence/scale500-7855e69.txt)).
- **UI-Zusatzproben:** 201 Varianten mit Tastatur A/D/S, Bulk/Undo, Auftrags-/Namenspagination, Markdown-Übernahme und manueller Zuordnung ([ui-review-requests-7855e69.json](evidence/ui-review-requests-7855e69.json)); Stapel-Reopen-Probe: Engine `completed` 2/2, UI nach Wiederöffnen „ABGESCHLOSSEN“ mit Abschlussmeldung ([Log](evidence/ui-batch-reopen-7855e69.txt)); installierter 201-Varianten-Export mit Vorschau 88,00 s, Export 161,06 s und 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-7855e69.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-7855e69.json](evidence/release-check-7855e69.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-7855e69.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-052720`: Manifest-SHA256 `d8b60308b2e2fb9de70dfe8e009292d719a1670ea4c23a7d0618577a3f926fbf`, 5480 Dateien inkl. Manifest und Installer, 1169125187 Bytes, 5 Tool-Hashes geprüft ([package-7855e69.txt](evidence/package-7855e69.txt), [Paketinfo](evidence/package-7855e69-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-052720` ([install-7855e69.txt](evidence/install-7855e69.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-7855e69.txt](evidence/verify-7855e69.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-7855e69-verify.json](evidence/studio-7855e69-verify.json), [reject-7855e69-verify.json](evidence/reject-7855e69-verify.json)).
- Installierter E2E Exit 0, 25 Schritte; technische Wiedergabe 0 → 0,119849 s, 1 Export `foley-noise-01_v001.wav`, 0 Page-Errors ([installed-7855e69.txt](evidence/installed-7855e69.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-7855e69.txt](evidence/desktop-7855e69.txt)).
- Das Paket wurde aus Laufzeit-Commit `7855e6919baf954bd72f51f38664142db0810c60` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen; G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten begrenzt; ein Job-/Fortschrittsweg für noch größere Läufe ist offen.
