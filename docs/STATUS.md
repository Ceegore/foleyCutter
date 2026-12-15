# Foley Sound Studio – Status

Stand 2026-12-15, Laufzeit-Commit `2a4cdb5b3e27a4152d76226e4286c66729ea240c`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `2a4cdb5`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-2a4cdb5.txt](evidence/inventory-2a4cdb5.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 24 protokollierte Befunde (B01–B24) am Quellstand geprüft und behoben, darunter Worker-Zeitgeber, Stapelgrenzen, Ressourcen-Admission, Export-/Recovery-Verträge, ZIP-Namensübergabe, Request-Zuordnung, Loop-DTO/Crossfade, Namensvorschau und die zugehörigen UI-Grenzen.
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-2a4cdb5.txt](evidence/target-2a4cdb5.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-2a4cdb5.txt](evidence/target-2a4cdb5.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-2a4cdb5-verify.json](evidence/studio-2a4cdb5-verify.json), [reject-2a4cdb5-verify.json](evidence/reject-2a4cdb5-verify.json), [wal-2a4cdb5.txt](evidence/wal-2a4cdb5.txt)).
- **Python gesamt:** 241 gesammelt, 237 bestanden, 4 übersprungen, Exit 0 ([full-2a4cdb5.txt](evidence/full-2a4cdb5.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 31/31 Node-Tests bestanden ([desktop-2a4cdb5.txt](evidence/desktop-2a4cdb5.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit Wiedergabe und Export bestanden; 500er-Skalenlauf bestanden ([e2e-source-2a4cdb5.txt](evidence/e2e-source-2a4cdb5.txt), [installed-2a4cdb5.txt](evidence/installed-2a4cdb5.txt), [scale500-2a4cdb5.txt](evidence/scale500-2a4cdb5.txt)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-2a4cdb5.json](evidence/release-check-2a4cdb5.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-2a4cdb5.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261215-221717`: Manifest-SHA256 `2c270b295810d8e55231083d748aaa18519dabfab0c657347c4ced3491539afc`, 5480 Dateien inkl. Manifest und Installer, 1169119134 Bytes, 5 Tool-Hashes geprüft ([package-2a4cdb5.txt](evidence/package-2a4cdb5.txt)).
- Neue private Testinstallation `../Studio-Test-20261215-221717` ([install-2a4cdb5.txt](evidence/install-2a4cdb5.txt)); die bisherige Installation `../Foley Sound Studio` (r2) bleibt unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-2a4cdb5.txt](evidence/verify-2a4cdb5.txt)); Doctor Exit 0, `approved false`.
- Installierter E2E Exit 0, 11 Schritte; technische Wiedergabe 0 → 0,074411 s, 1 Export `foley-noise-01_v001.wav`, 0 Page-Errors ([installed-2a4cdb5.txt](evidence/installed-2a4cdb5.txt)). Kein Hörtest.
- Desktop 31/31 Node-Tests; TypeScript und Renderer-Build grün ([desktop-2a4cdb5.txt](evidence/desktop-2a4cdb5.txt)).
- Das Paket wurde aus Laufzeit-Commit `2a4cdb5b3e27a4152d76226e4286c66729ea240c` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen; G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Die bei der Fortsetzung gefundenen Fehler sind im Projektstand dokumentiert; offene UI- und Vertragsdetails sind dort mit dem jeweils nächsten Schritt vermerkt.
