# QA-Plan 1 — Paranoides 100-%-Coverage- und Vollflow-Programm

**Version:** 1.1 · **Erstellt:** 2026-12-17 · **Status:** aktiv — Cycle 0 korrigiert abgeschlossen, Cycle 1 läuft · **Stichtag:** 2026-12-17
**Ziel-Commit bei Planerstellung:** `e8f97fd394b4bfd68b4e0db6271fa0b40ecf603e` (Produktlaufzeit `6309dad…`)
**Geltungsbereich:** die gesamte lokale Foley-Sound-Studio-Auslieferung inklusive Engine, Controller, Desktop-Main/Preload, Renderer, Skripte, Paketierung/Installation, Benutzerflüsse und nichtfunktionale Eigenschaften unter Windows 11 Pro x64.
**Dieser Plan ist das Arbeitsprogramm für Plan 1.** Plan 2 für die danach verbleibenden Black Spots wird nach dem ersten Erreichen der Plan-1-Sättigung neu geschrieben (Abschnitt 10); er wird nicht vorzeitig mit Plan 1 vermischt.

## 1. Ziel, Definition von 100 %, Exit-Kriterien

### 1.1 Ziel
Das Tool soll nicht nur viele Tests haben, sondern jede erreichbare Codezeile, jeden Zweig, jede Funktion, jeden RPC-Methodenvertrag, jede UI-Aktion, jede Datei-/Zustandsübergangsklasse und jeden Fehler-/Recovery-Fall nachweisbar ausführen und dabei Defekte tatsächlich finden. „100 %“ ist ein doppeltes Ziel:

1. **Strukturelle Abdeckung:** 100 % Statements/Linien, 100 % Branches und 100 % Funktionen/Methoden in jedem messbaren Produktbereich, mit nur ausdrücklich begründeten, eng begrenzten Ausnahmen.
2. **Funktionale Abdeckung:** 100 % der Anforderungen, RPC-Methoden, UI-Flows und Zustandsübergänge sind über mindestens einen reproduzierbaren Test mit eindeutigem Orakel abgedeckt; jede Fehlerklasse und jeder Wiederherstellungspfad wurde ausgeführt.

### 1.2 Harte Messgrenzen und Ausnahmepolitik
- Coverage ist **notwendig, aber nicht hinreichend**. Das Programm kombiniert Struktur-, Vertrags-, Zustands-, Grenzwert-, Eigenschafts-, Fuzz-, Mutations-, Fault-Injection-, Crash-, Konkurrenz-, E2E-, Installations-, Performance-, Sicherheits- und Barrierefreiheitsprüfungen.
- Ein Ausschluss ist nur zulässig, wenn er im Coverage-Ledger (`docs/QA_CAMPAIGN.md`) eine eigene ID, die konkrete Zeile/Datei, die Begründung (z. B. nicht erreichbare Plattform-/Crashbehandlung, toter Code mit geplantem Entfernen), den Prüfer und ein Ablaufdatum hat. Pauschales Ausschließen von Dateien oder Modulen ist verboten. Neue `# pragma: no cover`-Markierungen ohne Ledger-Eintrag sind ein QA-Defekt.
- `coverage.py`-Metriken für Python sind Statements, Branches und Funktionen. Node/V8-Metriken sind Zeilen, Branches, Funktionen. Renderer-Coverage zählt nur, wenn sie aus tatsächlich ausgeführten Renderer-Quellen stammt und per Source Map auf TS/TSX abgebildet ist; Coverage der Testdateien selbst zählt nicht.
- Kill-/Abbruchprozesse, die keine Coverage-Daten mehr schreiben können, werden zusätzlich durch deterministische In-Process-Fault-Injection an denselben Codepfaden gedrückt; die fehlende Exit-Datei eines gekillten Prozesses ist kein blinder Fleck.
- Nicht automatisierbare menschliche Gates (z. B. echter Hörtest G3, Lizenz-/Paketfreigabe P0a) bleiben als menschlich blockiert dokumentiert und werden nicht durch technische Tests ersetzt. Sie sind kein Anlass, technische Testziele zu senken.

### 1.3 Plan-1-Exit-Kriterien (erste Sättigung)
Plan 1 gilt erst als gesättigt, wenn **alle** Punkte gleichzeitig erfüllt sind:
1. Python-Coverage (Branch-Modus, inklusive Subprozess-Erfassung) erreicht die Ledger-Schwellen: 100 % Statements, 100 % Branches, 100 % Funktionen; jede Ausnahme ist begründet.
2. Node-Coverage der Main-/Preload-/Hilfsmodule und Scripts erreicht 100 % Lines/Branches/Functions nach denselben Regeln.
3. Renderer-Coverage ist über Source Maps gemessen und erreicht 100 % Statements/Lines, Branches und Funktionen für alle TS/TSX-Quellen; reine CSS-/visuelle Lücken sind für Plan 2 explizit inventarisiert.
4. Alle RPC-Methoden aus `engine/contracts/rpc.json` besitzen Positive-, ungültige-Parameter-, Fehler- und Dispatchtests; alle Vertragsschemata und Bridge-Whitelists sind abgedeckt.
5. Alle Flow-IDs F01–F32 (Abschnitt 6) sind mit wiederholbaren automatisierten Tests belegt und mindestens einmal auf der jeweils relevanten finalen Build-Art (Quelle und installiertes Paket) gelaufen.
6. Sämtliche neuen Tests, Fault-Injection- und Recovery-Szenarien sind im Plan-1-Testkatalog nachvollziehbar; es gibt keine ungeklärten Skips/XFAILs.
7. Zwei aufeinanderfolgende vollständige Plan-1-Durchläufe („saubere Zyklen“) auf demselben eingefrorenen Stand liefern Exit 0, identische erwartete Testzahlen, keine neuen Defekte, keine Coverage-Regression und keine offenen Plan-1-Lücken. Ein Lauf mit einem einzigen neuen Befund setzt den Zähler auf null.
8. Der Testkatalog ist gegen die Anforderungen/T-Kriterien abgeglichen; verbleibende menschliche Blocker sind ausdrücklich benannt.
9. Danach wird Plan 2 für die echten Black Spots (manuelle/visuelle/akustische/explorative/Umgebungs-/Langzeit-/Angriffsflächen) neu geschrieben. Plan 2 wird separat bis zu zwei aufeinanderfolgenden befundfreien Läufen ausgeführt.

## 2. Coverage-Werkzeuge, Konfiguration und Nachweise

### 2.1 Python (Engine-Paket)
- Werkzeug: `coverage.py` **7.18.0** (mit C-Extension), lokal aus `https://pypi.org/simple` in **`.local/qa/coverage-lib`** installiert; Installationsbefehl: `uv pip install --python .venv/Scripts/python.exe --target .local/qa/coverage-lib --no-deps coverage==7.18.0`. QA-Werkzeuge dürfen **nicht** in die Produkt-`.venv`, weil `scripts/package.py` sämtliche site-packages in das Paket kopiert.
- Kanonischer Lauf: [scripts/qa/run_python_coverage.py](../scripts/qa/run_python_coverage.py). Der Runner erzeugt eine **absolute** Coverage-Konfiguration für beide Quellwurzeln `engine/foley_engine` und `engine/foley_engine/lib`, kombiniert parallele Datendateien, erzeugt Report/JSON/HTML/Funktionstabelle und verifiziert, dass alle `.py`-Dateien im Report erscheinen. Grund: `lib` ist ein implizites Namespace-Paket ohne `__init__.py`; `coverage.py` scannt es bei modulbasierter Quelle nicht rekursiv, und relative Quellen lösen in Kindprozessen mit anderem cwd falsch auf. Die [`.coveragerc`](../.coveragerc) bleibt nur ein direkter Fallback für Läufe aus dem Repository-Root.
- Subprozess-Erfassung: [scripts/qa/coverage_site/sitecustomize.py](../scripts/qa/coverage_site/sitecustomize.py) ruft `coverage.process_startup()` nur bei gesetztem `COVERAGE_PROCESS_START`. Der Runner vererbt Hook und absolute Config über `PYTHONPATH` an Controller-, Batch- und Crash-Kindprozesse; so werden echte `python -m foley_engine`-/Worker-Pfade gemessen. `COVERAGE_FILE` zeigt absolut auf das Zyklusverzeichnis.
- Ein vollständiger Lauf: `.venv\Scripts\python.exe -B scripts\qa\run_python_coverage.py --label cycle-N --replace`; optional gezielt mit `--pytest-target <datei>`; der Runner führt die vollständige Python-Suite aus, wenn kein Ziel angegeben ist. Unter `docs/qa/cycle-N/` werden die kompakten Nachweise versioniert, die Rohdaten liegen unter `.local/qa/coverage/cycle-N/`.
- Rohdaten: `.local/qa/coverage/cycle-N/`; die zusammengeführte JSON-/Text-/HTML-Ausgabe wird pro Zyklus aufbewahrt. Coverage.py-JSON liefert Funktionen/Klassen bereits mit; die Auswertung erzeugt [scripts/qa/coverage_functions.py](../scripts/qa/coverage_functions.py) (Line-/Branch-/Funktionswerte und nicht ausgeführte Funktionen). Textliche Nachweise je Zyklus liegen unter `docs/qa/cycle-N/`.
- Skripte unter `scripts/` werden separat über ihre Aufrufpfade und, wo importierbar/ausführbar, mit Coverage oder gezielten Subprozess-Instrumentierungen gemessen; PowerShell-Pfade werden zusätzlich über reale Aufrufe und Fehlerfälle (Exit-Codes, Inhalte, Idempotenz) abgedeckt.

### 2.2 Node / Electron Main / Preload / Tests
- Werkzeug: integriertes Node-v22.23.4-Testcoverage (`node --experimental-test-module-mocks --test --experimental-test-coverage`; Modul-Mocks für den Electron-Import von `main/index.mjs`). Keine zusätzliche Bibliothek nötig.
- Zielmodule: `apps/desktop/main/bridge.mjs`, `main/index.mjs`, `main/lib/*.mjs`, `preload/index.cjs`, ggf. weitere importierte Desktop-Module. Die bestehenden Node-Tests und neue Modul-/Vertragstests müssen alle Exporte und Fehlerzweige treffen.
- Der integrierte Reporter listet **nur geladene Dateien**. Nicht importierte Module (z. B. `main/index.mjs` oder `preload/index.cjs`) gelten als ungemessen, nicht als abgedeckt; Testdateien zählen nicht zur Produktmetrik. Jede Modulzeile der Host-/Preload-/Hilfsmodule muss einzeln im Ledger erscheinen.
- Zusätzlich: Electron-Start-/IPC-Integration mit echten Preload-/Renderer-Grenzen, damit keine ungetesteten Electron-API-Zweige als „nur im Main getestet“ durchgehen.
- Zwischenstand 17.12.2026: 163 Node-Tests; **alle Produktmodule 100 % Lines/Branches/Functions**; 70 neue Tests; Node gesamt inkl. Test-Fixture 99,69 % Branches. Offen: Renderer-/Script-Coverage, Audio-Umgebung, E2E-Flow-Matrix.

### 2.3 Renderer (TS/TSX)
- Aktueller blinder Fleck: Es gibt keine automatisierten Renderer-Komponenten-/Hook-Tests und keine TSX-Coverage. UI wurde bisher über Electron-E2E und gezielte Playwright-Probes geprüft.
- Geplante Abdeckung: (a) Coverage-Build des Renderers mit Source Maps, (b) V8-JS-Coverage aus Electron-Playwright-Seiten über die DevTools-Protokoll-API, gemappt auf TS/TSX, (c) ergänzende Komponenten-/Hook-/Store-Tests mit einer lokalen offiziellen Testbibliothek, sobald als devDependency aus verifizierter Quelle installiert und im Ledger dokumentiert. Beide Messquellen werden zusammengeführt; die Abdeckung der Produktionsdateien zählt, nicht nur der Bundles.
- Jede Datei aus `apps/desktop/renderer` (27 TS/TSX-Dateien, rund 9.000 Zeilen) wird einzeln bilanziert. CSS ist von der Code-Coverage ausgenommen, aber vollständig in der visuellen/Black-Spot-Matrix zu prüfen.
- Stand 18.12.2026: **Renderer statisch (Babel/Istanbul, kanonisch, R141):** Hauptlauf 215 Schritte + Boot-/Provider-Lauf 4 Szenarien: **Statements 94,43 % (3049/3229), Lines 97,99 % (2733/2789), Branches 86,03 % (2260/2627), Functions 100,00 % (605/605)**. R141: Contenteditable-Fokus, Loop ohne aktive Quelle/Rate 0, Namenspräfix-Anwenden leer, Undo ohne Kandidaten-ID, NumberField leer. V8-Zwischenmessung R119 (sekundär): Lines 98,89 %, Branches 84,21 %, Functions 100 % (291/291). QA-07 dokumentiert die V8-Unterzählung (291 vs. 605 Funktionen). Statischer Lückenbericht: [renderer-istanbul-uncovered-r141.txt](qa/cycle-1/renderer-istanbul-uncovered-r141.txt) — 180 Statements (175 Zeilen mit >=1 Lücke; 56 Zeilen vollständig ungedeckt), 367 Branches. Standard-E2E blockiert am Audio-Fortschritt (B83 identisch, kein Page-Error). Details: [renderer-coverage.md](qa/cycle-1/renderer-coverage.md).

### 2.4 End-to-End-/Flow-Coverage
- Playwright-Electron mit Quell- und installiertem Build; `FOLEY_E2E_MULTI=1`-Mehrquellenmodus, installierter Lauf über `FOLEY_E2E_INSTALLED`, Skalenlauf über `FOLEY_LOAD_ID`.
- Jeder Flow-Test hat einen festen Selektoren-/Rollenvertrag, prüft Daten in der flachen Ablage/DB und im UI, erfasst Page-Errors, Konsole, Netzwerk-/IPC-Fehler und die tatsächlichen Exit-Codes. UI-Prüfungen dürfen nicht nur „Button sichtbar“ prüfen; sie brauchen Persistenz- und Negativorakel.
- Jede Runde erzeugt ein Flow-Abdeckungsprotokoll (welche Flow-ID, welcher Test, Exit, Build, Commit, Zeit, Link). Fehlende Flow-IDs sind ein Plan-1-Blocker, auch wenn die Code-Coverage 100 % zeigt.
- Bei knappem Projektvolume kann der Batch-Scheduler (Mindestreserve 2,5 GiB) Quellen in `queued` halten (`DISK_LOW`); für reproduzierbare E2E-Nachweise akzeptiert der Test-Harness optional `FOLEY_E2E_RUN_BASE=<Verzeichnis>` und legt Projekt/Artefakte auf einem Volume mit ausreichend Platz ab. Der Standard bleibt `REPO/.local`. Solche Läufe sind kein Produktfehler, wenn DB/Scheduler-Logs die Ressourcengrenze belegen.

### 2.5 Weitere Messinstrumente
- Mutationsprüfung (gezielte Mutanten in Engine-/Bridge-Kernlogik, mindestens: Vertauschung von Hashes/Vergleichen, Off-by-one in Bereichen/Seiten, übersprungene Validierungen, falsche Fehlercodes, entfernte Commit-/Rollback-Schritte).
- Eigenschafts- und Differenztests für reine Funktionen (Pfade, Manifeste, Zeit/PCM, Review-Zusammenfassungen, Sortierung, Sidecar-Namen, ZIP-Regeln, RPC-Schemata).
- Fault-Injection-/Crash-Matrix (Abschnitt 7) mit deterministischen Seeds und protokollierten Einfügepunkten.
- Vertrags-/Schemafuzzing gegen `rpc.json`, Bridge-Whitelists und Markdown-/Request-Parser.
- Statische Gates: `python -m compileall`, TypeScript `--noEmit`, `git diff --check`, JSON-/Schema-Validierung, reproduzierbare Build-/Inventar-Checks; später zusätzlich ein geeigneter dependency/security audit if a verified local tool is installed.
- Paket-/Installationsprüfung: jeder neue Lauf wird in ein neues Paketverzeichnis gebaut und in ein **neues** Testinstallationsziel installiert; r2 und frühere Builds bleiben unverändert. Alte Build-Freigaben oder E2E-Ergebnisse werden nie wiederverwendet.

## 3. Fehlerklassifikation, Triage und Nachweispflicht

### 3.1 Schweregrade
| Stufe | Bedeutung | Beispiele | Reaktion |
|---|---|---|---|
| S0 Blocker | Datenverlust, Sicherheitsgrenze verletzt, Release-/Gate-Fälschung, Start unmöglich | falscher Zielpfad gelöscht, Freigabe umgangen, Package-Hash gefälscht | sofort stoppen, Fix + Regression + vollständiger neuer Lauf |
| S1 Kritisch | Kernflow unbenutzbar, falsche persistierte Daten, Recovery verliert/überschreibt Nutzerbytes | Import/Export/Review liefert falschen Zustand | Fix im nächsten Lauf, Regression, Neubau |
| S2 Mittel | falsches Verhalten in Randfall/Teilpfad, fehlende Validierung, schlechter Fehlercode | UI-/Recovery-/Export-Randfall | Fix + Regression + gezielter Nachweis |
| S3 Niedrig | Kosmetik/UX/Irreführung ohne Daten-/Funktionsverlust | Meldung/Reihenfolge/Tastaturdetail | Fix oder dokumentierte Entscheidung |
| S4 Beobachtung | Verbesserung/Wartbarkeit/Testlücke ohne Fehlverhalten | fehlende Testabdeckung, Doku | Ticket/Ledger, kein Release-Blocker |

Jeder Befund erhält eine ID (fortlaufend ab B81 für die QA-Phase), Schweregrad, Bereich, Repro-Schritte, erwartet/tatsächlich, Exit-Code, Logpfad, Commit, Build, Umgebung, erste vermutete Ursache, Fix, Regressionstest und Retest-Ergebnis. Ein Befund gilt erst als geschlossen, wenn der Regressionstest auf dem finalen Stand besteht und der vollständige relevante Lauf wiederholt wurde.

### 3.2 Triage-Regeln
- Neue Fehler werden nicht „flake“ genannt, solange nicht dieselbe Ursache auf demselben Stand mit mehreren Wiederholungen belegt und ein nicht deterministischer Umwelteinfluss sauber ausgeschlossen ist. Flakes erhalten eine eigene Untersuchung und dürfen nicht stillschweigend wiederholt werden, bis sie grün sind.
- Ein Test, der einen bekannten Fehler nur markiert (skip/xfail), ist kein Fix. Bekannte Fehler dürfen nur mit dokumentierter Begründung und Ablaufdatum geparkt werden.
- Jede Codeänderung braucht mindestens einen Test, der ohne Fix rot und mit Fix grün ist; bei Bugfixes ist der Vorher-Lauf nachweislich zu archivieren.
- Coverage-Ausnahmen werden wie Codeänderungen geprüft und versioniert.

## 4. Teststrategien für „paranoide“ Abdeckung

1. **Äquivalenzklassen und Entscheidungstabellen** für jede Validierung, jeden Format-/Modus-/Ziel-/Aktionsparameter und jede UI-Sperre.
2. **Grenzwertanalyse** an allen Zahlen: 0/1/n, negative Werte, int32-/int64-/float-Grenzen, Frame-/Sample-Grenzen, Zeitstempel, Seitengrößen, Dateigrößen, Zeichenkettenlängen, Array-Grenzen, Pfadlängen, `MAX_PATH`/Long-Path-Grenzen.
3. **Zustandsübergangstests** für Projekt, Import, Batch/Worker, Kandidat/Review, Revision/Proposal, Export-Intent, Ledger/Baseline, Managed-Arbeit, Recovery und UI-Dialogzustände; unerlaubte Übergänge werden explizit versucht.
4. **Paarweise/Kombinationslisten** für unabhängige Parameter (Exportart × Modus × Zielzustand × Berechtigung × Dateityp; Importquelle × Duplikatfall × Namensfall; Reviewentscheidung × Filter × Selektion; Recovery-Zustand × Aktion × Konflikt).
5. **Property-based/differenzielle Tests** mit deterministischen Seeds für reine Logik: PCM-/Zeitkonvertierung, Cut-Bereiche, Namens-/Sidecar-Normalisierung, Pfad-/Manifest-Hashes, Review-Summen, ZIP-CRC/Doppelnamen, RPC-Schema-Validierung, Markdown-Mapping.
6. **Fuzzing** von JSON-RPC-Nachrichten (Struktur, Typen, Größen, Unicode, NaN/Infinity, Duplikate, fehlende Felder, unbekannte Methoden), Request-Dateien (Markdown/Parser-Grenzen), Dateinamen (Casefold, Unicode-Normalisierung, führende Punkte, reservierte Windows-Namen, ADB, Gerätepfade, sehr lange Pfade), ZIP-/Manifest-Inhalten und UI-Eingaben.
7. **Mutationsprüfung** der Kernentscheidungen; überlebende Mutanten werden als Testlücken behandelt. Für UI/TS: gezielte manuelle Mutanten in Store/API-Brücken.
8. **Fault-Injection** auf Dateisystem-, DB- und Prozessebene: Validierungsfehler, `EACCES`, `ENOENT`, `ENOSPC`, `EEXIST`, `EBUSY`, `EPERM`, `EINTR`, Lock-/Sharing-Verletzungen, Lese-/Schreibabbrüche, Disk-/Speichergrenzen, Zeitüberschreitung, Prozess-Kill an definierten Punkten, SQLite-Busy/Full, korrupte DB/Manifeste/JSONL.
9. **Crash-/Recovery-Matrix**: für jeden persistenten Schritt und jede sichtbare Dateioperation wird Kill vor/nach dem Schritt injiziert; danach werden alle erlaubten Recovery-Aktionen und unerlaubten Zustände geprüft. Kein automatisches Löschen fremder Dateien, keine falschen Erfolgsmeldungen.
10. **Konkurrenz/Parallelität**: Doppelklicks, zwei Fenster/Controller, gleichzeitige Mutationen auf Kandidat/Ziel/Batch, parallele Imports, Recovery parallel zum normalen Start, Locking/Serialize-Regeln, LESEN während Publikation, Prozess-Kill bei gehaltenem Lock.
11. **Idempotenz/Retry**: gleiche Mutation doppelt, abgelehnter Request wiederholt, Export/Recovery zweimal, Batch-Resume/Retry, abgebrochener Request, Wiederöffnen und Neustart; Zustands-/Dateibestand muss stabil bleiben.
12. **Sicherheit/Isolation**: Pfadausbruch (absolut, `..`, Symlink/Junction, Device-Namespace, UNC/8.3, gemischte Separatoren, Case-Kollisionen), Token-/Projektbindung, Werkzeug-Hashes, Whitelists, IPC-Argument-Whitelist, CSP/Preload-Isolation, XSS in Markdown/Requests/Dateinamen, ZIP-Slip, Zip-Bomben, CRC-Fehler, doppelte Casefold-Namen, Manifest-/Media-Tampering, SQL-Injection-Versuche, unsichere Deserialisierung, Log-/Error-Leakage.
13. **Datenintegrität**: Hashes an allen Grenzen, Sidecar-Paarung, keine halben Paare, atomare Manifeste, Transaktionen, Lösch-/Tombstone-Regeln, Provenience, Pfad-/ID-/Run-Bindung, unveränderliche Historie, kein stilles Überschreiben, Backup-/Rollback-Vollständigkeit.
14. **Installation/Paket**: neues Zielverzeichnis, Manifest-/Tool-Hashes, Positive-/Negativdoctor, Offline-/Nicht-Administrator-Pfad (soweit lokal möglich), beschädigte Pakete, fehlende Tools, falsche Bits, Paketgrenzen, Start Menü-/Explorer-/Pfad-spezifische Aufrufe, Update-/Downgrade-Szenario, keine stillen Schreibzugriffe auf r2.
15. **Performance/Stabilität**: 100/500-Video-Skalen, Speicher-/Handle-/CPU-Beobachtung, Responsivität, große Dateien/Zählungen, Import-/Export-Zeitbudgets, wiederholte Langläufe, Lock-/Log-Wachstum. Getrennt von Korrektheit bewertet.
16. **Barrierefreiheit/UX**: Tastaturbedienung aller Aktionen, Fokusreihenfolge/-falle, Escape-Schließen, Screenreader-Namen/Rollen (sinnvolle ARIA-Prüfungen), Kontrast, Zoom/DPI, reduzierte Bewegung (falls relevant), Fehlermeldungsverständlichkeit, Live-Regionen, Doppelklick-Schutz, Zustandsfeedback, Deaktivierungsgründe.
17. **Kompatibilität/Plattform**: Windows-Pfadkases, Unicode-Dateinamen, Laufwerks-/Netzwerkpfade (soweit lokal verfügbar), Zeitzonen/DST, Nicht-US-Zahlen-/Datumsformate, dpi, Prozess-/Dateilocks, lange Pfade, Umlaute, eingeschränkte Benutzerrechte.
18. **Exploratory/Black Spots (Plan 2)**: visuelle Layout-/Textüberläufe, echte akustische Prüfung, manuelle Langzeit-/Speicher-Analyse, ungewöhnliche Hardware-/Audioausgänge, sehr große reale Medien, ungetestete OS-/Sprachkombinationen, Nutzerfehler außerhalb der Automationspfade, Code außerhalb der Plattform.

## 5. Verbindliche Testumfangs-Inventare

### 5.1 Python-Engine (20 Hauptmodule + 19 lib-Untermodule; 10.959 Statements, 741 Funktionen laut Coverage-JSON)
| Modul | Verantwortung / besondere Risiken | Schwerpunkt der Tests |
|---|---|---|
| `__init__.py` | Paketkern/-version | Import, öffentliche Symbole, Fehlerfreier Start |
| `__main__.py` | CLI-Controller/stdio, Args, Exitcodes | Jeder Unterbefehl/Optionspfad, ungültige Args, JSONL-Framing, Broken Pipe, Timeout/Shutdown, Exit-Codes, Subprozess-Coverage |
| `batch.py` | Batch-Orchestrierung (Analyse→Proposals) | Anlegen/Status/Pause/Resume/Cancel/Retry/Recovery, Worker-Auswahl, Limits, Fortschritt, partielle Fehler, Leer-/Riesenfälle, Locking |
| `controller.py` | Lifecycle, Dispatch, Schema-/Auth-Prüfung | Jede RPC-Methode, Parameter/Schema/Auth, Projektgrenzen, Request-ID/Typen, Fehlerhülle, Reihenfolge, Shutdown/Neustart, unbekannte Methoden |
| `cuts.py` | Editor-Cut-/Proposal-Lebenszyklus | Frame-/Sample-Grenzen, Draft/Commit, Konflikte, Revisionsbindung, ungültige Bereiche, Undo-/Replace-Pfade, Provenance |
| `delivery.py` | Produkt-Export-Pipeline, Ordner/ZIP/RPC | Preview/Start/Verify/Recover, Modi Neu/Delta/Voll, Ziele, ZIP-Sicherheit, Staging, Konflikte, Autorisierung, Crashs, kein Zweiterfolg, Tools-Fehler |
| `export_managed.py` | Verwalteter Zielordner | Paar-/Manifest-/Backup-Regeln, Delta, Konflikte, Recovery ab jedem Publish-Schritt, Fremdbytes, fehlende/korrupte Manifeste, Auth-Snapshot, Legacy-Intents |
| `extras.py` | Settings/Keymap, Separator-Gate, Kalibrierstatus | Persistenz, ungültige Settings, Defaults, Keymap-Konflikte, Gates, Reset, Fremddaten |
| `ingest.py` | Import-Pipeline | Einzel-/Mehrfach-/Ordnerimport, Duplikate, Metadaten, Teilfehler, Umbenennung/Normalisierung, Cancel, Dateiformate, Subprozesse/Tools |
| `ledger.py` | Per-Target/Kind-Ledger, Journal | Transaktionen, Baselines, Pending-Intents, Idempotenz, Korruption, Migration, parallele Zugriffe, Rollback-/Recovery-Ledger |
| `library.py` | Katalog, Detail, Medien, Drafts | Projektwiedergabe, Suche/Sortierung/Paging, Kandidaten-/Revision-/Request-Auflösung, fehlende Artefakte, IDs, Filter |
| `loops.py` | Loop-Vorschlag und Crossfade | Grenzen, Überlappung, Zero-/Max-Länge, ungeeignete Medien, Renderfehler, Proposal-/Cut-Bindung |
| `manifest.py` | Manifest-Schema/Serialisierung/Verifikation | Schema-Validierung, unbekannte Felder, Unicode/Pfade, Hashes, fehlende/doppelte Einträge, ZIP-/Managed-Verifikation, Formatversionen |
| `recovery.py` | Recovery/Publish-Journal | Alle Phasen, Pending-Zustände, Crash-Kombinationen, Rollback-Fehler, Idempotenz, konkurrierende Recovery |
| `rendering.py` | DB-Adapter um Renderer/pure Helfer | Format-/PCM-/Cut-Konvertierung, Tool-Fehler, Cache/Temp, Fortschritt, Revisionsbindung, Exit-/Timeout-Pfade |
| `requests.py` | Request-/Mapping-/Namensdienst | Markdown-Varianten, unbekannte/doppelte Einträge, IDs, Mapping/Unmapping, Groß-/Kleinschreibung, Unicode, Namen, Sidecar-Kollisionen, Persistenz |
| `review.py` | Entscheidungen/Bulk/Undo | Einzel-/Bulk-Entscheidungen, Filter/Selektion, Undo-Grenzen, Warnbestätigung, Konflikte, Persistenz, gemischte Zustände |
| `scheduler.py` | Ressourcen-/Kapazitätsplanung | Worker-Zahlen, Speicher-/CPU-Grenzen, Prioritäten, leere/überlastete Queues, deterministische Reihenfolge, Fehlerpfade |
| `store.py` | SQLite-Projekt-Store | Schema/Migrationen, Transaktionen, Constraints, Korruption, WAL-Check, Backup, parallele Writer, Pfad-/Projektbindung, Recovery |
| `workers.py` | Worker-Prozess Batch-Analyse | Start/Argumente/Umgebung, Fortschrittsmeldungen, Fehlerabbruch, Timeout/Kill, Parent-Tod, Lock-Freigabe, Ergebnisvalidierung |

#### 5.1.1 lib-Untermodule (19 weitere zu messende Dateien)
| Modul | Verantwortung / besondere Risiken | Schwerpunkt der Tests |
|---|---|---|
| `lib/contracts.py` | Vertrags-/Schema-Helfer (Draft-Validator, Fehler-/Policyprüfung) | Jeder Schematyp, unbekannte/falsche Felder, Version-/Policybindung, fehlende Abhängigkeiten, Validator-Fehler |
| `lib/dsp.py` | PCM-/DSP-Bausteine | Grenzwerte, Clipping, Sample-Raten, Fenster, rundungs-/NaN-Fälle, deterministische Ausgabe |
| `lib/features.py` | Audio-/Medienfeature-Berechnung | Kurze/lange/stumme Signale, extreme Werte, numerische Stabilität, deterministische Seeds |
| `lib/features_validate.py` | Validierung von Feature-/Analyseergebnissen | Jede Invariante, fehlende/falsche Werte, NaN/Infinity, Schema-/Range-Fehler |
| `lib/media.py` | Medienprobe/-decode/-range | Jedes Format, Korruption, leere/teilweise Dateien, Tool-/Exitfehler, Range-Grenzen, Unicode-Pfade |
| `lib/provenance_p1.py` | Provenance-Daten/Rechenpfade (P1) | Vollständige Records, fehlende Felder, Hashes, Zeit/IDs, Alt-/Legacy-Pfade, Serialisierung |
| `lib/publication.py` | Publikationshelfer (Baseline nur 19 % Line) | Erreichbarkeit/Legacy-Status klären; jeder Aufruf- und Fehlerpfad, Ziel-/Backup-/Konfliktfälle, ggf. toten Code entfernen |
| `lib/render_media.py` | Render-Ausführung/Medienausgabe | Kommandogröße, Tool-Fehler/Timeout, Exitcodes, Ausgabeprüfung, Abbruch/Tempdateien, Formate |
| `lib/render_recipe.py` | Render-Rezept/Ableitung | Jede Rezeptvariante, ungültige Parameter, deterministische Hashes, Provenance-Verknüpfung |
| `lib/request_plan.py` | Request-Planungslogik | Leere/teilweise Requests, Reihenfolge, IDs, Mapping, Grenzen, Fehlerfälle |
| `lib/rpc.py` | RPC-Framing/-Transport | Zeilengrenzen, Unicode/JSON-Fehler, unvollständige Nachrichten, Reader-/Writer-Abbruch, Timeout, Broken Pipe |
| `lib/segment.py` | Segment-/Zeit-/Cut-Berechnung | Frame-/Sample-Konversion, Off-by-one, Überlappung, negative/riesige Bereiche, Format-/FPS-Grenzen |
| `lib/verify_members.py` | ZIP-/Member-Verifikation | Zip-Slip, Casefold-Duplikate, CRC, Bombenlimits, fremde Member, Symlink-/Pfadangriffe, unvollständige Zentralverzeichnisse |
| `lib/waveform.py` | Wellenformdaten | Leere/kleine/riesige Signale, Downsampling, numerische Grenzen, Determinismus |
| `lib/benchmark_calibration.py` | Deterministischer Kalibrierungs-/P10-Benchmark (1:1-Matching, Coverage-/Cluster-Kennzahlen; keine Freigabe) | Jede Match-/Toleranz-/Identitätsregel, Grenzwerte/Limits, ungültige Evidenz, `export_authorized=False`, Determinismus, keine erfundene Hörfreigabe |
| `lib/calibration.py` | Offline-G2-Evidenzauswertung (vertrauenswürdige Controller-Snapshots, keine Produktfreigabe/Auto-Labels) | Feld-/Hash-/Datums-/Limitvalidierung, leere/doppelte/inkonsistente Quellen, Ereignisse/Gruppen, deterministische Aggregate, Fail-closed-Fehler |
| `lib/calibration_sampling.py` | Deterministische Batch-Stichprobe und Gate, keine DB-Schreibzugriffe | Prozent-/Minimumsgrenzen, Kandidatenobergrenze, Normalisierung gegen UI-Reihenfolge, Gruppierung, Fail-closed bei ungültigen Zertifikaten/Scopes |
| `lib/policy.py` | Export-/Policy-Primitive (`can_export`, `wilson_lower`) | Alle Freigabe-Gates, Warnungs-Anerkennung, Auto-Export-Gates, ungültige Evidenz, numerische Grenzen |
| `lib/source_copy.py` | Referenz-Source-Snapshot (Dateiidentität, Ancestorprüfung, Staging/Journal; derzeit kein Produkt-Importeur) | Erreichbarkeit klären; Identitäts-/Reparse-/Symlink-Regeln, Platz-/Staging-/Commit-/Abbruchpfade, keine Zielüberschreibung, Cleanup |

### 5.2 Controller-Vertrag und Desktop-Grenze
- **Vertragsgesteuert:** Jede Methode aus `engine/contracts/rpc.json` erhält Tests für gültige Parameter, fehlende/falsche Typen, unbekannte Felder, Größen-/Formatgrenzen (sofern relevant), Projekt-/Tokenbindung, Dispatch, Ergebnis, jeden fachlichen Fehlercode und Fehlerhülle. Die Liste wird automatisch aus dem Vertrag generiert und im Ledger als Abdeckungstabelle geführt; neue Methoden sind sofort Plan-1-Lücken.
- **Bridge/Main:** `apps/desktop/main/bridge.mjs`, `main/index.mjs`, `main/lib/{import_windows,keymap,media_adapter,media_registry,player,range,request_ast,rpc_client}.mjs`, `preload/index.cjs`. Tests für jeden Export, jede IPC-Methode, Fenster-/Dialogpfade, Token-Lebensdauer/-Widerruf, Whitelist-Umgehungsversuche, Pfadvalidierung, Umgebungs-/Tool-Start, Fehlerfortpflanzung, Datei-/Medien-Range, Request-AST, RPC-Client-Neustart, Renderer-Isolation.
- **Renderer:** 27 TS/TSX-Dateien. Jede Komponente/jeder Hook/jeder Store-Pfad wird in die Coverage-Matrix aufgenommen: `src.tsx`, `state/*` (API, Provider, Store, State, Escape), `player/useMediaPlayer.ts`, Komponenten (Busy, Field, Format, Icon, Logo, Toasts, Wave) und Views (ActionRail, AppHeader, AppView, BatchPanel, CenterView, ExportDialog, FormatControls, ImportPanel, LoopPanel, RequestsPanel, RevisionTools, RightRail, SplashView). Tests decken Props-/Zustandsvarianten, Fehler-/Lade-/Leerzustände, verzögerte Antworten, Race-Guards, Fokus/Tastatur, Barrierefreiheit, alle UI-Texte/Selektoren und Zustands-Renderer ab.
- **Skripte:** `scripts/package.py`, `inventory.py`, `license-audit.ps1`, `toolchain.py`, `local-tools.mjs`, `bootstrap.ps1`, `build.ps1`, `dev.ps1`, `doctor.ps1`, `package-install.ps1`, `test.ps1`, `benchmark.ps1`, `load_video.py`, `video_fixtures.py`, `win_metrics.py`, `test_toolchain.py`, `test_win_metrics.py`. Tests für Erfolgs-/Fehler-/Abbruchpfade, Argumentkombinationen, Hash-/Exit-Verträge, idempotente Installation und keine Seiteneffekte auf fremde Installationen.

### 5.3 Ausgeschlossene/nicht anwendbare Teile (nur nach Ledger)
- Echte akustische Hörprüfung, Geschmacks-/Mischurteile, rechtliche Lizenzfreigabe und kommerzielle Paketfreigabe sind nicht automatisierbar. Sie werden als menschliche Blocker geführt; die Code-/Flow-Abdeckung darf dadurch nicht schöngerechnet werden.
- Reine Plattformzweige, die auf Windows 11 Pro x64 nachweislich unerreichbar sind (z. B. POSIX-only), können nur mit Begründung und Ablaufdatum ausgenommen werden. Besser ist ein plattformneutraler Test mit Mock plus expliziter Plattformdokumentation.
- CSS-Text-/Layoutdetails sind nicht Teil der JS-Coverage, aber vollständig in der visuellen Matrix und Plan 2.

## 6. Vollständige Flow-/E2E-Matrix (F01–F32)

Jeder Flow erhält mindestens einen automatisierten Test mit Vorbedingung, Schritten, Datenorakel, Negativ-/Abbruchpfad, Persistenzprüfung und E2E-/UI-Nachweis; sofern relevant zusätzlich installierter Build. Die Kennungen werden im QA-Ledger mit Testnamen abgeglichen.

| ID | Flow | Muss-Pfade / Grenzfälle |
|---|---|---|
| F01 | Projekt-Lifecycle | Anlegen, Öffnen, Schließen, Wiederöffnen, ungültiger/fehlender Pfad, bereits offen, anderes Projekt, Fehler beim Schließen, Datenpersistenz |
| F02 | Import einzeln | Alle unterstützten Formate, Formate mit/ohne Audio, stumme/extrem kurze/lange Medien, fehlerhafte Dateien, Duplikat, Umbenennung, Teilfehler, Cancel |
| F03 | Import mehrfach/Ordner | Viele Dateien, verschachtelte Ordner, gleiche Basen, Case-Kollisionen, leere Ordner, Fremddateien, Symlink/Junction, Duplikate, Re-Import, Fortschritt |
| F04 | Bibliothek/Kandidaten | Suche, Filter, Sortierung, Paging, leere/korrupte Medien, Detailöffnung, fehlende Dateien, Mehrfachaktionen, Aktualisierung nach Import/Export |
| F05 | Revisionen/Proposals | Vorschlagen, annehmen/ablehnen, Überschreiben/Verwerfen, Konflikte, veraltete Revision, Zwei-Fenster/Retry, Undo, Persistenz, Editor-Cut-Blöcke |
| F06 | Review einzeln/Bulk | Akzeptieren/Ablehnen/Zurückstellen, Warnbestätigung, Filter+Selektion, „Alle gefilterten“, 201er-Mengen, Undo, Teilfehler, Persistenz |
| F07 | Requests/Markdown/Mapping | Gültige/fragmentierte/fehlerhafte Requests, unbekannte/doppelte Referenzen, IDs, manuelles Mapping, Mapping aufheben, Import, Export/Report |
| F08 | Namensgebung | Kandidaten-/Asset-Namen, Unicode, Leerzeichen, Sidecars, Kollisionen, Wiederholung, manuelle Namen, gesperrte Namen, Verzeichniswechsel |
| F09 | Editor/Cuts | Start/Ende, Frame-/Sample-Grenzen, Überlappung, 0-Länge, Reihenfolge, Undo/Redo (soweit vorhanden), Commit, Konflikt, Player-Sync |
| F10 | Loop-Modus | Vorschlag, Vorschau, Crossfade, Grenzen, Abbruch, ungeeignete Länge, Übernahme, Fehlerpfade, Persistenz |
| F11 | Batch | Anlegen, Worker-/Queue-Verhalten, Pause/Resume, Cancel, Retry, Teilfehler, Projektwechsel, Neustart, Recovery, Lock-Konflikte |
| F12 | Export-Vorschau | Neu/Delta/Voll, Ordner/ZIP, verwaltet/flach, Namen, Warnungen, blockierte Kandidaten, Ziel-/Berechtigungsprüfung, veraltete Freigabe, 0 akzeptierte |
| F13 | Export-Start/Erfolg | Jeder Modus, Ziele, Teil-/Mehrfachdateien, Manifest/Verify, Ledger, Kollisionen, externe Dateiänderung, Toolfehler, Disk-/Rechtefehler, Zeitbudget |
| F14 | Export-Recovery | Pending prepared/prepared-Staging/publishing/rolling_back; Finish/Rollback/Verwerfen; fehlende/korrupte/fremde Dateien/Manifeste; Backup fehlt; Authorization stale; Ziel extern verändert |
| F15 | Export-Verifikation/ZIP | CRC, doppelte Casefold-Namen, Zip-Slip, Bombenlimits, fremde Members, fehlende Dateien, Manifest-Schema, Hash-/Größenfehler, Range-/Teilbytes |
| F16 | Managed Target | Bestehende Paare, Delta, Änderungen, Namen, Fremddateien, unveränderte Baseline, fehlende Baseline, Manifest-Historie/-Backup, Publish-Crashs, Recovery |
| F17 | Player/Medien | Abspielen/Pause/Stop, Ende, Quell-/Variantenwechsel, Löschen/Entfernen, Formate, fehlende/korrupte Dateien, Audioausgang fehlt, Dauer/Position, mehrfache Play-Aufrufe |
| F18 | Einstellungen/Keymap | Speichern/Laden, Defaults, ungültige Werte, Konflikt bei Kürzeln, Tastatur-/Schleifen-/Separator-Gates, Neustartpersistenz, Reset |
| F19 | Tastatur/Fokus/Dialoge | Jede Tastenkombination, Eingabefelder, Escape, Tab-Falle, Modal-/Busy-Zustände, Fokus nach Schließen, Versehen/Double-Tap, Barrierefreiheitsnamen |
| F20 | Fehler-/Busy-Zustände | Ladeindikatoren, deaktivierte Aktionen mit Begründung, Fehlermeldungen, Retry, Timeout, verlorene IPC-/Controller-Verbindung, Neustart nach Absturz |
| F21 | Schließen/Neustart | Fenster schließen während Busy/Export/Batch/Import, Wiedereröffnen, Pending-Recovery, keine halben Dateien, keine verlorenen Einstellungen, Doppelstart |
| F22 | Parallelität/Races | Zwei Fenster/Controller, widersprüchliche Mutationen, gleiche Kandidaten/Ziele, Doppelklick, verspätete Antworten, parallele Imports/Exports, Lock-Freigabe nach Kill |
| F23 | Paket/Installation | Neues Paket bauen, Manifest prüfen, neues Ziel installieren, Start, Doctor positiv/negativ, fehlende/falsche Tools, beschädigtes Paket, keine Schreibzugriffe auf r2 |
| F24 | Große Daten/Performance | 100/500 Quellen, 201 Exportvarianten, große Warteschlangen, viele UI-Zeilen, Paging/Filter, Speicher/Handles, nutzbare Antwortzeiten, keine stillen Grenzreduktionen |
| F25 | Datenintegrität | Hashes/Paare/Sidecars/IDs an jeder Grenze, Transaktionen, keine halben Zustände, Wiederverwendung von Fremdbytes, Backup-Vollständigkeit, Ziel-/Projektbindung |
| F26 | Sicherheit/Isolation | Path Traversal, Symlink/Junction/UNC/8.3, ZIP-Slip/-Bombe, Manifest-Fälschung, Tool-/Hash-Manipulation, RPC-/Bridge-Whitelist, Schema-Fuzz, IPC-Origin, XSS/Markdown, Informationsleck |
| F27 | externe Dateisysteme | Berechtigungen, Read-only, Locks, Datei während Betrieb geändert/gelöscht, Wechseldatenträger, auf externem Pfad geöffneter Export, Ziel extern befüllt |
| F28 | Recovery nach Prozess-Kill | Kill an jedem Journal-/Publish-/Import-/Review-/Batch-Schritt, Neustart, alle zulässigen Aktionen, keine automatische Fremdlöschung, korrekter Pending-/Terminal-Status |
| F29 | Tool-/CLI-Fehler | Fehlende/falsche ffmpeg/ffprobe/SQLite-Versionen, kaputte Pfade, unerwartete Tool-Ausgaben, Timeout, Exit-Code, keine Freigabe bei ungeprüften Tools |
| F30 | Installation/Umgebung | Leer-/Langpfad, Leerzeichen/Unicode im Pfad, eingeschränkte Rechte, Offline, parallele Starts, alte Daten, Upgrade/Downgrade, Deinstallation/Restspuren (soweit implementiert) |
| F31 | Recovery-/Fixture-Wiederholbarkeit | Testläufe erzeugen reproduzierbare Daten, räumen sicher auf, verändern weder r2 noch andere Projekt-/Zielordner, starten aus sauberem Zustand neu |
| F32 | Regression/Negativpfade | Jeder historisch behobene Fehler B01–B80+ besitzt einen Regressionstest; jeder T-/Akzeptanzfall hat Positiv- und Negativbeleg oder dokumentierten Blocker |

## 7. Daten- und Zustandsmatrizen (Muss kombiniert werden)

### 7.1 Import/Medien
- Dateitypen: alle unterstützten Video-/Audio-Container/Codecs; Formate ohne Audio, korrupt, leer, nur Audio, langer/stummer Track, variable Bildrate, 8K/kleine Auflösung, Bitraten-/Sampleraten-Grenzen.
- Quellen: Einzeldatei, mehrere, Ordner, verschachtelt, Symlink/Junction, Read-only, UNC/Netzwerk (lokal verfügbar), lange Pfade, Unicode/Case-Kollision, gleichnamige Dateien, Datei ändert sich während Import.
- Mengen: 0, 1, 2, 10, 100, 500+, 100-Seiten-Grenzen, große Dateizahl, Speicher-/Handle-Grenzen.

### 7.2 Review/Revision/Requests
- Kandidaten mit/ohne Warnung, abgelehnt/akzeptiert/zurückgestellt/offen, einzeln/Bulk, Filter aktiv/inaktiv, Auswahl über Seiten, Undo teilweise/komplett.
- Revisionen: aktueller Status, veraltet, Konflikt, Vorschlag angenommen/abgelehnt/verworfen, Cut gebunden, gleichzeitige Änderung, fehlende Medien.
- Requests: leere/teilweise/überlange Requests, vorhandene und unbekannte IDs, Duplikate, Unicode, Mapping vorhanden/aufgehoben, Markdown-Syntaxfehler, Einfügen nachträglich.

### 7.3 Export/Recovery
- Exportart × Modus × Zieltyp × Zielzustand × Autorisierung × Toolstatus × Dateisystemfehler × Recovery-Zeitpunkt. 
- Zielfälle: leer, bestehendes fremdes Paar, bestehendes eigenes Paar, nur Audio/nur Sidecar, falscher Hash, Manifest fehlt/korrupt/fremd, altes Backup fehlt, Staging unvollständig, voll veröffentlicht, Ziel auf anderem Laufwerk/Netzwerk.
- Recovery: Zustand prepared/publishing/rolling_back, Aktion Finish/Rollback/Verwerfen/Status, Wiederholung derselben Aktion, Aktion nach Teil-Erfolg, Aktion in falschem Zustand, Aktion mit veralteter Freigabe, Prozess-Kill zwischen jeder Dateioperation.
- Auth-/Kandidatenfälle: Änderung zwischen Preview und Start, zwischen Start und Recovery, gelöschter/neu angelegter Kandidat, geänderte Bytes, geänderte Namen, Ziel-/Tokenwechsel.
- Manifest-/Verify-Fälle: Schemafehler, unbekannte Felder, doppelte IDs/Pfade, Hash-/Größenabweichung, Header-/Range-Fehler, Unicode, Casefold, ZIP-Encryption, CRC, Bomben, Zip-Slip, Fremdmember.

### 7.4 Persistenz/Konkurrenz
- SQLite: leere DB, Migration, halb migriert, korrupt, Read-only, Lock/Busy, Disk full, WAL/SHM-Zustand, gleichzeitige Writer, Backup/Restore, Prozess-Kill mitten in Transaktion.
- Dateisystem/Konkurrenz: gleicher Kandidat doppelt entschieden, Export/Recovery parallel, Ziel gleichzeitig extern/extern durch zweites Fenster geändert, Batch/Retry doppelt, Fenster während Busy geschlossen.
- Wiederholbarkeit: jede Mutation mit derselben ID/demselben Token doppelt (sofern Idempotenz zugesichert), Retry nach Timeout, Neustart zwischen Request und Antwort, verlorene Antwort.

## 8. Testdaten, Fixtures und Reproduzierbarkeit
- Ausschließlich generierte, nicht-musikalische Testmedien (Farben/Töne, FFmpeg-Synthese) und synthetische kleine Dateien für Grenzfälle; keine fremden urheberrechtlichen Inhalte.
- Jeder Test erzeugt eigene temporäre Projekt-/Arbeits-/Zielordner unter kontrollierten Wurzeln, protokolliert Seeds/Pfade und räumt nur seine eigenen Artefakte ab. Keine Tests schreiben in r2, in frühere Installs oder in fremde Nutzerordner.
- Testdaten-Generatoren werden versioniert/beschrieben; deterministische Seeds für Fuzzing. Grenzwert-Fixtures (lange Pfade, Unicode, Symlinks/Junctions, ZIPs) werden programmatisch erzeugt und im Ledger als solche gekennzeichnet.
- Fixtures dürfen nicht von vorherigen Testläufen abhängen; Wiederholung auf leerem `.local`-Unterordner muss dasselbe Ergebnis liefern (Fresh-Environment-Nachweis pro Plan-1-Zyklus).
- E2E-/Installationsläufe verwenden isolierte Kopien und eindeutige Testprojekt-IDs. Ein Lauf darf keine fremden Dateien ändern; vor/nach dem Lauf wird ein Ist-Snapshot verglichen.

## 9. Ausführungszyklus, Rollen und Nachweise

### 9.1 Zyklusdefinition
- **Cycle 0 (Baseline):** werkzeuge einrichten, vollständige vorhandene Suiten laufen lassen, Coverage messen, keine Produktänderung. Ergebnis dient als Ausgangspunkt und wird nicht als Freigabe gewertet.
- **Plan-1-Zyklus N:** Stand einfrieren → Plan-1-Restliste bestimmen → fehlende Tests/Instrumentierung ergänzen → gefundene Defekte reproduzieren und fixen → betroffene Tests, vollständige Python-Suite, Node-Suite, Electron-E2E, Coverage, Paket/Installation (wenn Produktcode geändert) und Doctor/Verify ausführen → Bug-/Coverage-Ledger aktualisieren → Zyklusabschluss.
- Jeder Zyklus beginnt mit dem letzten Ledger und endet mit einer konkreten Restliste/Next Action. Unerledigtes wird nicht als erledigt markiert.
- Nach jeder Produktänderung werden alte Testergebnisse/Builds verworfen und neu erhoben; keine Wiederverwendung früherer Freigaben. Kein Push; alle Commits bleiben lokal.

### 9.2 Pflichtkommandos (Kurzreferenz)
```powershell
# Python-Branch-Coverage (vollständige Suite, alle 39 Quelldateien, Subprozesse)
.venv\Scripts\python.exe -B scripts\qa\run_python_coverage.py --label cycle-N --replace
# Gezielter Lauf, z. B. für einen Modul-/Vertragsbereich
.venv\Scripts\python.exe -B scripts\qa\run_python_coverage.py --label probe --replace --pytest-target engine/tests/test_export.py
# Node-Coverage
node --test --experimental-test-coverage apps/desktop/tests/*.test.mjs
# E2E (getrennt, nicht parallel zur vollen Python-Suite)
$env:FOLEY_E2E_MULTI = '1'; node apps/desktop/tests/product.e2e.mjs
```
- Der Runner prüft nach jedem Lauf, dass alle Paketdateien im Report erscheinen; bei fehlenden Dateien endet er mit Exit 1. Die direkte Verwendung von `.coveragerc` ist nur für einfache Einzelprozessläufe gedacht, nicht als vollständiger Nachweis.
- Vollständige E2E-/Installationsbefehle stehen in [QA.md](QA.md); für jeden finalen Produktstand gilt die dort beschriebene neue Ziel-/Installationskette. Bei Coverage-Läufen dürfen keine normalen `.coverage`-Dateien im Projektwurzelverzeichnis verbleiben.

### 9.3 Nachweisablage und Pflichtfelder
- Pro Zyklus: `.local/qa/coverage/cycle-N/` (Rohdaten, kombinierte Daten, Text-/JSON-/HTML-Report, pytest-Log, Node-Log).
- Bug-ledger und Coverage-Fortschritt: [QA_CAMPAIGN.md](QA_CAMPAIGN.md) mit Commit, Build, Datum, Branch, Statement-/Branch-/Function-Zahlen je Modul, Flow-Abdeckung, neuen/geschlossenen Defekten, offenen Blockerpunkten, Testzahlen und Exit-Codes.
- Jeder Plan-1-Lauf erhält eine eindeutige Run-ID und einen Commit-Hash; unversionierte lokale Zwischenstände werden nicht als Nachweis geführt.
- Die Akzeptanz-/T-Matrix wird aus `docs/acceptance.json` und den Testberichten abgeglichen; ein T-ID-Status ohne verlinkten Beleg bleibt `not_run`/`blocked`.

## 10. Übergang zu Plan 2 (Black Spots)

Plan 2 wird **erst nach** der ersten Plan-1-Sättigung neu geschrieben. Er muss die dann noch nicht oder nur strukturell abgedeckten Bereiche gezielt angreifen, mindestens:
- visuelle Layout-, Text-, Überlauf-, Zoom-/DPI-/Theme-/Kontrast- und Fokusdarstellung;
- echte akustische Prüfung/Wiedergabe (soweit nicht menschlich blockiert), Audioausgänge/Gerätewechsel;
- manuelle explorative Bedienung abseits der Automationspfade, unerwartete Nutzerfolgen, lange Bediensitzungen, Fehlerkommunikation;
- reale/heterogene Mediendateien und ungewöhnliche Container-/Codec-Kombinationen;
- länger laufende Soak-/Ressourcen-/Speicher-/Handle-Tests, parallele Nutzung, Neustart-/Upgrade-Szenarien über mehrere Zyklen;
- Sicherheitsangriffe und Missbrauchsszenarien jenseits der weißen Pfadtests, inklusive nativer/Windows-spezifischer Angriffsflächen;
- Umgebungs-/Hardware-/Netzwerkpfade, nicht getestete Sprach-/Locale-/Zeitzonenkombinationen, Berechtigungs-/Offline-/Clean-Machine-Szenarien;
- Code außerhalb der Plan-1-Scope-Metrik (z. B. dynamisch generierte Bundles, native/third-party-Tools) und alle begründeten Coverage-Ausnahmen.
Plan 2 hat eigene Black-Spot-IDs, eigene Oracles (inklusive subjektiver/manueller Protokolle), eigene Exit-Kriterien und denselben Zwei-Läufe-ohne-Befund-Standard. Plan 1 und Plan 2 werden nicht vermischt; ihre Läufe sind getrennt zu protokollieren.

## 11. Aktueller Stand (Cycle 0 korrigiert; Cycle 1 läuft; Stand 2026-12-17)
- Ausgangsstand: Commit `e8f97fd…`, Produktlaufzeit `6309dad…`, Paket `20261216-214157`. In Cycle 0 wurde **kein Produktcode** geändert; der Produktstand und das Paket bleiben unverändert. Cycle-1-Quellstand: Laufzeit-Commit `af8de03…` (B81-Fix), `c1a18f1…` (B82-Request-Parser-Fix), `f116363…` (Library-Cleanup), `faa6232…` (B83-Editor-Commit-Replay-Fix), `cea201f…` (Segment-Cleanup), `e8276e4…` (DSP-Cleanup), `b8c0235…` (Export-Managed-Cleanup), `64a1f37…` (Delivery-Cleanup), `8f15e47…` (Ingest-Cleanup), `67e3e0b…` (Media-Cleanup), `5e2e02e…` (Review-Cleanup), `68fffa1…` (Loops-Cleanup), `59dba6a…` (Store-/Verify-Members-Cleanup), `4002b9a…` (Exklusions-Audit), `b52c946…` (Node-Bridge-/Library-Coverage), `0d17b5c…` (Preload-Coverage), `94abe71…` (Main-Index-Coverage), `5d20c3f…` (Node-Branch-Edge-Tests), `5665b03…` (Media-Registry-Edge-Tests), `ae0c8bd…` (RPC-Mock-Child-/Adapter-Branches), `6f84049…` (Media-Registry-Limit-/Revoke-Tests), `e131947…` (Media-Registry-100-%-Branch), `2a4913f…` (Bridge-Validierungs-/Media-Lifecycle-Tests), `7652fa0…` (Renderer-Coverage-Messpipeline), `935c7af…` (Node-Funktions-100-%-Runde), `dafc41e…` (Main-Vertragshelfer-Tests), `bd45e58…` (Main-/Bridge-Branch-Ausbau), `4605ae1…` (Bridge-Lifecycle-/Media-Fehlerpfade), `4e7f5f8…` (Bridge-Sanitize-Mock-Tests), `d153102…` (Bridge-100-%-Branch-Runde), `a83cb8d…` (Node-100-%-Runde), `516aa8d…` (Renderer-Voll-Coverage-Runde), `0ff67bc…` (Format-Panel-Coverage-Runde), `ffa488d…` (Exportdialog-Coverage-Runde), `ff45655…` (Wave-/Transport-Runde mit B84), `f22cae8…` (RightRail-Filter/Bulk/Undo-Runde), `407256a…` (BatchPanel-Zusatzrunde), `a542096…` (RequestsPanel-Zusatzrunde), `c075ad7…` (RevisionTools-Zusatzrunde), `85418af…` (ImportPanel-Zusatzrunde), `263aba2…` (Recovery-/Projekt-Schließen-Runde), `8b0ae12…` (CenterView-/Media-Event-Runde), `cbffaa9…` (Wave-/RightRail-/Vorschlags-Feinschliff), `c1920c4…` (Batch-Pause/Resume-/Vorschlags-Verwerfen-Runde), `2b89da4…` (Projekt-Wiederöffnen-/Loop-Fehlerpfad-Runde), `78920bf…` (Batch-Summary-/Retry-/Abschlussstapel-Runde), `02a9b01…` (Import-/Revision-Fehlerpfad-Runde), `1f35871…` (Frisches-Projekt-/Naming-Lock-Runde), `6d3e56f…` (Renderer-Functions-100-%-Runde), `396a8db…` (Fehler-Sweep-/Lückenbericht-Runde), `218b428…` (Splash-/Import-/Batch-Fehlerfall-Runde), `5207cc7…` (RightRail-/Batch-Fehlerfall-Runde), `7aa3d84…` (Export-UX-/Preview-Fehlerfall-Runde), `354b916…` (Import-Edge-Fall-Runde), `4beb1be…` (Player-/Keyboard-/Store-Fehlerfall-Runde), `a8392fa…` (RevisionTools-Fehlerfall-Runde), `6369c96…` (Player-/Keyboard-Fehlerfall-Runde), `79a7c20…` (Batch-Status-/Item-Mock-Runde), `8cc7ca9…` (Request-/Export-Recovery-Runde), `be3b322…` (RightRail-/Loop-Guard-Runde), `93b36f3…` (Request-Assign-/Revision-Response-Runde), `436d8a0…` (Whitebox-Guard-Runde), `4403353…` (B85-/Dead-Code-Runde), `9519224…` (Boot-Coverage-Runde), `0a417be…` (Import-/Export-Dialogfehler-Runde), `471f61d…` (RightRail-/Managed-Export-Guard-Runde), `de1ed22…` (RightRail-Undo-/Export-Startfehler-Runde), `b68ac86…` (Format-/Batch-/Store-Cleanup-Runde), `7f2f4df…` (Echt-Drop-/Offset-Korrektur-Runde), `b06fb18…` (Loop-Warnungs-/Filterhinweis-Runde), `310819f…` (Pfeiltasten-/Batch-Poll-Runde), `050d1e7…` (Batch-Limit-/Timeout-Runde), `0d33391…` (Store-Replace-/Revision-Listen-Runde), `9af6ba9…` (Lokal-only-/Kandidatenfehler-/Quelle-hören-Runde), `f3f64a6…` (44,1-kHz-/Loop-Runde), `1c704a8…` (Frames-0-Peaks-Runde), `86c30c5…` (Export-Überlimit-Runde), `e326124…` (Paging-Offset-/warnungsfreie-Runde), `f759f1e…` (Bulk-Mehrchunk-Runde), `2af8ee9…` (Wave-Pointer-Runde), `3f57373…` (Batch-Unmount-Cleanup-Runde), `a41aa4c…` (Follow-Playhead-Runde), `f8554c1…` (Statische-Istanbul-/QA-07-Runde), `9a1afe3…` (Revision-Malformed-Runde), `4d82b21…` (Batch-Summary-/Backdrop-Runde), `0982f26…` (Loop-Präfix-/Backdrop-/Tastaturguard-Runde), `b3927a0…` (Repeat-/Export-Abbruch-/Format-Grenzen-/Whitebox-Runde), `8d95baf…` (Unmount-Race-Runde), `ed1f0cf…` (Batch-Listen-Unmount-Race-Runde), `5e3bdf4…` (Store-Peaks-Unmount-Race-Runde), `5a7c381…` (Revision-Draft-/Save-Unmount-Race-Runde), `5212309…` (Revision-Reset-Unmount-Race-Runde), `65446ea…` (Revision-Busy-Close-Guard-Runde), `f5a161f…` (Import-Fehler-/Größen-/Draft-Reopen-/Accept-Guard-Runde), `1c425f0…` (Wave-Clamp-/Zoom-Pfeil-/Ordnerabbruch-Runde), `cab3a73…` (Import-Busy-/Render-ohne-Auswahl-Runde), `5cc958b…` (Escape-/Import-Start-Busy-Runde), `882baa3…` (Kein-Aktiv-Item-/Loop-Busy-Close-/Warnungs-Uncheck-Runde), `1bd6f8f…` (Leertaste-ohne-Quelle-/Requests-Close-Busy-Runde), `b3247bb…` (Batch-ID-Mismatch-/Auftrag-ohne-Vorschau-Runde) und `06796f5…` (Ungültige-Peaks-/Unbekanntes-Assignment-Runde) und `0d95194…` (SVG-Fokus-/Render-Präfix-Basisname-/Warnungs-Overflow-Runde) und `a55ff5b…` (Format-Edge-Cases-/Row-Accept-Runde) und `87dffcc…` (Contenteditable-/Loop-Rate-0-/Naming-Guard-/Undo-ohne-ID-Runde); aktueller sauberer QA-Build `D:\Projects\FoleyCutter\foley-sound-studio\out\Studio-Windows-x64-20261217-063231` (SHA-256 `91415816…`), installiert unter `D:\Projects\FoleyCutter\Studio-Test-20261217-063231`, mit Replaycheck/E2E/Doctor/Verify belegt; der B82-Build `20261217-050111` bleibt erhalten. Die früheren C:-QA-Bestände (B81 und erster B82-Lauf) wurden am 17.12.2026 auf Nutzeranweisung entfernt; der B81-Fix ist im B82-Paket enthalten. Die Produkt-Release-Dokumente (`STATUS/QA/RELEASE/acceptance`) wurden für diesen QA-Build nicht neu ausgestellt; keine Freigabe, kein Push.
- **Korrigierte Python-Baseline (coverage.py 7.18.0, Branch, Subprozesserfassung):** **39 Dateien**, 10.959 Statements, 7.645 ausgeführt = **69,76 % Line**; 2.628/4.654 Branches = **56,47 % Branch**; **609/741 Funktionen = 82,19 %**; Klassen 10/15; kombinierte Coverage 65,80 %; 3.314 fehlende Statements, 2.026 fehlende Branch-Ziele, 132 nicht ausgeführte Funktionen; 54 bestehende `excluded_lines`. 260 Tests bestanden, 4 übersprungen; 19 Prozess-Datendateien kombiniert.
  - **Messkorrektur:** Die erste Baseline meldete nur 34 Dateien, weil `coverage.py` das Namespace-Verzeichnis `lib` bei modulbasierter Quelle nicht rekursiv scannt. Fünf nie importierte Dateien (`benchmark_calibration.py` 94, `calibration.py` 135, `calibration_sampling.py` 40, `policy.py` 14, `source_copy.py` 57 Statements; insgesamt 34 Funktionen) wurden mit 0 % ergänzt. Nachweise: [python-coverage-corrected.md](qa/cycle-0/python-coverage-corrected.md), [baseline-correction.txt](qa/cycle-0/baseline-correction.txt); die ursprünglichen 34-Datei-Berichte sind als `*-incomplete-34-of-39.*` archiviert.
- **Größte Python-Lücken der Baseline:** die fünf nicht importierten lib-Dateien mit 0 %, danach `lib/publication.py` 19,28 % Line/2,50 % Branch/1 von 9 Funktionen, `lib/verify_members.py` 19,61/10,53/50 %, `recovery.py` 40,00/16,67/28,57 %, `__main__.py` 43,84/22,41/65 %, `lib/provenance_p1.py` 49,02/28,38/100 %, `workers.py` 62,08 % Line, `rendering.py` 64,38 %, `requests.py` 69,19 %, `batch.py` 71,37 %. Legacy-/Erreichbarkeitsstatus von `recovery.py`, `lib/publication.py` und `source_copy.py` ist zu klären. **Cycle-1-Zwischenstand:** Die fünf zuvor fehlenden Dateien sind jetzt getestet (`benchmark_calibration.py` 99,18 %, `calibration.py` 100 %, `calibration_sampling.py` 97,92 %, `policy.py` 100 %, `source_copy.py` 100 % Line); `__main__.py` ist mit **64 neuen CLI-Tests** auf **100 % Line/Branch/Funktion** (292 Statements, 58 Branches, 20 Funktionen) gebracht (19 Ausschlusszeilen noch nicht auditiert); `recovery.py` ist mit **24 neuen Tests** auf **100 % Line/Branch/Funktion** (250 Statements, 78 Branches, 21 Funktionen; 7 Fallback-Exklusionen) gebracht; `store.py` ist mit **44 neuen Edge-Tests** auf **100 % Line/Funktion/Klasse** (479 Statements, 39 Funktionen, 4 Klassen) und **175/176 Branches** gebracht (ein strukturell unerreichbarer `_split_sql`-Branch); `workers.py` ist mit **32 neuen Tests** auf **100 % Line/Branch/Funktion** (327 Statements, 94 Branches, 25 Funktionen; 2 Exklusionen) gebracht; `rendering.py` ist mit **28 neuen Tests** auf **100 % Line/Branch/Funktion** (320 Statements, 144 Branches, 25 Funktionen; 2 Exklusionen) gebracht; `scheduler.py` ist mit **14 neuen Tests** auf **100 % Line/Branch/Funktion** (207 Statements, 52 Branches, 22 Funktionen; keine Exklusionen) gebracht; `requests.py` ist mit **54 neuen Edge-Tests** (zusammen 76 Request-Tests) auf **100 % Line/Branch/Funktion** (727 Statements, 346 Branches, 46 Funktionen; keine Exklusionen) gebracht; dabei wurde **B82** (TXT-Label ohne ID → `IndexError`) gefunden und behoben. `library.py` ist mit **26 neuen Edge-Tests** auf **100 % Line/Branch/Funktion** (455 Statements, 226 Branches, 27 Funktionen; keine Exklusionen) gebracht; ein toter Decision-Branch in `_list` wurde entfernt. `cuts.py` ist mit **22 neuen Edge-Tests** auf **100 % Line/Branch/Funktion** (406 Statements, 190 Branches, 26 Funktionen; 2 bestehende `pragma: no cover`-Zeilen) gebracht; dabei wurde **B83** (Replay von `editor.commit` → `KeyError`) gefunden und behoben. `controller.py` ist mit **21 neuen Edge-Tests** auf **100 % Line/Branch/Funktion/Klasse** (450 Statements, 182 Branches, 42 Funktionen, 1 Klasse; 6 bestehende `pragma: no cover`-Zeilen) gebracht. `lib/segment.py` ist mit **18 neuen Edge-Tests** auf **489/489 Statements, 240/240 Branches, 15/15 Funktionen (100 %)** gebracht (0 Exklusionen); Stationary-Background, Repair-Tail/Overlap, Chunked-Ownership und tote defensive Zweige wurden behandelt. `lib/dsp.py`, `lib/features.py`, `lib/features_validate.py`, `lib/waveform.py`, `lib/rpc.py` und `lib/publication.py` sind mit **7 neuen Tests** jeweils auf **100 % Line/Branch/Funktion** gebracht; `extras.py` ist mit **6 neuen Tests** auf **186/186 Statements, 82/82 Branches (100 %)** gebracht; `lib/render_recipe.py` und `lib/render_media.py` sind mit **6 neuen Tests** auf **106/106 Statements, 56/56 Branches** bzw. **100/100 Statements, 36/36 Branches (100 %)** gebracht. `lib/request_plan.py` und `lib/contracts.py` sind mit **15 neuen Tests** auf **124/124 Statements, 84/84 Branches** bzw. **184/184 Statements, 88/88 Branches (jeweils 100 %, Funktionen 100 %)** gebracht. `manifest.py` und `ledger.py` sind mit **13 neuen Tests** auf **173/173 Statements, 60/60 Branches** bzw. **146/146 Statements, 58/58 Branches (jeweils 100 %, Funktionen 100 %)** gebracht. `export_managed.py` ist mit **6 Hilfs-, 5 Operations-, 6 Flow-/Publish-, 9 Recovery- sowie 11 Callback-/Rollback-Tests** auf **967/967 Statements, 464/464 Branches, Funktionen 100 % (0 Exklusionen)** gebracht. `delivery.py` ist mit **7 Helfer-, 4 Pair-, 4 Status-/Preview-, 6 Plan-/Receipt-/Verify-Export-, 4 Verify-Folder/ZIP- sowie 14 Start-/Staging-/Recovery-Tests** auf **1198/1198 Statements, 526/526 Branches, Funktionen 100 % (0 Exklusionen)** gebracht. `ingest.py` ist mit **23 neuen Helfer-/Operations-/Preview-/Inner-Tests** auf **794/794 Statements, 356/356 Branches, Funktionen 100 % (0 Exklusionen)** gebracht. `batch.py` ist mit **33 Helfer-/Operations-/Result-/Start-/Render-/Tick-Tests** auf **922/922 Statements, 334/334 Branches, Funktionen 100 % (2 Exklusionen)** gebracht. `lib/media.py` ist mit **6 Edge-/Final-Tests** auf **301/301 Statements, 128/128 Branches, Funktionen 100 % (0 Exklusionen)** gebracht. `review.py` ist mit **7 Edge-Tests** auf **297/297 Statements, 128/128 Branches, Funktionen 100 % (0 Exklusionen)** gebracht. `loops.py` ist mit **6 Edge-Tests** auf **225/225 Statements, 100/100 Branches, Funktionen 100 % (0 Exklusionen)** gebracht. `lib/provenance_p1.py` ist mit **5 Edge-Tests** und ergänzenden Branch-Fällen auf **102/102 Statements, 74/74 Branches, Funktionen 100 % (0 Exklusionen)** gebracht. Gesamt-Python-Coverage (full-34, 39/39 Dateien): **10951/10951 Statements (100,00 %), 4616/4616 Branches (100,00 %)**, **20 auditierte Exklusionen**. Die vollständige Python-Regression besteht mit **895 Tests (891 bestanden, 4 übersprungen, 532,33 s im Coverage-Lauf)**. Die Cycle-1-Gesamtcoverage steht noch aus. B83 ist im sauberen QA-Paket `20261217-063231` installiert verifiziert (Replaycheck, E2E 35/35, Doctor 0/2, Verify 0); der B82-Build bleibt erhalten.
- **Node-Baseline (Cycle 0):** 32/32 Tests bestanden. Cycle 1 hat 61 Tests ergänzt: **93/93** Tests bestehen; neu gemessen sind `keymap.mjs` 100 % Line, `media_adapter.mjs` 100 %, `player.mjs` 98,11 % (Line 51 offen), `range.mjs` 100 %, `request_ast.mjs` 100 % (Branch 95,61 %), `rpc_client.mjs` 97,48 % (Zeilen 115–117 offen), `bridge.mjs` 97,56 % Line (Branch 61,29 %, Funktion 97,50 %; Zeilen 237–238, 309, 428–432, 486–488, 522–524 offen), `import_windows.mjs` 100 % (Branch 92,11 %), `media_registry.mjs` 100 %. **Noch ungemessen:** `main/index.mjs`, `preload/index.cjs`, der Renderer (27 TS/TSX, 9.004 Zeilen). Nachweis: [node-coverage.txt](qa/cycle-1/node-coverage.txt). **B81** (Import-Vorschau mit >16 Ordnern) wurde im Quellstand behoben und im sauberen QA-Paket `20261217-031453` installiert verifiziert: Bridge-Realvertrag (17 Ordner), E2E 35/35, Doctor positiv/negativ, Export-Verify. Der erste Build `20261217-030012` enthielt ungewollt `coverage` und wurde ersetzt (QA-05).
- **Ausnahmen-Audit:** 54 bestehende `excluded_lines` in 10 Dateien wurden sichtbar gemacht; jede muss noch auf Legitimität/Befristung geprüft oder durch Tests entfernt werden. Siehe [excluded-lines-audit.txt](qa/cycle-0/excluded-lines-audit.txt).
- **Renderer/Main/Skripte:** keine TSX-Coverage, keine Komponenten-/Hook-Suite, keine vollständige Main-/Preload-/Skript-Matrix; diese Instrumentierung ist weitere Plan-1-Arbeit.
- **Weitere noch offene Plan-1-Punkte:** RPC-Vertragsmatrix, Flow-Matrix F01–F32, Property-/Fuzz-/Mutations-/Fault-Injection-/Crash-/Konkurrenz-/Sicherheits-/Installations-/Performance-/Barrierefreiheitstests, vollständige Regression/Coverage des Cycle-1-Stands, Black-Spot-Planung (Plan 2) erst nach Plan-1-Sättigung.
- Der aktuelle Coverage-/Bug-Fortschritt wird ausschließlich in [QA_CAMPAIGN.md](QA_CAMPAIGN.md) fortgeschrieben; dieses Dokument bleibt die Plan-1-Spezifikation.
