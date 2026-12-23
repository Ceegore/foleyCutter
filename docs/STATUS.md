# Foley Sound Studio – Status

## Stand 2026-12-23: Version 0.1.2, FFmpeg in den Einstellungen

Quellstand `v0.1.2`. Neu gegenüber 0.1.1:

Die Einstellungen zeigen, welches FFmpeg die Anwendung benutzt (Version, Pfade von
`ffmpeg.exe` und `ffprobe.exe`). In der installierten Anwendung lässt es sich dort ändern:
**Ändern …** öffnet die Ordnerwahl im Hauptprozess, die Engine prüft und trägt die Programme
ein, und das neue FFmpeg gilt nach einem Neustart (**Jetzt neu starten** oder beim nächsten
Start). Die laufende Engine behält bis dahin ihr FFmpeg. Im Checkout legt die Einrichtung das
FFmpeg fest; dort wird es nur angezeigt. Der Renderer nennt dabei nie einen Pfad.

**Belege dieser Runde** (lokal, ein Rechner, Windows 11; das Paket wurde aus Commit `dfd7045`
ohne lokale Änderungen gebaut, der Tag enthält danach nur eine Teständerung und diesen Bericht):

| Prüfung | Ergebnis |
|---|---|
| Engine, vollständig | 1129 Tests: 1125 bestanden, 4 übersprungen (plattformbedingt), 0 fehlgeschlagen |
| Desktop: Typprüfung, Build, Node-Tests | sauber; 242 von 242 (7 neu: Brücke, Preload, Ablauf der Änderung) |
| Checkout, echte Anwendung: Nutzerweg (en, de), Produkt, Blackspots, Boot, Sprache | bestanden (Nutzerweg 15 Schritte je Sprache, Sprache 3 von 3); die Sprachtests prüfen zusätzlich die Anzeige in den Einstellungen in beiden Sprachen |
| Paket `Foley-Sound-Studio-Setup-0.1.2.exe` (137 MB), still in einen leeren Ordner installiert | Exitcode 0; 4588 Dateien, Versionsangaben 0.1.2, Lizenztexte vorhanden, keine FFmpeg-Programme |
| Installierte Anwendung, `installed.e2e.mjs` | 3 von 3, zweimal nacheinander (siehe Befund unten): erster Start trägt FFmpeg von selbst ein (11–16 s), der zweite liest kein Werkzeug erneut (2–7 s), der Installationsordner bleibt unverändert. Einstellungen: Anzeige von Version und Pfaden; falscher Ordner wird gemeldet und ändert nichts; abgebrochene Auswahl ändert nichts; ein anderer Ordner wird eingetragen; **Jetzt neu starten** beendet die Anwendung und startet eine neue Instanz; nach dem Neustart gilt das neue FFmpeg. Ohne FFmpeg: Hinweis in beiden Sprachen, **Beenden** trägt nichts ein |
| Installierte Anwendung, Nutzerweg | 2 von 2, 15 Schritte je Sprache |
| Aktualisierung: 0.1.1 installiert und einmal benutzt, dann das Setup 0.1.2 darüber | Der Ordner gleicht danach einer Neuinstallation (4588 Dateien, gleiche Gesamtgröße), „Installierte Apps“ nennt 0.1.2. Die Anwendung startet mit der vorhandenen Eintragung, liest FFmpeg nicht erneut und zeigt den neuen Abschnitt in den Einstellungen |
| Stille Deinstallation | Programm, Startmenü-Eintrag und Eintrag unter „Installierte Apps“ entfernt; Benutzerdaten unberührt |

**Befund beim Prüfen des Pakets.** Der Test „ohne FFmpeg … **Beenden**“ schlug im ersten Lauf
fehl: 60 s nach **Beenden** gab es den Prozess noch. Nachgemessen: Die Anwendung beendet sich
sofort (der Dialog verschwindet, `app.exit(0)` folgt binnen Millisekunden, kein Fenster
bleibt). Danach braucht Electron für den Abbau seines Prozesses auf dem ausgelasteten
Entwicklungsrechner meist 1 bis 10 s, gelegentlich 45 bis 61 s; in dieser Zeit hat der Prozess
einen Thread, kein Fenster und zuletzt keine offenen Handles. Eine Electron-Anwendung ganz ohne
Code dieses Projekts verhielt sich im Kontrollversuch genauso (2 von 18 Läufen: 45 und 47 s).
Geändert wurde deshalb der Test, nicht die Anwendung: Er prüft getrennt, dass der Dialog
verschwindet und kein Fenster folgt, und dass der Prozess mit Code 0 endet, mit längerer Frist
für das Zweite. Folge für Nutzer: Direkt nach dem Schließen der Anwendung kann das Setup eine
Aktualisierung mit dem Hinweis ablehnen, das Programm laufe noch. In der Aktualisierungsprüfung
geschah das viermal im Abstand von 5 s; der fünfte Aufruf gelang.

Nicht geprüft: das Fenster der neu gestarteten Instanz nach **Jetzt neu starten** (der Test
stellt nur fest, dass sie startet), die Ordnerauswahl des Betriebssystems selbst (im Test
beantwortet), die Seiten des Setups in interaktiver Bedienung, ein sauberes Windows und
Windows 10.

## Stand 2026-12-23: Version 0.1.1 mit Installationspaket

Quellstand `v0.1.1`. Neu gegenüber 0.1.0, Begründung in [decisions.md](decisions.md), ADR-024:

- **Start.** Die Anwendung las bei jedem Start alle gepinnten Werkzeuge zweimal vollständig
  (rund 800 MB im Hauptprozess, dieselben noch einmal in der Engine) und prüfte 110
  Vertragsschemata. Beides merkt sie sich jetzt und wiederholt es nur nach einer Änderung.
  Gemessen auf dem Entwicklungsrechner: Werkzeugprüfung im Hauptprozess 6,2 s → 0,014 s,
  Aufbau der Engine 6,7 s → 0,2 s.
- **Installationspaket.** `Foley-Sound-Studio-Setup-0.1.1.exe` (137 MB) installiert je
  Benutzer ohne Administratorrechte: Anwendung, Electron, Python-Laufzeit, NumPy, SciPy.
  Nicht signiert. Die Programme `ffmpeg.exe` und `ffprobe.exe` sind nicht enthalten.
- **FFmpeg in der installierten Anwendung.** Sie sucht FFmpeg selbst, trägt es ein und fragt
  nach dem Ordner, wenn sie nichts findet; ändern sich die eingetragenen Dateien, entscheidet
  der Nutzer.

**Belege dieser Runde** (lokal, ein Rechner, Windows 11; das Paket wurde aus Commit `52ced2f`
gebaut, der Tag ergänzt nur Test- und Dokumentationsänderungen):

| Prüfung | Ergebnis |
|---|---|
| Engine-Tests (`engine/tests`, `scripts/test_*.py`) | 1129 Tests: 1125 bestanden, 4 übersprungen (plattformbedingt), 0 fehlgeschlagen |
| Desktop: Typprüfung, Build, Node-Tests | sauber; 235 von 235 |
| Nutzerweg im Checkout, Englisch und Deutsch | 2 von 2, je 15 Schritte |
| Produkt, Blackspots, Boot, Sprache im Checkout | bestanden (Sprache 3 von 3) |
| Bau des Pakets | 4587 Dateien, 587 MB entpackt; Prüfungen des Baus bestanden (mitgelieferter Interpreter, Engine und npm-Pakete laufen; kein Lauf ändert eine Datei; kein Name oder Pfad des Baurechners im Paket) |
| Stille Installation in einen leeren Ordner | Exit 0; Startmenüeintrag, Eintrag unter „Installierte Apps“, Versionsangaben der .exe korrekt; kein `ffmpeg.exe`/`ffprobe.exe` im Paket |
| Installierte Anwendung, erster und zweiter Start (`installed.e2e.mjs`) | bestanden: FFmpeg ohne Rückfrage gefunden und eingetragen; zweiter Start liest kein Werkzeug erneut; Installationsordner danach unverändert. Erster Start 14 s, zweiter 6 s |
| Installierte Anwendung ohne FFmpeg | bestanden: Hinweis „FFmpeg wird benötigt“ auf Englisch und Deutsch mit den drei Schaltflächen; **Beenden** beendet mit Exit 0 und trägt nichts ein |
| Nutzerweg gegen die installierte Anwendung, Englisch und Deutsch | 2 von 2, je 15 Schritte, einschließlich Neustart und Vergleich der exportierten Samples |
| Stille Deinstallation | Exit 0; Ordner, Startmenüeintrag und Registry-Eintrag entfernt; Einstellungen unter `%APPDATA%\foley-sound-studio` unverändert (42 Dateien vorher und nachher) |

Der Nutzerweg gegen die installierte Anwendung dauerte im ersten Lauf 18 Minuten, im
direkten Vergleich danach 123 s gegenüber 262 s für denselben Weg im Checkout: Die Unterschiede
kommen von der wechselnden Auslastung des Rechners, nicht vom Paket.

**Nicht geprüft.**

- Ein sauberes Windows und Windows 10; ein Rechner ohne die Entwicklungswerkzeuge.
- Die Ordnerauswahl im Hinweis und der Fall „FFmpeg hat sich geändert“ in der echten
  Anwendung. Die Abläufe dahinter sind mit nachgestellten Dialogen geprüft
  (`tools_setup.test.mjs`).
- Das kleine Hinweisfenster „FFmpeg wird geprüft …“ wurde nicht angesehen.
- Die Seiten des Setups im Dialogbetrieb (geprüft wurde still), die Abschlussseite mit
  „jetzt starten“, die Desktop-Verknüpfung, ein Update über eine bestehende Installation in
  voller Größe.
- Weiterhin: kein Hörtest an echtem Foley-Material, keine Prüfung der Tonausgabe.

## Stand 2026-12-22: Überarbeitung nach End-to-End-Prüfung mit bekannten Ereignissen

Quellstand `v0.1.0`, veröffentlicht unter MIT-Lizenz (siehe [LICENSES.md](LICENSES.md)). Kein
Installationspaket; ältere lokal gebaute Pakete enthalten nichts von dem, was hier steht.
Die Commit-Kennungen, die weiter unten und in den QA-Dokumenten genannt werden, stammen aus
der Zeit vor der Veröffentlichung und stimmen nicht mit der öffentlichen Historie überein.

**Anlass.** Alle bisherigen Tests liefen mit Quellen von etwa einer Sekunde. Eine Prüfung mit
erzeugten Aufnahmen, deren Ereignisse exakt bekannt sind, zeigte, dass der Kernablauf mit
echtem Material nicht funktionierte:

- Ein Stapel über eine Stereoquelle von mehr als ~5 s startete nie (Speicherschätzung rund
  240-fach zu hoch) und blieb ohne Meldung auf „läuft“.
- Unter Windows fror der Analyse-Worker beim Start ein, bis die Oberfläche zufällig die nächste
  Anfrage schickte (geerbte Eingabe-Pipe des Controllers).
- Aus Quellen über 30 s ließ sich nichts schneiden.
- Erkennung an 73 bekannten Ereignissen: 44 richtig, 25 zerteilt, 4 abgeschnitten, 15 erfundene
  Clips.
- Jeder Clip verlangte ein Warn-Häkchen; Stapel-Clips hießen `general_batch_<id>_v007.wav`;
  Umbenennen war unmöglich; nach jedem Engine-Update war kein angenommener Clip exportierbar.

**Was geändert wurde** steht mit Begründung in [decisions.md](decisions.md), ADR-013 bis
ADR-023. Kurz: neue Erkennung (`segment_v2`), Schnitte aus Quellen bis 60 min (5 min je
Schnitt), ehrliche Stapelzustände, private Protokoll-Pipes, Fades und Übersteuerungsbehandlung,
Namen aus Auftrag/Quelle mit Umbenennen, Import von 17 Formaten mit Spurauswahl und
Mehrkanal-Downmix, Export-Reparaturen (verwaltete Ziele, Recovery, Prüfung), neu gebaute
Prüf- und Schnittoberfläche, Oberfläche und Engine in Englisch und Deutsch mit Umschalter
(Englisch als Vorgabe, Deutsch bei deutschem Betriebssystem). Wellenform-Anfragen lesen die
Datei blockweise statt einmal je Bildspalte (eine Ansicht mit 4096 Spalten: 2,7 s → 0,04 s);
davor hielt jede Ansicht die Wiedergabe auf, weil die Engine Anfragen nacheinander beantwortet.

**Belege dieser Runde** (alle Läufe lokal auf dieser Maschine, Windows 11, normale
Prozesspriorität):

| Prüfung | Ergebnis |
|---|---|
| Erkennung, 13 Szenen / 73 bekannte Ereignisse | 73 richtig, 0 erfundene Clips |
| Erkennung, 24 nachträglich geschriebene Stressszenen / 289 Ereignisse | 275 richtig, 0 erfundene Clips; Rest: 7 überlappende Hammerschläge (kurz vor dem Anschlag getrennt und markiert), 5 Einsätze 0,3–6,4 ms zu spät, 1 Ereignis mit 97 % Energie in lautem Raum, 1 Ereignis nur 6 dB über dem Raum |
| Ende zu Ende über den echten Controller (Import → Erkennung → Annahme → Export), 13 Szenen | alle Clips exportiert und verifiziert; zwischen den Fades Sample für Sample gleich der Quelle |
| Engine-Suite `engine/tests` + `scripts/test_*.py` | 1096 Tests: 1092 bestanden, 4 übersprungen (plattformbedingt), 0 fehlgeschlagen |
| Desktop | Typprüfung sauber, Renderer gebaut, 204 von 204 Node-Tests bestanden |
| Echte App (Electron + echte Engine), `journey.e2e.mjs` | 15 von 15 Schritten, je einmal auf Englisch und auf Deutsch: Projekt, Import, Erkennung, Hören, Entscheiden, Sprache umschalten und zurück, Nachschneiden, Umbenennen, Export, Vergleich der exportierten Samples mit der Quelle, Neustart, 7 Minuten Stereo ab 6:30 |
| Echte App, `language.e2e.mjs` | 3 von 3: erster Start folgt dem Betriebssystem, Umschalten in den Einstellungen, Wahl bleibt nach Neustart, `FOLEY_LANG` geht vor |
| Echte App, `product.e2e.mjs` / `blackspots.e2e.mjs` / `boot.e2e.mjs` | bestanden (fest auf Deutsch) |

Dauerhafte Tests gegen bekannte Ereignisse: `engine/tests/test_segment_ground_truth.py`,
`engine/tests/test_e2e_ground_truth.py`, `engine/tests/test_render_long_source.py`,
`engine/tests/test_rpc_idle_batch.py`.

**Bewusste Abweichungen vom Masterkonzept** (zur Entscheidung, siehe ADR-015 und ADR-021):
Übersteuerung wird mit einem konstanten, dokumentierten Faktor abgesenkt und als Warnung
gemeldet statt hart gesperrt; vom Nutzer angeforderte Fades werden in voller Länge angewendet
(automatische bleiben bei 2 ms/5 ms); Loop-Überblendung hält den Pegel statt rein linear zu
mischen.

**Offen.**
- Keine Bewertung an echtem Foley-Material durch Hören; alle Erkennungsbelege sind synthetisch.
- Hörbare Ausgabe: die App-Tests laufen mit abgeschalteter Tonausgabe (echtes Medienelement,
  kein Audiogerät). Ob aus dem Lautsprecher das Richtige kommt, hat kein Test geprüft.
- `product.e2e.mjs` wurde neu geschrieben (rund 7000 → 500 Zeilen). Nicht mehr in der App
  geprüft: Stapel pausieren/fortsetzen/abbrechen und der Knopf „Endlos“. Der Lauf erzeugt
  keine Renderer-Abdeckungsdaten mehr.
- Ein wirklich unterbrochener Export in der App (der Test stellt den Zustand nach), Quellen
  von einer Stunde in der App (längste geprüfte: 7 Minuten Stereo) und `scale.e2e.mjs`
  (braucht ein vorbereitetes Lastprojekt) sind nicht gelaufen.
- `acceptance.json`, `release_evidence.json`, `QA*.md`, `COVERAGE.md` und die Paket-/Gate-Angaben
  weiter unten beziehen sich auf den Stand vom 16.12. und wurden nicht neu ausgestellt.
- Mehr als 1024 Ereignisse in einer Quelle: es werden die ersten 1024 geschnitten, die Quelle
  trägt den Hinweis `EVENTS_TRUNCATED`.
- Loops tragen keine eingebetteten Loop-Punkte (`smpl`).
- Start des Controllers prüft die Hashes von FFmpeg/FFprobe (je ~240 MB) bei jedem Start; das
  kostet auf diesem Rechner mehrere Sekunden. Eine Beschleunigung über die Datei-Identität wäre
  möglich, schwächt aber die Integritätsprüfung, und ist deshalb nicht umgesetzt.

---

## Früherer Stand (2026-12-16)

Stand 2026-12-16, Laufzeit-Commit `6309dade2a0d28b9af1ea4a1ea75af8c08c5a83a`, Windows 11 Pro x64 Build 26200, Einzelmaschine, keine frische VM.
**Kein Release, kein Gate bestanden, keine Karte done, keine Abnahme.** Zahlen sind lokale Läufe mit Exit-Code und Log unter `docs/evidence/` (Suffix `6309dad`) und im Projektstand außerhalb des Repos.
Referenz-Kit nur Referenz, nicht zur Laufzeit; Kit-Läufe zählen nicht als Produktabnahme.

## Aktuelle Karte
- **P0a: in_progress.** Inventar erneuert, doch Lizenz- und Paketentscheidung bleiben offen (`approved false`, [inventory-6309dad.txt](evidence/inventory-6309dad.txt)).
- Übrige Karten blocked durch das P0a-Gate; vorhandener Code ist kein Kartenabschluss.

## Fortschritt dieser Runde
- **Fehlerkorrekturen:** 80 protokollierte Befunde (B01–B80) am Quellstand geprüft und behoben. Neu in dieser Runde: Ein extern verändertes Ziel-Manifest wurde beim Managed-Finish still beiseitegeschoben und durch das neue Manifest ersetzt (B80). Jetzt werden vor jeder sichtbaren Änderung nur das bekannte alte oder das erwartete neue Manifest akzeptiert; fremde Manifestbytes blockieren mit `FOREIGN_BYTES`. Zusätzlich decken zwei neue Tests Teilschreibfehler beim Managed-Publish ab (Finish und Rollback).
- **T01:** 101 identische Kopien mit verschachteltem Ordner, Reimport dedupliziert ([target-6309dad.txt](evidence/target-6309dad.txt)).
- **T13, T58:** synthetisch auf Frame-Ebene belegt ([target-6309dad.txt](evidence/target-6309dad.txt)).
- **T51:** installiertes SQLite 3.53.1, offizielle Source-ID bestätigt; positive und negative Doctor-Prüfung ([studio-6309dad-verify.json](evidence/studio-6309dad-verify.json), [reject-6309dad-verify.json](evidence/reject-6309dad-verify.json), [wal-6309dad.txt](evidence/wal-6309dad.txt)).
- **Python gesamt:** 264 gesammelt, 260 bestanden, 4 übersprungen, Exit 0 ([full-6309dad.txt](evidence/full-6309dad.txt)); Ziel-Suite 28/28 ([target-6309dad.txt](evidence/target-6309dad.txt)); SQLite-/WAL-Gate 19/19 ([wal-6309dad.txt](evidence/wal-6309dad.txt)).
- **Export-Suiten:** 37/37 ([export-tests-6309dad.txt](evidence/export-tests-6309dad.txt)); die beiden Teil-Publish-Tests bestehen ebenfalls ([Log](evidence/managed-partial-publish-tests-6309dad.txt)).
- **Desktop:** Typprüfung, Renderer-Build und 32/32 Node-Tests bestanden ([desktop-6309dad.txt](evidence/desktop-6309dad.txt)).
- **E2E:** Quell- und installierter Mehrfachimport mit 35 Schritten, Wiedergabe und Export bestanden; 500er-Skalenlauf mit p50 221 ms/p95 350 ms ([e2e-source-6309dad.txt](evidence/e2e-source-6309dad.txt), [installed-6309dad.txt](evidence/installed-6309dad.txt), [scale500-6309dad.txt](evidence/scale500-6309dad.txt)).
- **UI-Zusatzproben:** 201er-Review-/Requests-Probe in dieser Runde ([Bericht](evidence/ui-review-requests-6309dad.json)); die UI-Änderungen aus B70–B73 bleiben unverändert gültig.
- **Installierter 201-Varianten-Export:** Vorschau 141,94 s, Export 175,45 s, 201 WAVs rekursiv; Exit 0 ([Bericht](evidence/ui-export201-installed-6309dad.json)).

## Reste
- **4 bestandene Kriterien:** T01, T13, T58, T51 (Details in [acceptance.json](acceptance.json)).
- **5 blocked:** T19, T46, T47, T49, T74.
- **97 not_run:** kein vollständiger Nachweis.
- Release-Check des Kits: Exit 2 erwartet, 109 offene Nachweise (99 Tests und 10 zusätzliche Prüfungen), zurückgestellt T19, T46, T47 ([release-check-6309dad.json](evidence/release-check-6309dad.json)).

## Gates
- **G0:** integrierte Kette gelaufen, Audio-Timeline nur technisch; kein Hörtest, formale P0/P1-Abnahme offen.
- **G1:** Recovery-Test unvollständig; Folder/ZIP-Staging-Recovery, Autoritätsverfall-Guard, UI-Einstieg, Managed-Rollback, Managed-Finish, Teil-Publish-Fälle und Fremdmanifest-Abwehr sind belegt, die vollständige Crash-Matrix steht aus.
- **G3:** realer Hörtest fehlt, vom Nutzer zurückgestellt.
- **G2/G4:** optional, vom Nutzer zurückgestellt; ML-Modell nicht geprüft.
- **G5:** braucht G0, G1, G3, Performance- und Lizenznachweise.
- Keine 100/500-Video-Performance; der 500er-UI-Lauf belegt Bedienung und Latenzen, keine Gesamtbenchmark ([performance](evidence/scale500-6309dad.txt)).

## Paket / Installation
- `out/Studio-Windows-x64-20261216-214157`: Manifest-SHA256 `8466b4ad7018594718d99de008e324f3c63f71c28e168974c35c82b93a01972e`, 5480 Dateien inkl. Manifest und Installer, 1169151799 Bytes, 5 Tool-Hashes geprüft ([package-6309dad.txt](evidence/package-6309dad.txt), [Paketinfo](evidence/package-6309dad-info.json)).
- Neue private Testinstallation `../Studio-Test-20261216-214157` ([install-6309dad.txt](evidence/install-6309dad.txt)); die bisherigen Installationen (r2 und frühere Entwicklungsbuilds) bleiben unverändert.
- Verifikation des installierten Exports Exit 0, `status ok`, 1 Eintrag ([verify-6309dad.txt](evidence/verify-6309dad.txt)); Doctor Exit 0, `approved false`, Negativfall Exit 2 ([studio-6309dad-verify.json](evidence/studio-6309dad-verify.json), [reject-6309dad-verify.json](evidence/reject-6309dad-verify.json)).
- Installierter E2E Exit 0, 35 Schritte; technische Wiedergabe 0 → 0,1113 s, 1 Export `foley-export-20261216T204503Z-c02f8698`, 0 Page-Errors ([installed-6309dad.txt](evidence/installed-6309dad.txt)). Kein Hörtest.
- Desktop 32/32 Node-Tests; TypeScript und Renderer-Build grün ([desktop-6309dad.txt](evidence/desktop-6309dad.txt)).
- Das Paket wurde aus Laufzeit-Commit `6309dade2a0d28b9af1ea4a1ea75af8c08c5a83a` gebaut. Nachfolgende reine Dokumentations- und Evidenzänderungen ändern die Laufzeit nicht.

## Reproduktion
Befehle stehen in [QA.md](QA.md). Exit-Codes: Python 0, Ziel-Suite 0, WAL-Gate 0, Desktop 0, Quell-E2E 0, Skalen-E2E 0, Paket 0, Installation 0, installierter E2E 0, Export-Verifikation 0, Doctor 0; negative Doctor-Prüfung 2 erwartet; Release-Check 2 erwartet.

## Offen / nächste Schritte
1. P0a: Inventar kuratieren, Paketentscheidung in [decisions.md](decisions.md) festhalten.
2. Offene T-IDs mit Log, Exit-Code, Commit, Umgebung und Paket belegen oder ehrlich blocked halten; [acceptance.json](acceptance.json) weiter synchronisieren.
3. G1: vollständige Crash-Matrix für Recovery belegen. G0: Windows-Hörprüfung unbestätigt; G3 bleibt zurückgestellt; G2 und ML bleiben bis Freigabe zurückgestellt.
4. Der RPC-Weg für lange Importe/Exporte bleibt synchron und auf 15 Minuten pro Aufruf begrenzt; ein Job-/Fortschrittsweg ist offen.
5. Ein paralleler E2E-Lauf zur vollen Python-Suite blieb in einer Vorrunde an einer Warnungs-Checkbox im Vorschlagsdialog hängen; die isolierten Läufe bestanden. Ursache nicht als Produktfehler bestätigt.
6. Für Ordner/ZIP bietet die UI im gültigen Staging nur **Unterbrochenen Export auflösen**; ein freiwilliger Abbruch bei weiterhin gültiger Freigabe ist derzeit nur über den Engine-Aufruf `export.recover` mit `action=rollback` möglich. Der Managed-Einstieg bei 0 akzeptierten Varianten ist auf Engine-/Vertragsebene getestet, aber nicht per UI-Probe.
