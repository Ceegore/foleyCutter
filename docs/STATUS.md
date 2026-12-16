# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `8c0b05472defed972b1d8fe798e3077fdaecb26e`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `8c0b054`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-8c0b054.txt](evidence/inventory-8c0b054.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 70 protokollierte Befunde (B01–B70) am Quellstand geprüft und behoben. Neu in dieser Runde: Bei Ordnern/ZIP bot der Recovery-Dialog „abschließen“ und „zurückrollen“ an, obwohl die Engine bei Ordner/ZIP zustandsbasiert entscheidet und den gültigen Endstand immer übernimmt (B70). Ordner/ZIP haben jetzt die eine Aktion **Unterbrochenen Export auflösen**; nur bei Managed bleiben die echten Entscheidungen.
- **Managed-Recovery geprüft:** Engine-Tests für Abschluss und Zurückrollen eines simulierten Managed-Absturzes; Managed-UI-Probe mit Ziel- und Arbeitsverzeichnis-Token bis zur erfolgreichen Wiederherstellung und anschließendem Voll-Export.
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-8c0b054.txt](evidence/target-8c0b054.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-8c0b054.txt](evidence/target-8c0b054.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-8c0b054-verify.json](evidence/studio-8c0b054-verify.json), [reject-8c0b054-verify.json](evidence/reject-8c0b054-verify.json), [wal-8c0b054.txt](evidence/wal-8c0b054.txt)).
- **Python gesamt:** 249 gesammelt, 245 bestanden, 4 übersprungen, Exit 0 ([full-8c0b054.txt](evidence/full-8c0b054.txt)); Ziel-Suite 28/28 ([target-8c0b054.txt](evidence/target-8c0b054.txt)); SQLite-/WAL-Gate 19/19 ([wal-8c0b054.txt](evidence/wal-8c0b054.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-8c0b054.txt](evidence/desktop-8c0b054.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit 35 Schritten, Wiedergabe und Export bestanden; 500er-Skalenlauf mit p50 103 ms/p95 198 ms ([e2e-source-8c0b054.txt](evidence/e2e-source-8c0b054.txt), [installed-8c0b054.txt](evidence/installed-8c0b054.txt), [scale500-8c0b054.txt](evidence/scale500-8c0b054.txt)).
- **UI-Zusatzproben:** 201er-Review-/Requests-Probe; Ordner-Recovery mit gültigem Endstand (übernommen) und mit fehlendem Endstand (zurückgerollt), jeweils mit anschließendem Voll-Export ([Abschluss](evidence/ui-recovery-finish-8c0b054.json), [Zurückrollen](evidence/ui-recovery-rollback-8c0b054.json)); Managed-Recovery im UI mit Arbeitsverzeichnis-Token ([Bericht](evidence/ui-managed-recovery-8c0b054.json)).
- **Installierter 201-Varianten-Export:** Vorschau 142,23 s, Export 265,97 s, 201 WAVs rekursiv; Exit 0 ([Bericht](evidence/ui-export201-installed-8c0b054.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-8c0b054.json](evidence/release-check-8c0b054.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-8c0b054.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-155348`: Manifest-SHA256 `42fc3e12a3ab82b201b8f7271dd7df40450e5cd21b67c3b649b67e35de1f03c9`, 5480 Dateien inkl. Manifest und Installer, 1169130382 Bytes, 5 Tool-Hashes geprüft ([package-8c0b054.txt](evidence/package-8c0b054.txt), [Paketinfo](evidence/package-8c0b054-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-155348` ([install-8c0b054.txt](evidence/install-8c0b054.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-8c0b054.txt](evidence/verify-8c0b054.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-8c0b054-verify.json](evidence/studio-8c0b054-verify.json), [reject-8c0b054-verify.json](evidence/reject-8c0b054-verify.json)).
- Installierter E2E Exit 0, 35 Schritte; technische Wiedergabe 0 → 0,0657 s, 1 Export `foley-noise-01_v001.wav`, 0 Page-Errors ([installed-8c0b054.txt](evidence/installed-8c0b054.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-8c0b054.txt](evidence/desktop-8c0b054.txt)).
- Das Paket wurde aus Laufzeit-Commit `8c0b05472defed972b1d8fe798e3077fdaecb26e` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen; G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten pro Aufruf begrenzt; ein Job-/Fortschrittsweg ist offen.
5. Ein paralleler E2E-Lauf zur vollen Python-Suite blieb in einer Vorrunde an einer Warnungs-Checkbox im Vorschlagsdialog hängen; die isolierten Läufe bestanden. Ursache nicht als Produktfehler bestätigt.
6. Recovery-Lücke für Folder/ZIP mit gültigem Staging und fehlendem Endstand: Die Engine klassifiziert `publish_after_guard`, der öffentliche Recovery-Aufruf meldet dafür aber `invalid`; das kontrollierte Veröffentlichen oder Abbrechen dieses Zwischenzustands ist nicht umgesetzt. Als nächster Prüfpunkt vorgemerkt.
