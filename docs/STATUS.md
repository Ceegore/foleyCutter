# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `02eb2dfac85825df3b63f5c3808ed2a0183f5d2d`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `02eb2df`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-02eb2df.txt](evidence/inventory-02eb2df.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 69 protokollierte Befunde (B01–B69) am Quellstand geprüft und behoben. Neu in dieser Runde: Ein Voll-Export wurde durch eine vorhandene Baseline auf `unchanged` reduziert und endete mit `NOTHING_TO_EXPORT`; Ordner-/ZIP-Voll-Exporte liefern jetzt wieder die vollständige Auswahl (B69). Managed meldet bei unverändertem Bestand weiterhin erfolgreich `no_changes`.
- **B69-Engine-Tests:** zwei neue Folder-/ZIP-Tests und ein Managed-Test; Export-Suite 20/20 ([export-tests-02eb2df.txt](evidence/export-tests-02eb2df.txt)).
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-02eb2df.txt](evidence/target-02eb2df.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-02eb2df.txt](evidence/target-02eb2df.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-02eb2df-verify.json](evidence/studio-02eb2df-verify.json), [reject-02eb2df-verify.json](evidence/reject-02eb2df-verify.json), [wal-02eb2df.txt](evidence/wal-02eb2df.txt)).
- **Python gesamt:** 247 gesammelt, 243 bestanden, 4 übersprungen, Exit 0 ([full-02eb2df.txt](evidence/full-02eb2df.txt)); Ziel-Suite 28/28 ([target-02eb2df.txt](evidence/target-02eb2df.txt)); SQLite-/WAL-Gate 19/19 ([wal-02eb2df.txt](evidence/wal-02eb2df.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-02eb2df.txt](evidence/desktop-02eb2df.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit 35 Schritten, Wiedergabe und Export bestanden; 500er-Skalenlauf mit p50 114 ms/p95 196 ms ([e2e-source-02eb2df.txt](evidence/e2e-source-02eb2df.txt), [installed-02eb2df.txt](evidence/installed-02eb2df.txt), [scale500-02eb2df.txt](evidence/scale500-02eb2df.txt)).
- **UI-Zusatzproben:** 201er-Review-/Requests-Probe; Recovery-Proben mit simuliertem unterbrochenem Ordner-Export und anschließendem **Voll-Export** erfolgreich für Abschluss ([Bericht](evidence/ui-export-recovery-finish-full-02eb2df.json)) und Zurückrollen ([Bericht](evidence/ui-export-recovery-rollback-full-02eb2df.json)).
- **Installierter 201-Varianten-Export:** Vorschau 145,85 s, Export 269,35 s, 201 WAVs rekursiv; Exit 0 ([Bericht](evidence/ui-export201-installed-02eb2df.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-02eb2df.json](evidence/release-check-02eb2df.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-02eb2df.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-151535`: Manifest-SHA256 `cc88f387eaea62ca9fd0fec820c360ebb5c7d8549347105f19490846d4bf970e`, 5480 Dateien inkl. Manifest und Installer, 1169129653 Bytes, 5 Tool-Hashes geprüft ([package-02eb2df.txt](evidence/package-02eb2df.txt), [Paketinfo](evidence/package-02eb2df-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-151535` ([install-02eb2df.txt](evidence/install-02eb2df.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-02eb2df.txt](evidence/verify-02eb2df.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-02eb2df-verify.json](evidence/studio-02eb2df-verify.json), [reject-02eb2df-verify.json](evidence/reject-02eb2df-verify.json)).
- Installierter E2E Exit 0, 35 Schritte; technische Wiedergabe 0 → 0,146794 s, 1 Export `foley-noise-01_v001.wav`, 0 Page-Errors ([installed-02eb2df.txt](evidence/installed-02eb2df.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-02eb2df.txt](evidence/desktop-02eb2df.txt)).
- Das Paket wurde aus Laufzeit-Commit `02eb2dfac85825df3b63f5c3808ed2a0183f5d2d` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen; G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten pro Aufruf begrenzt; ein Job-/Fortschrittsweg ist offen.
5. Die Managed-Recovery ist im Dialog über Ziel- und Arbeitsverzeichnis-Token verdrahtet, aber nicht mit einem Crash-Fixture end-to-end getestet.
6. Ein paralleler E2E-Lauf zur vollen Python-Suite blieb in einer Vorrunde an einer Warnungs-Checkbox im Vorschlagsdialog hängen; die isolierten Läufe bestanden. Ursache nicht als Produktfehler bestätigt.
