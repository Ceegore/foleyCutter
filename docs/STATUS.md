# Foley Sound Studio – Status

Stand 2026-12-16, Laufzeit-Commit `4ab10bd05ccdc2b8b34b1e7bb1053a03c76f016c`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `4ab10bd`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-4ab10bd.txt](evidence/inventory-4ab10bd.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 72 protokollierte Befunde (B01–B72) am Quellstand geprüft und behoben. Neu in dieser Runde: Bei `AUTHORIZATION_STALE` lieferte die Engine den Hinweis `rollback`, die UI bot jedoch keinen Abbruch an; der wiederholte Auflösen-Versuch scheiterte identisch (B72). Jetzt erscheint für Ordner/ZIP nach dieser Meldung **Unterbrochenen Export verwerfen**; Managed behält **Zurückrollen**. Der Guard gegen veraltete Freigabe ist per Fixture und Engine-Test belegt.
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-4ab10bd.txt](evidence/target-4ab10bd.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-4ab10bd.txt](evidence/target-4ab10bd.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-4ab10bd-verify.json](evidence/studio-4ab10bd-verify.json), [reject-4ab10bd-verify.json](evidence/reject-4ab10bd-verify.json), [wal-4ab10bd.txt](evidence/wal-4ab10bd.txt)).
- **Python gesamt:** 253 gesammelt, 249 bestanden, 4 übersprungen, Exit 0 ([full-4ab10bd.txt](evidence/full-4ab10bd.txt)); Ziel-Suite 28/28 ([target-4ab10bd.txt](evidence/target-4ab10bd.txt)); SQLite-/WAL-Gate 19/19 ([wal-4ab10bd.txt](evidence/wal-4ab10bd.txt)).
- **Export-Suiten:** 26/26, inklusive Staging-Recovery und neuem Guard-Test `test_recovery_requires_current_authorization` ([export-tests-4ab10bd.txt](evidence/export-tests-4ab10bd.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-4ab10bd.txt](evidence/desktop-4ab10bd.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit 35 Schritten, Wiedergabe und Export bestanden; 500er-Skalenlauf mit p50 96 ms/p95 194 ms ([e2e-source-4ab10bd.txt](evidence/e2e-source-4ab10bd.txt), [installed-4ab10bd.txt](evidence/installed-4ab10bd.txt), [scale500-4ab10bd.txt](evidence/scale500-4ab10bd.txt)).
- **UI-Zusatzproben:** 201er-Review-/Requests-Probe; Staging-Recovery; neu: Stale-Autorisierung mit verbleibender akzeptierter Variante → Auflösen verweigert Veröffentlichung → **Unterbrochenen Export verwerfen** → Ziel bereinigt ([Guard-Fixture](evidence/authorization-stale-probe-4ab10bd.txt), [UI-Bericht](evidence/recovery-stale-ui-4ab10bd.json)).
- **Installierter 201-Varianten-Export:** Vorschau 141,18 s, Export 265,05 s, 201 WAVs rekursiv; Exit 0 ([Bericht](evidence/ui-export201-installed-4ab10bd.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-4ab10bd.json](evidence/release-check-4ab10bd.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig; Folder/ZIP-Staging-Recovery und der Autoritätsverfall-Guard sind belegt, die vollständige Crash-Matrix steht aus.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-4ab10bd.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-170411`: Manifest-SHA256 `5fc473ad6cf2269a1f113d883aff609ba96d30055de80c1d6b3183350a1180a7`, 5480 Dateien inkl. Manifest und Installer, 1169140704 Bytes, 5 Tool-Hashes geprüft ([package-4ab10bd.txt](evidence/package-4ab10bd.txt), [Paketinfo](evidence/package-4ab10bd-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-170411` ([install-4ab10bd.txt](evidence/install-4ab10bd.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-4ab10bd.txt](evidence/verify-4ab10bd.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-4ab10bd-verify.json](evidence/studio-4ab10bd-verify.json), [reject-4ab10bd-verify.json](evidence/reject-4ab10bd-verify.json)).
- Installierter E2E Exit 0, 35 Schritte; technische Wiedergabe 0 → 0,0589 s, 1 Export `foley-export-20261216T160613Z-fee1ef8c`, 0 Page-Errors ([installed-4ab10bd.txt](evidence/installed-4ab10bd.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-4ab10bd.txt](evidence/desktop-4ab10bd.txt)).
- Das Paket wurde aus Laufzeit-Commit `4ab10bd05ccdc2b8b34b1e7bb1053a03c76f016c` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Belege zu offenen T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket sammeln oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen; `AUTHORIZATION_STALE` ist jetzt per Fixture und Test belegt. G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten pro Aufruf begrenzt; ein Job-/Fortschrittsweg ist offen.
5. Ein paralleler E2E-Lauf zur vollen Python-Suite blieb in einer Vorrunde an einer Warnungs-Checkbox im Vorschlagsdialog hängen; die isolierten Läufe bestanden. Ursache nicht als Produktfehler bestätigt.
6. **Recovery-Zugang:** Der Recovery-Dialog wird über einen erneuten Export-Start erreicht und setzt mindestens eine akzeptierte Variante voraus. Sind nach dem Absturz alle Varianten abgelehnt, ist der Export-Knopf deaktiviert und die Recovery aus der UI nicht erreichbar. Ein lesender Pending-/Recovery-Einstieg ohne Kandidatenauswahl ist der nächste technische Schritt.
7. Für Ordner/ZIP bietet die UI im gültigen Staging nur **Unterbrochenen Export auflösen**; ein freiwilliger Abbruch bei weiterhin gültiger Freigabe ist derzeit nur über den Engine-Aufruf `export.recover` mit `action=rollback` möglich. Nach `AUTHORIZATION_STALE` steht **Unterbrochenen Export verwerfen** zur Verfügung.
