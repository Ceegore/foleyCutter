# QA Test Plan 2 — Blackspots ausserhalb der Coverage-getriebenen Plan-1-Pruefung

Stand: 18.12.2026, Runde 159. Plan 2 ergaenzt Plan 1 (statische Coverage, Whitebox-Fault-Injection, Python-/Node-Tests) um System- und Blackspot-Pruefungen, die von der Coverage-Messung nicht erfasst oder durch das Standard-E2E-Setup (insbesondere `FOLEY_E2E_SKIP_AUDIO=1` und die IPC-Fault-Injection) verdeckt wurden.

## Ausgangslage

- Plan 1 eingefroren (siehe QA_COVERAGE_EXCLUSIONS.md): Python 39/39 Dateien 100 %, 895 Tests; Node 163 Tests; Renderer statisch 96,75 % Statements / 98,64 % Lines / 91,51 % Branches / 100 % Functions (R158). Alle offenen Statement-Luecken sind defensiv/unerreichbar.
- Bekannte Abdeckungs-/Umgebungsblackspots: kein Audiogeraet (Playback-Pfad wird mit synthetischen Media-Events getestet), echte OS-Dialoge werden ueber die Test-Queue simuliert, keine echte Electron-Persistenz ueber App-Neustarts, kein Bridge-missing-Fenster, keine echte CSP-/Isolationspruefung, keine Accessibility-Pruefung, keine Referenz-Import-End-to-End-Pruefung mit echtem Commit.

## Strategie und Umfang

Plan 2 laeuft als eigenstaendige Blackspot-E2E-Suite (Playwright/Electron, echte App, echte Projektdateien in einem temporaeren Verzeichnis unter D:) sowie als statische Build-/Sicherheitspruefung. Die Faelle sind absichtlich nicht an Istanbul-Coverage gekoppelt. Jeder Fall protokolliert Ergebnis und Artefakte; unerwartete PageErrors, Konsolenfehler und Haenger sind Fehler.

### B1 — Fehlende Desktop-Bruecke (Preload-Ausfall)
Zusaetzliches BrowserWindow ohne Preload mit dem gebauten Renderer laden. Erwartung: `.boot-error` mit „Die Desktop-Brücke ist nicht verfügbar…“, keine unbehandelte Exception, kein weisser Bildschirm. Zusaetzlich: normales Fenster funktioniert weiterhin.

### B2 — IPC-Grenze und Eingabe-Haerten
Aus dem Renderer: `window.studio.call` mit unbekannter Methode, fehlenden/ungueltigen Parametern (z. B. `candidates.list` mit limit 0/negativ, `project.open` mit ungueltigem/leerem Token, `media.peaks` mit falschen Feldern). Erwartung: strukturierte Fehler (Error mit Code/Message), kein Haenger, App bleibt bedienbar. Kein Zugriff auf Node/`require`/`process`; `window.studio` ist frozen und nicht ueberschreibbar.

### B3 — Persistenz ueber App-Neustart
Projekt mit dem GUI anlegen, eine Testquelle importieren, eine Variante rendern, App beenden; App mit demselben User-Data-Verzeichnis neu starten, Projekt erneut oeffnen. Erwartung: Projektname, Quelle, Peak-/Kandidatendaten und UI-Zustand sind erhalten, Projekt-Lock ist frei, die Oberflaeche ist voll bedienbar. Testmedium wird deterministisch als WAV erzeugt (keine Musik, nur Rauschen).

### B4 — Referenz-Importmodus End-to-End
Frisches Projekt; Datei im Referenzmodus importieren (ohne Kopie). Erwartung: Quelle erscheint in der UI, Projektzustand/SQLite markiert die Quelle als Referenz, Original bleibt am externen Ort, Projekt-Sources-Verzeichnis enthaelt keine Kopie; danach kann die Quelle weiterverwendet werden. (Gegenstueck zum Kopiermodus.)

### B5 — Fehlerhafte Projektquelle und Erholung
Projekt-Oeffnen mit ungueltigem/leerem/nicht-Projekt-Pfad und mit einem Verzeichnis ohne Projektdateien. Erwartung: klare Fehlermeldung, Verbleib auf dem Splash, kein Crash; anschliessend laesst sich ein gueltiges Projekt oeffnen. Zusaetzlich: Projekt mit absichtlich beschaedigter/projektfremder Datei in einer Kopie -> kontrollierte Fehlermeldung, keine Datenzerstoerung.

### B6 — Grosse und ungewoehnliche Eingaben
Unicode-/Leerzeichen-/sehr langer Projektname und Quellname, 4-MB-Request-Text (Limit), negative/riesige Frame-Werte, leerer ZIP-Name, Sonderzeichen in ZIP-/Praefixfeldern, Verzeichnis-/Dateinamen mit fuehrendem Punkt. Erwartung: Validierungsfehler statt Crash, keine falsche Uebernahme, konsistente UI.

### B7 — Barrierefreiheit und Tastaturbedienung
Splash und Projektansicht: alle interaktiven Controls haben zugaengliche Namen (Text oder aria-label), Dialoge role/aria-modal/Label, Escape schliesst (sofern nicht busy), Fokus ist sichtbar und kehrt nach Schliessen sinnvoll zurueck, Tastaturbedienung (Tab/Enter/Space/Escape) erreicht die Kernaktionen. Automatisierte DOM-Audit-Prüfung auf fehlende Namen/Rollen.

### B8 — Sicherheit und Produktionsbuild
Produktionsdist: strikte CSP-Meta wie vorgesehen (`default-src 'none'`, `script-src 'self'`, kein Inline-Script), kein `eval`/`new Function` im Bundle, kein Node-`require`/`process` im Renderer, `window.studio` frozen. Versuch, ein Inline-Script einzuschleusen, darf durch CSP nicht ausgefuehrt werden; keine Remote-Ressourcen im HTML.

### B9 — Robustheit unter Wiederholung und schnellen Aktionen
Wiederholtes Oeffnen/Schliessen der Dialoge (Batch, Loop, Auftraege, Export, Vorschlaege) und schnelle Doppelklicks auf Aktionen waehrend laufender Arbeit; danach keine haengenden Overlays, keine PageErrors, Kernfunktionen weiter nutzbar.

### B11 — Projekt-Lock-Konkurrenz zwischen zwei App-Instanzen
Zwei gleichzeitig laufende App-Instanzen mit unterschiedlichem User-Data oeffnen dasselbe Projekt. Die zweite Instanz muss mit `PROJECT_LOCKED` scheitern, auf dem Splash bleiben und bedienbar sein; die erste Instanz und ihr Projekt muessen unveraendert weiterlaufen. Nach Schliessen der ersten Instanz muss das Projekt wieder oeffenbar sein (B5-Recovery).

### B10 — Medien-/Player-Verhalten ohne Audiohardware
Synthetische Media-Events (ended, error, abort, loadedmetadata/timeupdate, ungueltige duration) in einem echten Projekt: Player-Zustand bleibt konsistent, Stop/Pause beendet Versuche, keine haengenden Busy-Zustaende, keine PageErrors; Verhalten ohne Audiogeraet dokumentiert.

## Ausfuehrung und Abnahmekriterien

- Eigener Testlauf (Skript unter apps/desktop/tests/blackspots.e2e.mjs), zusaetzlich die regulaeren Python-/Node-Tests und der normale Haupt-E2E-Lauf.
- Exit-Kriterium Plan 2: **zwei aufeinanderfolgende, vollstaendig gruene Blackspot-Laeufe** mit null gefundenen Defekten/Seeds; gefundene Defekte werden im Quellstand behoben und die Laeufe wiederholt.
- Evidenz: Laufprotokoll, Screenshots bei Fehlern, temporaere Projektpfade/Locks werden nach dem Lauf geprueft und auf D: bereinigt; C: bleibt frei von QA-Daten.

## Status

**Runde 160: ausgefuehrt und abgenommen.** Implementierung: `apps/desktop/tests/blackspots.e2e.mjs`; Evidenz und Laufhistorie: [qa/plan2/README.md](qa/plan2/README.md).

- Lauf 1 rot (Harness: fehlender Render im Referenzprojekt vor B10), behoben; Laeufe 2/3 gruen.
- Suite gehaertet (lange Unicode-Projekt-/Dateinamen, beschaedigte Kopie eines echten Projekts, Fokuspruefung, Doppelaktivierung); Lauf 4 rot durch Node-25-`cpSync`-Absturz bei langem Unicode-Pfad (0xC0000409), durch eigene rekursive Kopie ersetzt.
- **Laeufe 5 und 6: zwei aufeinanderfolgende vollstaendig gruene Laeufe** der Suite ohne B11 (12 Schritte, 0 PageErrors). B11 (Projekt-Lock-Konkurrenz) ergaenzt; Laeufe 7/8 gruen. Finale Suite B1-B11: **Laeufe 9 und 10 gruen** (13 Schritte, 0 PageErrors, `PROJECT_LOCKED` im Konfliktfall). Abnahmekriterium erfuellt; [blackspots-run9.txt](qa/plan2/blackspots-run9.txt), [blackspots-run10.txt](qa/plan2/blackspots-run10.txt).
