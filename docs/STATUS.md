# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `37cd937b5f284e52d66a0409e1e1071a23d00f7d`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `37cd937`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-37cd937.txt](evidence/inventory-37cd937.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 67 protokollierte Befunde (B01–B67) am Quellstand geprüft und behoben. Neu in dieser Runde: Die ZIP-Namensvalidierung der UI war schwächer als die Engine; `bad?.zip` ließ die Vorschau zu und scheiterte erst im Controller an `BAD_ZIP_NAME` (B67). Die UI spiegelt jetzt Länge, Endung, führenden Punkt und verbotene Zeichen, zeigt einen konkreten Hinweis und die Anleitung nennt die Grenzen.
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-37cd937.txt](evidence/target-37cd937.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-37cd937.txt](evidence/target-37cd937.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-37cd937-verify.json](evidence/studio-37cd937-verify.json), [reject-37cd937-verify.json](evidence/reject-37cd937-verify.json), [wal-37cd937.txt](evidence/wal-37cd937.txt)).
- **Python gesamt:** 244 gesammelt, 240 bestanden, 4 übersprungen, Exit 0 ([full-37cd937.txt](evidence/full-37cd937.txt)); Ziel-Suite 28/28 ([target-37cd937.txt](evidence/target-37cd937.txt)); SQLite-/WAL-Gate 19/19 ([wal-37cd937.txt](evidence/wal-37cd937.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-37cd937.txt](evidence/desktop-37cd937.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit 35 Schritten, Wiedergabe und Export bestanden; 500er-Skalenlauf mit p50 131 ms/p95 224 ms ([e2e-source-37cd937.txt](evidence/e2e-source-37cd937.txt), [installed-37cd937.txt](evidence/installed-37cd937.txt), [scale500-37cd937.txt](evidence/scale500-37cd937.txt)).
- **UI-Zusatzproben:** 201 Varianten mit Tastatur A/D/S, Bulk/Undo, Auftrags-/Namenspagination, Markdown-Übernahme und manueller Zuordnung ([ui-review-requests-37cd937.json](evidence/ui-review-requests-37cd937.json)); ZIP-Namensprobe vor dem Fix mit aktivem Vorschau-Button und `BAD_ZIP_NAME` ([Bericht](evidence/ui-zip-name-probe-before-37cd937.json), [Bild](evidence/ui-zip-name-probe-before-37cd937.png)), nach dem Fix mit deaktiviertem Button und Regelhinweis ([Bericht](evidence/ui-zip-name-probe-after-37cd937.json), [Bild](evidence/ui-zip-name-probe-after-37cd937.png)); installierter 201-Varianten-Export mit Vorschau 278,64 s, Export 524,70 s und 201 WAVs rekursiv ([Bericht](evidence/ui-export201-installed-37cd937.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-37cd937.json](evidence/release-check-37cd937.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-37cd937.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-131233`: Manifest-SHA256 `c9940e8a39f35111673a3653c447b427fc6b9456b9970443bfd16cfa0bf827be`, 5480 Dateien inkl. Manifest und Installer, 1169126595 Bytes, 5 Tool-Hashes geprüft ([package-37cd937.txt](evidence/package-37cd937.txt), [Paketinfo](evidence/package-37cd937-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-131233` ([install-37cd937.txt](evidence/install-37cd937.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-37cd937.txt](evidence/verify-37cd937.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-37cd937-verify.json](evidence/studio-37cd937-verify.json), [reject-37cd937-verify.json](evidence/reject-37cd937-verify.json)).
- Installierter E2E Exit 0, 35 Schritte; technische Wiedergabe 0 → 0,081785 s, 1 Export `foley-noise-01_v001.wav`, 0 Page-Errors ([installed-37cd937.txt](evidence/installed-37cd937.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-37cd937.txt](evidence/desktop-37cd937.txt)).
- Das Paket wurde aus Laufzeit-Commit `37cd937b5f284e52d66a0409e1e1071a23d00f7d` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen; G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten begrenzt; der 201er-Export bestätigt die Grenze in dieser Runde knapp (Vorschau 278,64 s, Export 524,70 s = zusammen 803,34 s). Ein Job-/Fortschrittsweg ist offen.
5. Ein paralleler E2E-Lauf zur vollen Python-Suite blieb in der Vorrunde an einer Warnungs-Checkbox im Vorschlagsdialog hängen; die isolierten Läufe bestanden. Ursache nicht als Produktfehler bestätigt, weiter beobachten.
6. Die Anleitung zur Wiederaufnahme nach einem Export-Absturz empfiehlt derzeit einen erneuten Export an dasselbe Ziel; ein offener Delivery-Intent blockiert das mit `DELIVERY_PENDING`, eine UI-Recovery fehlt. Als nächster Doku-/UI-Befund vorgemerkt.
