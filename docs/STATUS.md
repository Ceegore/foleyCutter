# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `3e984220ddff98b85d4495bc5557f6a123c91c04`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `3e98422`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-3e98422.txt](evidence/inventory-3e98422.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 68 protokollierte Befunde (B01–B68) am Quellstand geprüft und behoben. Neu in dieser Runde: Nach einem unterbrochenen Export blockierte `DELIVERY_PENDING` das Ziel, ohne dass der Dialog eine Wiederaufnahme anbot (B68). Der Exportdialog erkennt den Fall jetzt und bietet **Unterbrochenen Export abschließen** bzw. **zurückrollen** an; die Anleitung beschreibt den Ablauf.
- **Offener Befund B69 (Mittel):** Ein bewusst angefordeter Voll-Export nach vorhandener Baseline endet bei unverändertem Bestand mit `NOTHING_TO_EXPORT`, obwohl die Vorschau Einträge zeigt und der Plan einen Voll-Export ausdrücklich erlaubt. Die B68-Wiederverwendungsprobe verwendet deshalb Delta. Der Managed-Pfad ist in die Analyse einzubeziehen. Details in [QA.md](QA.md).
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-3e98422.txt](evidence/target-3e98422.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-3e98422.txt](evidence/target-3e98422.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-3e98422-verify.json](evidence/studio-3e98422-verify.json), [reject-3e98422-verify.json](evidence/reject-3e98422-verify.json), [wal-3e98422.txt](evidence/wal-3e98422.txt)).
- **Python gesamt:** 244 gesammelt, 240 bestanden, 4 übersprungen, Exit 0 ([full-3e98422.txt](evidence/full-3e98422.txt)); Ziel-Suite 28/28 ([target-3e98422.txt](evidence/target-3e98422.txt)); SQLite-/WAL-Gate 19/19 ([wal-3e98422.txt](evidence/wal-3e98422.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-3e98422.txt](evidence/desktop-3e98422.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit 35 Schritten, Wiedergabe und Export bestanden; 500er-Skalenlauf mit p50 109 ms/p95 193 ms ([e2e-source-3e98422.txt](evidence/e2e-source-3e98422.txt), [installed-3e98422.txt](evidence/installed-3e98422.txt), [scale500-3e98422.txt](evidence/scale500-3e98422.txt)).
- **UI-Zusatzproben:** 201er-Review-/Requests-Probe; Recovery-Proben mit simuliertem unterbrochenem Ordner-Export: vorher kein Angebot ([Bericht](evidence/ui-export-recovery-before-3e98422.json)), nachher Abschluss ([Bericht](evidence/ui-export-recovery-finish-3e98422.json)) und Zurückrollen ([Bericht](evidence/ui-export-recovery-rollback-3e98422.json)) jeweils samt erfolgreicher Delta-Wiederverwendung; B69-Fehlversuch im Voll-Modus dokumentiert ([Bericht](evidence/ui-export-full-after-recovery-open-3e98422.json)).
- **Installierter 201-Varianten-Export:** Vorschau 378,40 s, Export 519,28 s (zusammen 897,68 s), 201 WAVs rekursiv; Exit 0 ([Bericht](evidence/ui-export201-installed-3e98422.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-3e98422.json](evidence/release-check-3e98422.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-3e98422.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-142134`: Manifest-SHA256 `322602af541214105f926bd77417cd5763a1ec1f5dea7dcd2ecc2253c41bba47`, 5480 Dateien inkl. Manifest und Installer, 1169129329 Bytes, 5 Tool-Hashes geprüft ([package-3e98422.txt](evidence/package-3e98422.txt), [Paketinfo](evidence/package-3e98422-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-142134` ([install-3e98422.txt](evidence/install-3e98422.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-3e98422.txt](evidence/verify-3e98422.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-3e98422-verify.json](evidence/studio-3e98422-verify.json), [reject-3e98422-verify.json](evidence/reject-3e98422-verify.json)).
- Installierter E2E Exit 0, 35 Schritte; technische Wiedergabe 0 → 0,105458 s, 1 Export `foley-noise-01_v001.wav`, 0 Page-Errors ([installed-3e98422.txt](evidence/installed-3e98422.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-3e98422.txt](evidence/desktop-3e98422.txt)).
- Das Paket wurde aus Laufzeit-Commit `3e984220ddff98b85d4495bc5557f6a123c91c04` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. **B69 beheben:** Voll-Export mit vorhandener Baseline darf nicht mit `NOTHING_TO_EXPORT` enden und darf im Voll-Modus die ausgewählten Varianten nicht stillschweigend auslassen; Engine-Tests für Folder/ZIP und Managed ergänzen. Danach die B68-Wiederverwendung mit Voll testen.
2. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
3. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
4. G1: vollständige Crash-Matrix für Recovery belegen; G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
5. Der RPC-Weg für lange Importe/Exporte bleibt synchron; der 201er-Export lag jetzt bei Vorschau 378,40 s und Export 519,28 s (zusammen 897,68 s). Ein Job-/Fortschrittsweg ist offen.
6. Ein paralleler E2E-Lauf zur vollen Python-Suite blieb in einer Vorrunde an einer Warnungs-Checkbox hängen; die isolierten Läufe bestanden. Ursache nicht als Produktfehler bestätigt.
7. Die Managed-Recovery ist im Dialog über Ziel- und Arbeitsverzeichnis-Token verdrahtet, aber nicht mit einem Crash-Fixture end-to-end getestet.
