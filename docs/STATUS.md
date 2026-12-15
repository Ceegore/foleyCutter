# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `6ebde742bdbb2b677fa3a333d6f28c6ff44a012e`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `6ebde74`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-6ebde74.txt](evidence/inventory-6ebde74.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 39 protokollierte Befunde (B01–B39) am Quellstand geprüft und behoben. Neu in dieser Runde: Quellenwechsel mit erhaltenem Kandidatenbestand, Quellenbindung der projektweiten Variantenauswahl, Erhalt von Quellen-/Variantenauswahl bei der Vorschlagsübernahme, doppelter Variantensuffix bei neuen Revisionen, Wiederherstellung des Editorbereichs beim Entwurfsladen und irreführender „Nur übernehmen“-Hinweis.
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-6ebde74.txt](evidence/target-6ebde74.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-6ebde74.txt](evidence/target-6ebde74.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-6ebde74-verify.json](evidence/studio-6ebde74-verify.json), [reject-6ebde74-verify.json](evidence/reject-6ebde74-verify.json), [wal-6ebde74.txt](evidence/wal-6ebde74.txt)).
- **Python gesamt:** 242 gesammelt, 238 bestanden, 4 übersprungen, Exit 0 ([full-6ebde74.txt](evidence/full-6ebde74.txt)). Ziel-Suite 28/28 ([target-6ebde74.txt](evidence/target-6ebde74.txt)); SQLite-/WAL-Gate 19/19 ([wal-6ebde74.txt](evidence/wal-6ebde74.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-6ebde74.txt](evidence/desktop-6ebde74.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit Wiedergabe und Export bestanden; der Produkt-E2E prüft nun zusätzlich Quellenwechsel, Variantenkopplung, Vorschlagsübernahme und Entwurfswiederherstellung (jeweils 14 Schritte); 500er-Skalenlauf mit p50 73 ms/p95 105 ms ([e2e-source-6ebde74.txt](evidence/e2e-source-6ebde74.txt), [installed-6ebde74.txt](evidence/installed-6ebde74.txt), [scale500-6ebde74.txt](evidence/scale500-6ebde74.txt)).
- **UI-Zusatzproben:** 201 Varianten mit Tastatur A/D/S, Bulk/Undo, Auftrags-/Namenspagination, Markdown-Übernahme und manueller Zuordnung; Quellenwechsel, Vorschlagsübernahme und Entwurfswiederherstellung ([ui-review-requests-6ebde74.json](evidence/ui-review-requests-6ebde74.json), [ui-source-switch-6ebde74.txt](evidence/ui-source-switch-6ebde74.txt), [ui-proposal-adopt-6ebde74.txt](evidence/ui-proposal-adopt-6ebde74.txt), [ui-draft-restore-6ebde74.txt](evidence/ui-draft-restore-6ebde74.txt)). Installierter 201-Varianten-Export: Vorschau 91,8 s, Export 176,9 s, 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-6ebde74.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-6ebde74.json](evidence/release-check-6ebde74.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-6ebde74.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-003111`: Manifest-SHA256 `231f5fefa5c46342da53eeed862fbeee245e5e3ad8813a39549814ff485ee437`, 5480 Dateien inkl. Manifest und Installer, 1169122438 Bytes, 5 Tool-Hashes geprüft ([package-6ebde74.txt](evidence/package-6ebde74.txt), [Paketinfo](evidence/package-6ebde74-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-003111` ([install-6ebde74.txt](evidence/install-6ebde74.txt)); die bisherigen Installationen `../Foley Sound Studio` (r2), `../Studio-Test-20261215-221717` und `../Studio-Test-20261215-234820` bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-6ebde74.txt](evidence/verify-6ebde74.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-6ebde74-verify.json](evidence/studio-6ebde74-verify.json), [reject-6ebde74-verify.json](evidence/reject-6ebde74-verify.json)).
- Installierter E2E Exit 0, 14 Schritte; technische Wiedergabe 0 → 0,119321 s, 1 Export `foley-noise-01_v001.wav`, 0 Page-Errors ([installed-6ebde74.txt](evidence/installed-6ebde74.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-6ebde74.txt](evidence/desktop-6ebde74.txt)).
- Das Paket wurde aus Laufzeit-Commit `6ebde742bdbb2b677fa3a333d6f28c6ff44a012e` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen; G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten begrenzt; ein Job-/Fortschrittsweg für noch größere Läufe ist offen.
