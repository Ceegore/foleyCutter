# Architekturentscheidungen (ADR)

Format: kurze, konkrete Einträge mit Datum, Status, Kontext, Entscheidung, Auswirkung.

## ADR-001 Electron + React/TS/Vite + Python-Controller

- Status: akzeptiert (P0a-Grundlage)
- Kontext: Lokales Windows-Tool, kein Netz, ein Projekt gleichzeitig, SQLite bleibt in einer Hand.
- Entscheidung: Ein Electron-Prozess (Main/Preload/Renderer), ein Python-Controller mit SQLite, FFmpeg/FFprobe als lokale Unterprozesse. Kein HTTP/RPC-Server, keine zweite GUI, keine DB in Node.
- Auswirkung: Renderer ist untrusted UI. Node validiert IPC und Tokens. Python ist autoritativ für Zustand, Audio, Provenance, Export. Paket-/Build-Optionen (Electron-Forge o.ä.) werden erst nach realem P0b-Fenster festgelegt.

## ADR-002 Flaches Repo statt Monorepo

- Status: akzeptiert
- Kontext: Ein Produkt, ein Release, keine getrennten Workspaces nötig.
- Entscheidung: Root-`package.json` (Electron 43.2.0, ESM-Main `.mjs`, Preload `.cjs`, React/TS-Vite-Renderer), Python-Paket unter `engine/foley_engine` mit Start `python -m foley_engine` aus `engine`.
- Auswirkung: Kein npm-Workspaces-Mechanismus, keine gespiegelten Vertragsquellen. Skripte und Python-Engine bleiben getrennt einbindbar (Dev-Tools via `scripts/`, Produktvia `engine/src`-Pfadregel sobald Packaging entschieden ist).

## ADR-003 P0a-Werkzeugbündelung in `scripts/toolchain.py` und `scripts/doctor.ps1`

- Status: akzeptiert
- Kontext: P0a muss Werkzeugpin-Kandidat erzeugen, Hashes/SQLite-Gate prüfen und Beobachtungen als Report speichern, ohne echte Lizenz-/Produktabnahme zu erzeugen. Das Vorgehen muss ohne Adminrechte, ohne Netz, ohne Installation und ohne Drive-by-Shell ausführbar sein.
- Entscheidung:
  - `scripts/toolchain.py` bietet `enroll`, `verify` und `report` mit fester Argumentliste (argparse), ausschließlich absoluten Pfaden, festen Beobachtungsargumenten je Werkzeug und Timeouts.
  - Auf Windows: ausschließlich `.exe`; Symlinks/Reparse-Points für Werkzeugpfade werden abgelehnt.
  - Enrollment erzeugt `.local/tools.json` exklusiv (`xb`), enthält absolute Pfade und SHA-256. `verify` prüft Pfade, Hashes und SQLite- sowie FFmpeg-Buildconfigs gegen die Enrollment-Datei.
  - SQLite-Gate blockiert, wenn die geladene SQLite-Version nicht in einem WAL-reset-fix-korrigierten Zweig (≥3.44.6 / ≥3.50.7 / ≥3.51.3) liegt.
  - FFmpeg/FFprobe mit `--enable-nonfree` blockieren; GPL markiert `gpl_review_required` (keine Freigabe).
  - `report` schreibt `doctor.json`, `python_inventory.json`, `npm_inventory.json` (nur bei vorhandenem `package-lock.json`) in einen neuen Zielordner; bestehende Dateien/Zielordner werden nicht überschrieben.
  - `scripts/doctor.ps1` ruft `scripts/reference/doctor.py` und `scripts/reference/license_inventory.py` unverändert auf, mit explizit genehmigten absoluten Pfaden; es lügt keine Freigabe.
- Auswirkung: `.local/` enthält Kandidaten; Übernahme in `.locks/` erfolgt erst nach menschlicher Prüfung von Hashes, Buildconfig, Lizenzen und SBOM. Der Report ist Beleg, keine Abnahme.

## ADR-004 Eigenes Paketformat in `scripts/package.py` statt Installer-Suite

- Status: akzeptiert (Privatentwicklung, keine Freigabe)
- Kontext: Das Werkzeug bleibt ein lokales Windows-x64-Tool ohne Netz. Ein Installer mit Registry-Einträgen, Verknüpfungen oder Adminrechten war nicht nötig. Der Paketbau muss offline laufen und darf nur eingecheckte oder lokal gepinnte Artefakte verwenden.
- Entscheidung:
  - `scripts/package.py build --output <ordner>` erzeugt ein portables Verzeichnis. Der Aufbau läuft in einem temporären Geschwisterordner und wird am Ende umbenannt. Ein bestehender Zielordner wird abgelehnt.
  - Gebündelt werden gebündeltes Python aus `sys.base_prefix`, die Site-Packages aus der Projekt-venv, `node.exe`, `ffmpeg.exe` und `ffprobe.exe` aus den Pins in `.local/tools.json`, die Electron-Distribution, eine minimale Main-Abhängigkeits-Closure aus `package-lock.json` v3 sowie Root-Dateien, Locks, Skripte, App-Verzeichnisse, Engine, `third_party` und die Dokumente.
  - Werkzeug-Pins werden vor jedem Kopieren geprüft. Symlinks und Reparse-Points werden beim Kopieren übersprungen. Das Manifest enthält sortierte relative Pfade mit SHA-256.
  - Die gebündelte Python-Startprüfung läuft mit `-I -B` und prüft Kernimporte sowie `sys.prefix`.
  - `Install.ps1` prüft die übergebene Manifest-Prüfsumme und installiert in einen neuen Zielordner ohne Registry-Einträge, ohne Verknüpfungen und ohne Administratorrechte. Die Startroutine ist `Start-Foley.cmd`.
- Auswirkung: Die bestehende private Installation `../Foley Sound Studio` (r2, Commit `f07c5d388131647984a6935f54d892a72d903959`, Paket `out/Studio-Windows-x64-r2`) bleibt unverändert erhalten. Der aktuelle geprüfte Entwicklungsbuild liegt unter `../Studio-Test-20261216-214157`, Laufzeit-Commit `6309dade2a0d28b9af1ea4a1ea75af8c08c5a83a`; das Paket `out/Studio-Windows-x64-20261216-214157` hat die Manifest-Prüfsumme `8466b4ad7018594718d99de008e324f3c63f71c28e168974c35c82b93a01972e` (SHA-256). Die früheren Entwicklungsbuilds `../Studio-Test-20261215-221717`, `../Studio-Test-20261215-234820`, `../Studio-Test-20261216-003111`, `../Studio-Test-20261216-010346`, `../Studio-Test-20261216-012509`, `../Studio-Test-20261216-015802`, `../Studio-Test-20261216-022157`, `../Studio-Test-20261216-025855`, `../Studio-Test-20261216-032327`, `../Studio-Test-20261216-034405`, `../Studio-Test-20261216-041750`, `../Studio-Test-20261216-044218`, `../Studio-Test-20261216-050442`, `../Studio-Test-20261216-052720`, `../Studio-Test-20261216-055000`, `../Studio-Test-20261216-061259`, `../Studio-Test-20261216-063542`, `../Studio-Test-20261216-065921`, `../Studio-Test-20261216-072748`, `../Studio-Test-20261216-075200`, `../Studio-Test-20261216-081803`, `../Studio-Test-20261216-084407`, `../Studio-Test-20261216-091744`, `../Studio-Test-20261216-095253`, `../Studio-Test-20261216-103311`, `../Studio-Test-20261216-110549`, `../Studio-Test-20261216-121622`, `../Studio-Test-20261216-131233`, `../Studio-Test-20261216-142134`, `../Studio-Test-20261216-151535`, `../Studio-Test-20261216-155348`, `../Studio-Test-20261216-163129`, `../Studio-Test-20261216-170411`, `../Studio-Test-20261216-173745`, `../Studio-Test-20261216-181352`, `../Studio-Test-20261216-192131`, `../Studio-Test-20261216-195727` und `../Studio-Test-20261216-205234` mit ihren Paketen bleiben ebenfalls erhalten. Es gibt keinen MSI- oder Store-Weg und keine automatische Aktualisierung. Ein Code-Signatur-Schritt, Deinstallation und Rollback über mehrere Versionen fehlen. Lizenz- und Drittanbieterprüfung stehen aus, das Paket ist keine Freigabe.

## ADR-005 Eigene Canvas-Wellenform statt wavesurfer.js

- Status: akzeptiert als Abweichung (Privatentwicklung, keine Freigabe)
- Kontext: `wavesurfer.js` 7.11.1 ist weiterhin als Dev-Abhängigkeit gelistet. Die Wiedergabe soll über ein einzelnes HTML-Audioelement laufen, damit der Produkt-E2E-Test `HTMLMediaElement.play`, `duration` und `currentTime` beobachten kann. Die Wellenform muss Auswahlbereich, Kantenziehen und Peaks aus dem Controller anzeigen, ohne dass eine zweite Audiomaschine entsteht.
- Entscheidung: Die Wellenform im Editor wird auf einem Canvas selbst gezeichnet. Peaks kommen aus dem Python-Controller. Die Wiedergabe nutzt ein eigenes `Audio`-Objekt. `wavesurfer.js` wird nicht importiert.
- Auswirkung:
  - Weniger bewegliche Teile und ein Playback-Pfad, der zu Sequenz, Endlos und Loop passt.
  - Der E2E-Test kann Fortschritt und Play-Aufrufe ohne Ersatz-Audiosenke prüfen.
  - Eigene Pflege von Zeichnen, Skalierung, DPI und Kanteninteraktion. Keine Wellenform-Bibliothek für spätere Effekte oder Multispur.
  - Die ungenutzte Dev-Abhängigkeit `wavesurfer.js` steht noch in `package.json` und gehört in die offene Lizenz- und Drittanbieterprüfung.

## ADR-006 Verlängerte, begrenzte RPC-Zeitfenster für lange Import-/Exportbefehle

- Status: akzeptiert (Privatentwicklung, keine Freigabe)
- Kontext: Bei 201 echten Varianten dauerte `export.preview` 88 s und `export.start` 170 s. Desktop-Brücke und `RpcClient` brachen nach 120 s ab, obwohl der Controller weiterlief und die Lieferung abschloss. Die Oberfläche erhielt `STATUS_UNKNOWN` trotz erfolgreicher Mutation (Befund B28). Ein Exportfenster von 500 Varianten kann noch länger dauern.
- Entscheidung:
  - Die maximale Aufrufzeit des `RpcClient` bleibt endlich, wird aber von 120 s auf 15 Minuten erhöht.
  - Die Brücke verwendet 15 Minuten nur für enumerierte lange Methoden (`import.preview`, `import.commit`, `export.preview`, `export.prepare`, `export.start`, `export.recover`, `export.verify`, `project.backup`, `recovery.reconcile`); alle anderen Methoden bleiben bei 120 s.
  - Der Windows-Importhelfer verwendet 15 Minuten je Seitaufruf. Mutationstokens und die Recovery-Regeln bleiben unverändert.
- Auswirkung: Die dokumentierten 500er-Obergrenzen sind im UI-Zeitfenster ausführbar; der Controller bleibt für andere Aufrufe reaktionsfähig. Der RPC-Weg ist weiterhin synchron und hat keinen Job-/Fortschrittskanal. Bei noch größeren oder langsamer verarbeiteten Beständen kann die Grenze erneut greifen; ein asynchroner Job-Weg bleibt offen. Die Brücken- und Importtests prüfen die 15-Minuten-Weitergabe; eine direkte RpcClient-Probe belegt Annahme von 900.000 ms und Ablehnung von 900.001 ms.

## ADR-007 Quellenbindung der projektweiten Variantenliste

- Status: akzeptiert (Privatentwicklung, keine Freigabe)
- Kontext: Die Review-Liste ist projektweit. Editor, Vorschläge, Drafts und Renderkontext sind dagegen an Assignment und Track gebunden. Die Auswahl einer Variante aus einer anderen Quelle ließ den Editor auf der alten Quelle; der Vorschlagsdialog sendete dadurch die falsche Zuordnung (`CANDIDATE_ASSIGNMENT_MISMATCH`, B35). Ein Quellenwechsel leerte zudem den Kandidaten-Store (B34). Die Vorschlagsübernahme löste einen unnötigen Quellen-Refresh aus und verlor die aktive Variante (B36); das Laden eines Editor-Entwurfs änderte die Auswahl nicht (B38). Dieselbe fehlende Quellenbindung bestand bei der Pfeiltastennavigation im CenterView (B43).
- Entscheidung:
  - Die Variantenliste bleibt projektweit und wird nicht nach Quelle gefiltert.
  - Beim Auswählen einer Variante wird ihre Quelle aktiv; ein Quellenwechsel über die Quellenliste lädt den projektweiten Kandidatenbestand neu.
  - Die Vorschlagsübernahme lässt Quellenauswahl und Editorbereich unangetastet.
  - Das Laden eines gespeicherten Editor-Entwurfs übernimmt dessen Start/Ende in den Editor.
- Auswirkung: Editor, Vorschläge, Draft und Exportvorbereitung verwenden denselben Assignment-Kontext. Der Mehrquellen-Produkt-E2E prüft Quellenwechsel, Variantenkopplung, Vorschlagsübernahme mit Entscheidung, Entwurfswiederherstellung und Pfeiltasten-Quellenwechsel dauerhaft. Der Testumfang stieg zunächst auf 14 Schritte, durch Loop-/Batch-Regressionen (ADR-008) auf 16 Schritte, durch die Pfeiltasten-Regression (B43) auf 17 Schritte, durch die Modal-Sperre (ADR-009) auf 18 Schritte, durch die Wiedergaberegeln (ADR-010) auf 20 Schritte und durch den Sequenzstart (ADR-011) auf 35 Schritte.

## ADR-008 Zustandserhalt bei Kandidatenaktualisierungen aus Loop und Batch

- Status: akzeptiert (Privatentwicklung, keine Freigabe)
- Kontext: Batch-Rückmeldungen und Loop-Render lösten einen vollständigen Quellen-/Kandidaten-Refresh aus. Dadurch wurden die aktive Quelle und der Editorbereich zurückgesetzt (B40/B41), obwohl ein Batch nur Kandidaten erzeugt und ein Loop-Render nur eine neue Variante anlegt. Quellartefakte und Trackachse bleiben unverändert.
- Entscheidung:
  - Batch-Rückmeldungen laden ausschließlich den Kandidatenbestand neu.
  - Nach einem Loop-Render wird ebenfalls nur der Kandidatenbestand geladen; die neue Variante wird aktiv und ihr Start/Ende im Editor abgebildet.
  - Vollständige Quellen-/Item-Refreshes bleiben Projektöffnung, Import und Quellenwechsel vorbehalten.
- Auswirkung: Die aktive Quelle und der Editorbereich bleiben bei Batch- und Loop-Aktionen erhalten; bei Batch bleibt zusätzlich die gewählte Variante bestehen. Quellenpeaks werden nicht unnötig neu geladen. Der Produkt-E2E prüft Loop-Render und Batch-Start im Mehrquellenprojekt; der Testumfang beträgt nun 35 Schritte. Die Batch-Anzeige selbst bleibt unberührt.

## ADR-009 Globale Tastenkürzel bei geöffneten Dialogen sperren

- Status: akzeptiert (Privatentwicklung, keine Freigabe)
- Kontext: Der globale CenterView-Key-Handler prüfte nur, ob das fokussierte Element in einem Dialog liegt. Vorschläge, Loop, Stapel und Aufträge setzen den Fokus nicht in den Dialog; er blieb auf dem Auslöser außerhalb. Dadurch änderten A/D/S Bewertungen im Hintergrund, obwohl ein Katalog-Dialog geöffnet war (B44). Auch die nicht-modale Bulk-Bestätigung (`.rr-confirm`, `role="dialog"`, `aria-modal="false"`) übernahm keinen Fokus; A/D/S änderten Bewertungen bei offener Bestätigung (B47). Das verletzt den Schutz vor unbeabsichtigten Bewertungen (T22/T103).
- Entscheidung:
  - Bei jedem geöffneten Dialog (`role="dialog"`, auch nicht-modale Bestätigungen) sowie bei jedem `aria-modal="true"`-Element werden alle globalen Review-/Wiedergabetasten im CenterView verworfen, unabhängig vom Fokus.
  - Die Dialoge behandeln ihre Schließtasten selbst. Ein gemeinsamer Hook `useEscapeClose` schließt Vorschläge, Loop, Stapel, Aufträge und die Bulk-Bestätigung per Escape; gesperrte Dialoge ignorieren Escape, solange ihre Aktion läuft. Der Exportdialog behält seinen eigenen Escape-Handler. (B52)
  - Eingabefeld-Fokus blockiert die Kürzel weiterhin zusätzlich; die Dialog-Sperre ersetzt diese Prüfung nicht.
- Auswirkung: Space, Pfeiltasten, Escape, A, D und S wirken nicht auf den Hintergrund eines offenen Dialogs oder einer offenen Bestätigung. Escape schließt den Dialog über seinen eigenen Handler. Die Bedienungsanleitung stellt beides klar. Der Produkt-E2E prüft mit `modal-shortcut-guard`, dass D bei offenem Vorschlagsdialog und Fokus auf dem Auslöser keine Bewertung ändert, mit `bulk-confirm-shortcut-guard`, dass D bei offener Bulk-Bestätigung keine Bewertung ändert, und mit `escape-closes-dialog`, dass Escape den Vorschlagsdialog schließt; Batch- und Bulk-Dialog werden im E2E ebenfalls per Escape geschlossen. Der Testumfang beträgt nun 35 Schritte. Eine vollständige Fokusfalle oder automatische Fokussierung aller Dialoge ist nicht Teil dieser Entscheidung.

## ADR-010 Wiedergabe-Lebensdauer bei Ablehnung und neuer Revision

- Status: akzeptiert (Privatentwicklung, keine Freigabe)
- Kontext: T21 verlangt bei Edit/Reject/Quellenwechsel keine überlappende oder veraltete Wiedergabe. Der Schutz-Effekt im CenterView hing nur von Quellen-ID und Kandidaten-ID ab. Eine Ablehnung oder das Aktivieren einer neuen Revision bei gleicher Kandidaten-ID beendete eine laufende Loop-Wiedergabe nicht (B45).
- Entscheidung:
  - Die Wiedergabe-Schutzabhängigkeit enthält Assignment-ID, Kandidaten-ID, Revisions-ID und einen normalisierten Ablehnungsstatus.
  - Ändert sich einer dieser Werte, beendet der Effekt den Player. Quellen-/Kandidatenwechsel waren bereits enthalten; Revisionswechsel und Ablehnung kommen hinzu.
  - Akzeptieren oder Zurückstellen ohne Revisionswechsel beendet die Wiedergabe nicht.
- Auswirkung: Das Aktivieren einer neuen Fassung (z. B. per Vorschlagsübernahme) und das Ablehnen der aktiven Variante stoppen die laufende Wiedergabe. Der Produkt-E2E prüft Loop-Wiedergabe vor der Vorschlagsübernahme (`playback-revision-stop`) und Ablehnen während laufender Wiedergabe (`playback-reject-stop`); der Testumfang beträgt nun 35 Schritte. Die Bedienungsanleitung beschreibt das Ende der Wiedergabe bei Quellen-/Variantenwechsel, Ablehnen und neuer Revision.

## ADR-011 Sequenzstart bei der ausgewählten Variante

- Status: akzeptiert (Privatentwicklung, keine Freigabe)
- Kontext: Der Plan verlangt für Sequenz/Endlos den Start bei der aktuell ausgewählten Variante oder, wenn sie nicht zur Spielliste gehört, bei der ersten gefilterten Variante (§8). Die UI begann immer bei der ersten sichtbaren Variante (B46).
- Entscheidung:
  - Die Spielliste wird in ADR-012 vollständig über alle Seiten und Markierungen definiert.
  - Gehört die ausgewählte Variante zur Spielliste, wird diese für die Runde so rotiert, dass die ausgewählte Variante zuerst spielt. Die relative Reihenfolge bleibt stabil; `sequence_once` spielt alle Einträge der Runde einmal.
  - Gehört die ausgewählte Variante nicht zur Spielliste, beginnt die Runde bei der ersten.
- Auswirkung: Sequenz und Endlos starten bei der ausgewählten Variante, sofern sie Teil der Spielliste ist. Die Bedienungsanleitung beschreibt den Start; der Produkt-E2E prüft mit `sequence-start-active` die erste gehörte Clipdauer. Der Testumfang beträgt nun 35 Schritte.

## ADR-012 Vollständige Sequenz-/Endlos-Auswahl und Runden-Neuberechnung

- Status: akzeptiert (Privatentwicklung, keine Freigabe)
- Kontext: Der Plan verlangt Sequenz und Endlos über alle nicht abgelehnten Varianten bzw. den Filter markiert/akzeptiert/offen, eine stabile Reihenfolge und eine pro Runde neu berechnete Playlist (§8.1). B46 korrigierte nur den Start; die Spielliste umfasste weiterhin nur die aktuell gerenderte Seite. Zwei über Seiten markierte Varianten wurden nicht beide gespielt (B48). Endlos wiederholte dauerhaft den einmaligen Snapshot.
- Entscheidung:
  - Die aktuelle Filterauswahl wird für die Wiedergabe über alle Seiten geladen (nicht nur die sichtbare Seite). „Alle gefilterten“ nutzt denselben Abruf.
  - Sind Varianten markiert, besteht die Spielliste aus allen markierten nicht abgelehnten Varianten in stabiler Kandidatenreihenfolge, auch über Seiten und Filter hinweg. Sind keine Varianten markiert, gilt die gesamte aktuelle Filterauswahl über alle Seiten.
  - Abgelehnte Varianten werden ausgelassen. Sind Markierungen vorhanden, aber keine davon abspielbar, wird nicht auf unmarkierte Varianten zurückgefallen; die Wiedergabe startet nicht. Die aktive Variante beginnt jede Runde, sofern sie zur Spielliste gehört.
  - Endlos übergibt dem Player eine asynchrone Rundenquelle. Der Player bestimmt zu Beginn jeder Runde die Spielliste neu, überspringt inzwischen abgelehnte oder entfernte Varianten und stoppt bei leerer Liste. Fehler beim Nachladen stoppen die Wiedergabe mit Hinweis.
- Auswirkung: Sequenz und Endlos verwenden die vollständige Auswahl über Seiten; Endlos bleibt bei Änderungen nicht auf einem veralteten Snapshot stehen. Die Bedienungsanleitung beschreibt beides. Die Proben belegen zwei markierte Varianten über zwei Seiten, 201 Varianten ohne Markierung, den unveränderten Start bei der aktiven Variante sowie das Stoppen von Endlos nach Wegfall der markierten Varianten. Der Produkt-E2E prüft mit `endless-round-recompute`; der Testumfang beträgt nun 35 Schritte.

## ADR-013 Ereigniserkennung über Pegel-Gating statt einem Schnitt pro Onset (segment_v2)

- Status: akzeptiert (Privatentwicklung, keine Freigabe)
- Kontext: `segment_v1` schlug pro Onset-Spitze ein Ereignis vor und beendete es am nächsten Onset oder nach einer festen Maximallänge. Gemessen an synthetischen Aufnahmen mit exakt bekannten Ereignissen (13 Szenen, 73 Ereignisse) ergab das: 44 korrekt, 25 zerteilt, 4 abgeschnitten, 15 erfundene Clips. Konkret: jeder Schritt aus Ferse und Ballen wurde zwei Clips; ein 2,6 s langes Rascheln wurde nach 1 s mitten im Signal gekappt; ein Ausklang wurde abgeschnitten, während er noch hörbar war; das Raumrauschen am Dateianfang wurde in fast jeder Datei ein eigener Clip.
- Entscheidung:
  - Die Erkennung fragt, wo Klang ist und wo nur der Raum: Pegelhüllkurve (RMS, 10 ms Raster, 40 ms Fenster) auf dem nativen Signal, gleitender Rauschboden (10. Perzentil über 30 s, digitale Stille ausgenommen), Gate mit Hysterese (öffnet 10 dB über dem Boden, schließt 5 dB darüber; der Schließpegel ist der Boden beim Öffnen).
  - Ein Klang bleibt ganz, egal wie lang; es gibt keine Maximallänge außer der Rendergrenze pro Schnitt.
  - Was näher beieinander liegt als die Profil-Lücke (`general` 150 ms, `impulse` 40 ms, `event` 350 ms), ist eine Geste. Geteilt wird nur an einem Tal von mindestens 12 dB zwischen zwei Spitzen, die weiter auseinander liegen als der Profil-Mindestabstand (250/90/600 ms). Reicht das Tal bis zum Boden, ist der Schnitt sauber; sonst überlappen die Ausklänge und beide Teile tragen `POSSIBLE_OVERLAP` und `BOUNDARY_UNCERTAIN`.
  - Ein langer Bereich, der auf einem angehobenen, rauschartig flachen Pegel liegt (Kühlschrank springt an), wird gegen diesen Pegel erneut gegated.
  - Der Anfang wird auf den nativen Samples auf 1 ms genau bestimmt; bei weichem Einsatz wird um die gemessene Anstiegszeit vorverlegt. `safe_pre`/`safe_tail` sagen, wie viele Frames an den Enden kein Nutzsignal enthalten.
  - Findet sich nichts, das sich vom Boden abhebt, wird nichts erfunden: Grund `ONLY_BACKGROUND` oder, bei lautem gleichmäßigem Material, `STEADY_SOURCE` (dafür ist das Profil `texture` da).
  - Das Modul braucht nur NumPy (siehe ADR-018).
- Auswirkung: Dieselben 73 Ereignisse: 73 korrekt, 0 erfundene Clips. Ein nachträglich geschriebener Stresssatz (24 Szenen, 289 Ereignisse: überlappende Schläge, Rauschsprung, weiche Einsätze, DC-Versatz, Hall, Klicks, SNR-Leiter, Phrasen, atmendes Rauschen, Stillelücken, Zufallsszenen) ergibt 275 korrekt und 0 erfundene Clips; die übrigen sind 7 bewusst überlappende Hammerschläge (werden kurz vor jedem Anschlag getrennt und markiert), 5 Einsätze, die 0,3–6,4 ms zu spät beginnen, 1 Ereignis mit 97 % der Energie in sehr lautem Raum und 1 Ereignis nur 6 dB über dem Raum (liegt bewusst unter der Öffnungsschwelle). 90 s werden in rund 2 s analysiert statt in 62 s. Die Tests stehen in `engine/tests/test_segment_ground_truth.py`. Grenze: Die Szenen sind synthetisch; eine Bewertung an echten Foley-Aufnahmen durch Hören steht aus.

## ADR-014 Schnitte aus beliebig langen Quellen; Grenze gilt pro Schnitt

- Status: akzeptiert (Privatentwicklung, keine Freigabe)
- Kontext: Jeder Schnitt dekodierte den gesamten Quelltrack mehrfach über FFmpeg in den Speicher, hashte ihn mehrfach und wurde abgelehnt, sobald die Quelle länger als 30 s war (`REFERENCE_TRACK_LIMIT`), obwohl der Import 30 min zuließ. Alle vorhandenen Tests nutzten Quellen von etwa 1 s.
- Entscheidung:
  - `lib/pcm_track.PcmTrack` liest genau den angefragten Frame-Bereich aus dem dekodierten WAV (RIFF/RF64, auch `WAVE_FORMAT_EXTENSIBLE`). `render_recipe.apply` schneidet zuerst und prüft nur den Schnitt.
  - Die Grenze ist `MAX_CLIP_SECONDS = 300` pro Schnitt (`CLIP_TOO_LONG`), nicht mehr die Länge der Quelle.
  - Die vollständige Prüfung des Parent-Tracks (Schema, Provenance, SHA-256 der ganzen Datei) läuft einmal pro unveränderter Datei und wird über Pfad, Größe, mtime, Inode und Sidecar-Hash wiederverwendet (`render_media.parent`, `contracts.stable_sha256`). Das ist dasselbe Vertrauensmodell wie beim Werkzeug-Hash: Projektartefakte werden einmal geschrieben und nie an Ort und Stelle geändert.
  - Der Analyse-Worker liest den Track direkt als float32 statt ihn über FFmpeg in eine float64-Kopie zu dekodieren.
- Auswirkung: Ein Schnitt aus einer 10-Minuten-Quelle liest zwei Sekunden statt zehn Minuten. Die Kosten eines Schnitts hängen von seiner Länge ab, nicht von der Quelle.

## ADR-015 Fades werden wie angefordert angewendet; Übersteuerung wird abgesenkt statt abgelehnt

- Status: akzeptiert (Privatentwicklung, keine Freigabe)
- Kontext: Angeforderte Fades wurden still auf 2 ms (ein) und 5 ms (aus) sowie auf die „sicheren Bereiche“ begrenzt; mit den Standardwerten hieß das: gar kein Fade, also Klicks an jeder Kante mit Signal. Ein Clip mit einem Sample bei oder über Vollaussteuerung (Float- oder verlustbehaftete Quelle, Überschwinger nach der Ratenwandlung) ließ sich überhaupt nicht rendern (`OVER_RANGE`). Ein nicht erreichtes Normalisierungsziel (Verstärkung auf +12 dB begrenzt) blieb unbemerkt.
- Entscheidung:
  - Fades werden in der angeforderten Länge angewendet. Die sicheren Bereiche verkürzen nichts mehr; reicht ein Fade über sie hinaus, trägt der Clip `ATTACK_TAIL_RISK` zum Anhören.
  - Automatische Schnitte bekommen 2 ms Fade-in und 5 ms Fade-out (die Anfangswerte aus dem Masterkonzept §6.3), in die von der Erkennung gemessenen sicheren Bereiche gelegt. Musste die Erkennung mitten im Klang schneiden, wird trotzdem gefadet statt hart zu schneiden, und der Clip trägt die Warnung.
  - Liegt das Signal vor der Quantisierung außerhalb des darstellbaren Bereichs, wird der ganze Clip gerade so weit abgesenkt, dass er passt; der Clip trägt `OVER_RANGE_ATTENUATED`, die Absenkung steht im Trace. Eine Quelle, die nur −1,0 berührt, bleibt bitgenau.
  - Wird das Pegelziel wegen der +12-dB-Grenze nicht erreicht, trägt der Clip `GAIN_LIMITED`.
- Abweichung vom Masterkonzept (bewusst, bitte prüfen): §6.3 sieht für den Randfade höchstens 2 ms/5 ms innerhalb des Vor-/Nachlaufs vor und bei nicht darstellbaren Werten ohne Normalisierung eine harte Sperre. Für automatische Schnitte bleiben die 2 ms/5 ms. Vom Nutzer angeforderte Fades werden dagegen in voller Länge angewendet, weil ein bewusst längerer Ausklang-Fade sonst nicht möglich ist. Statt der harten Sperre gibt es die im Konzept als Option genannte konstante Gain-Korrektur: ein gemeinsamer linearer Faktor für alle Kanäle, kein Limiter, keine Sättigung, im Trace dokumentiert und als Warnung zu bestätigen. Grund: Mit der Sperre ließ sich aus einer heißen Quelle (44,1 kHz nahe Vollaussteuerung, Float über 0 dBFS, verlustbehaftete Codecs) kein einziger Clip erzeugen, und im Stapel schlug die ganze Quelle fehl.
- Auswirkung: Kein Render scheitert mehr an einer heißen Quelle; keine stillen Abweichungen zwischen Anforderung und Ergebnis.

## ADR-016 Ein Hinweis, der auf jedem Clip steht, ist keine Annahmewarnung

- Status: akzeptiert (Privatentwicklung, keine Freigabe)
- Kontext: `SEMANTIC_QUALITY_NOT_CHECKED` steht auf jedem Render. Als Annahmewarnung musste es pro Clip abgehakt werden; bei 100 Clips sind das 100 Häkchen ohne Informationsgehalt, und sie gewöhnen das Wegklicken an, was die echten Warnungen entwertet.
- Entscheidung: Der Hinweis bleibt im Receipt (ehrliche Provenance), wird aber nicht mehr als `qc_result` mit Schwere `review` geführt (`rendering.INFORMATIONAL_WARNINGS`). Annahmewarnungen sind nur clip-spezifische Befunde: `ATTACK_TAIL_RISK`, `SOURCE_PEAK_REVIEW`, `DC_REVIEW`, `CHANNEL_CANCEL`, `QUIET_REVIEW`, `SHORT_CLIP_REVIEW`, `LOOP_SEAM_REVIEW`, `GAIN_LIMITED`, `OVER_RANGE_ATTENUATED`.
- Auswirkung: Ein sauberer Clip hat keine Warnung und lässt sich direkt annehmen. Die Annahme bleibt eine bewusste Entscheidung des Nutzers; automatisch freigegeben wird weiterhin nichts.

## ADR-017 Ältere Renders bleiben nach einem Engine-Update prüf- und exportierbar

- Status: akzeptiert (Privatentwicklung, keine Freigabe)
- Kontext: `verify_render` verglich die im Receipt gespeicherten Code- und Werkzeug-Hashes mit dem laufenden Build und brach bei jeder Abweichung mit `PARENT_OR_BUILD_MISMATCH` ab. Der Export prüft jedes Artefakt so. Folge: Nach jeder Änderung an `dsp.py`, `render_recipe.py`, `render_media.py` oder nach einem FFmpeg-Update war kein früher angenommener Clip mehr exportierbar; gezeigt wurde nur `verification_failed`.
- Entscheidung: Ein frischer Render muss sich weiterhin mit demselben Build bitgenau wiederholen lassen. Für ein bestehendes Artefakt darf der Aufrufer einen anderen Build zulassen (`allow_other_build`): geprüft werden dann Parent-Track, Receipt-Fingerprint, Format und das dekodierte PCM gegen den im Receipt gespeicherten PCM-Hash; der Status lautet `recipe_replay: other_build` statt `pass`. `rendering.verify_artifact` (und damit der Export) nutzt das.
- Auswirkung: Ein Update macht bestehende Projekte nicht unbrauchbar. Die Datei, die der Nutzer gehört und angenommen hat, ist weiterhin über ihren PCM-Hash festgenagelt; nur die Aussage „mit dem heutigen Code entsteht bitgenau dasselbe“ entfällt für alte Renders und wird als solche ausgewiesen.

## ADR-018 Engine-Prozesse laden SciPy nur bei Bedarf

- Status: akzeptiert (Privatentwicklung, keine Freigabe)
- Kontext: Auf dem ausgelasteten Zielrechner hing die Analyse eines 8-Sekunden-Clips minutenlang. Die Zeitspur zeigte: Der frisch gestartete Worker stand im Laden der nativen SciPy-Bibliotheken (`scipy.ndimage` zieht `special`, `linalg`, `sparse` nach; mehrere hundert Dateien). Der Controller lud SciPy beim Start vollständig, obwohl eine 48-kHz-Quelle bei 48-kHz-Ausgabe nie resampelt.
- Entscheidung: Die Erkennung (`lib/segment.py`) braucht nur NumPy; Hochpass, gleitendes Perzentil und Peak-Prominenz sind dort wenige Zeilen. `dsp.resample` importiert `scipy.signal` erst, wenn wirklich resampelt wird. Die SciPy-Version im Receipt kommt aus den Paket-Metadaten. Ein Test stellt sicher, dass Worker, Erkennung und Track-Leser kein SciPy laden.
- Auswirkung: Der Import der Controller-Module sank auf dem ausgelasteten Rechner von etwa 25 s auf etwa 8 s; der Worker lädt nur noch NumPy. Unter `FOLEY_WORKER_TRACE=<Datei>` schreiben Controller und Worker eine Zeitspur je Schritt.

## ADR-019 Kein stilles Warten im Stapel; realistische Speicherschätzung

- Status: akzeptiert (Privatentwicklung, keine Freigabe)
- Kontext: Die Speicherschätzung für eine Analyse rechnete die STFT pro Sample statt pro Hop und lag rund 240-fach zu hoch: 8 s Stereo wurden mit 8,8 GiB veranschlagt und bei einem Budget von 6 GiB nie zugelassen. Eine abgelehnte Zulassung ließ das Item ohne Meldung auf „queued“ und den Stapel dauerhaft auf „running“.
- Entscheidung:
  - Die Schätzung folgt dem tatsächlichen Verbrauch (float32-Track, eine Blocklänge float64, blockweise Hüllkurve); ein Render wird nach der Länge des Schnitts veranschlagt.
  - Eine Ablehnung sagt, ob Warten helfen kann: `busy` (eigene Jobs geben die Ressource wieder frei), `starved` (nur der Rechner kann sie freigeben; nach 60 s schlägt das Item mit `RAM_LOW`/`DISK_LOW` fehl) oder `never` (passt nie ins Budget; sofortiger Fehler). Läuft nichts Eigenes und der Rechner hat den Speicher tatsächlich, läuft ein einzelner Job auch ohne Komfortreserve.
  - Ein Werkzeug-Timeout beim Rendern (`TOOL_TIMEOUT`) wird bis zu dreimal wiederholt; unerwartete Renderfehler werden mit Ursache protokolliert.
- Auswirkung: Ein Stapel endet immer in einem ehrlichen Zustand; „Wiederholen“ bleibt möglich.

## ADR-020 Namen aus Auftrag oder Quelldatei; die Reservierung ist der Name

- Status: akzeptiert (Privatentwicklung, keine Freigabe)
- Kontext: Automatisch erzeugte Clips hießen `general_batch_<id>_v007.wav`; aus dem Namen war weder die Quelle noch der Auftrag erkennbar, und `naming.apply` lehnte jede Umbenennung ab, weil jeder Kandidat ein veröffentlichtes Artefakt hat. Ein Quelldateiname wie `take..2.wav` oder ein rein nichtlateinischer Name ließ Schnitt und Auftragsliste scheitern.
- Entscheidung: Automatische Schnitte heißen wie manuelle: nach dem zugeordneten Auftrag, sonst nach der Quelldatei. Namen, die wir nicht selbst vergeben (Dateien auf der Platte, Beschriftungen), werden mit `contracts.safe_token` bereinigt statt abgelehnt; bleibt nichts Verwertbares, heißt der Clip `clip_<Quell-ID>`. Der Name eines Clips ist seine Namensreservierung plus das Format der aktuellen Revision (`cuts._candidate_name`), nicht der Dateiname im Artefaktordner; so kann eine Umbenennung wirken, ohne das Receipt zu brechen.
- Auswirkung: Liste und Export zeigen Namen wie `tuer_zu_v003.wav`.

## ADR-021 Loop-Vorschlag aus dem gleichmäßigen Abschnitt; pegelhaltende Überblendung

- Status: akzeptiert (Privatentwicklung, keine Freigabe)
- Kontext: `loop.propose` wählte ein einzelnes Analysefenster und dehnte es auf die doppelte Crossfade-Länge: mit der Voreinstellung der Oberfläche ein Loop von 50 ms, also ein Brummen statt einer Textur. Die lineare Überblendung senkt unkorreliertes Material (Regen, Stoff, Raumton) in der Nahtmitte um 3 dB ab; der Loop „atmet“ einmal pro Durchlauf.
- Entscheidung: Vorgeschlagen wird der längste Abschnitt, dessen Pegel innerhalb von 6 dB bleibt, mit einem Crossfade von einem Achtel der Länge (50–500 ms). Die Überblendung teilt die lineare Mischung durch die Verstärkung, die sie bei der gemessenen Ähnlichkeit von Ende und Anfang hätte (`dsp.seam_correlation`, `dsp.loop`); bei gleicher Wellenform bleibt es die lineare Überblendung. Algorithmus und gemessene Ähnlichkeit stehen im Trace (`power_compensated_v1`).
- Abweichung vom Masterkonzept (bewusst, bitte prüfen): §9 legt komplementäre lineare Gewichte fest. Sie gelten weiter, wenn Ende und Anfang dieselbe Wellenform sind (Ähnlichkeit 1); sonst wird die lineare Mischung pegelrichtig normiert. Frame-Zahl (N−L), Stetigkeit an der Naht und die Grenzen für L sind unverändert.
- Auswirkung: Bei Rauschen bleibt der Pegel in der Naht innerhalb von 0,5 dB (vorher −3 dB); die Naht bleibt stetig. Ob eine Naht gut klingt, entscheidet weiterhin das Ohr (`LOOP_SEAM_REVIEW`).

## ADR-022 Oberfläche und Engine in Englisch und Deutsch

- Status: akzeptiert
- Kontext: Alle Texte standen deutsch und fest im Code, rund 1000 im Renderer, 160 in der Engine und eine Handvoll im Main-Prozess. Vor der Veröffentlichung soll die Anwendung englisch sein, mit Deutsch als zweiter Sprache und einem Umschalter.
- Entscheidung:
  - Genau zwei Sprachen, `en` und `de`. Startsprache in dieser Reihenfolge: Umgebungsvariable `FOLEY_LANG`, die gespeicherte Wahl (`ui-memory.json`), das Betriebssystem (Deutsch, wenn dessen erste bevorzugte Sprache Deutsch ist, sonst Englisch). Die Wahl trifft der Main-Prozess (`main/lib/main_text.mjs`) und gibt sie dem Fenster vor dem ersten Bild mit.
  - Renderer: Texte liegen als flache Tabellen je Bereich unter `renderer/i18n/locales/<sprache>/<bereich>.json`; `t('<bereich>.<name>')` liest sie zur Laufzeit. Kein `t()` beim Laden eines Moduls. Ein Wechsel rendert den Baum von der Wurzel neu, ohne ihn neu aufzubauen: geöffnetes Projekt, Auswahl und laufende Vorgänge bleiben.
  - Engine: `tr(deutsch, englisch)` steht an der Stelle, an der der Text entsteht (`lib/i18n.py`). Die Sprache kommt beim Start aus `FOLEY_LANG` und zur Laufzeit über die RPC-Methode `ui.language`; Worker erben sie über die Umgebung. Codes, Feldnamen, Protokollzeilen und Dateien für andere Programme hängen nicht von der Sprache ab.
  - Umschalten: Einstellungen (Zahnrad auf dem Startbildschirm und im Projektkopf). Die Brücke speichert die Wahl, stellt die eigenen Texte um und reicht den Aufruf an die Engine weiter. Antwortet die Engine nicht innerhalb von 3 s, stellt die Oberfläche trotzdem um und sagt das.
- Auswirkung: Mit Deutsch liest sich die Anwendung wie zuvor. Ein Test (`apps/desktop/tests/i18n_dictionaries.test.mjs`) hält beide Wörterbücher Schlüssel für Schlüssel gleich und meldet Nutzertext, der wieder fest im Code steht; in der Engine prüft `engine/tests/test_i18n.py` dasselbe. Der Nutzerweg läuft in der echten App in beiden Sprachen.
- Grenze: Meldungen, die beim Umschalten schon auf dem Bildschirm stehen, behalten ihre Sprache bis zur nächsten Aktion. Das Standardmenü von Electron ist nicht übersetzt.

## ADR-023 Veröffentlichung des Quelltexts unter MIT

- Status: akzeptiert
- Kontext: Das Projekt war als private Entwicklung ohne Lizenz geführt (`UNLICENSED`). Der Quelltext wird auf GitHub veröffentlicht.
- Entscheidung: MIT-Lizenz für den Quelltext dieses Repos. Veröffentlicht wird nur Quelltext; Electron, Python-Bibliotheken und FFmpeg gehören nicht dazu. Die Durchsicht, auf der das beruht, steht in [LICENSES.md](LICENSES.md).
- Auswirkung: Die öffentliche Historie trägt neue Commit-Kennungen (Autorenangabe auf die GitHub-Adresse umgestellt, lokale Benutzerpfade in Belegdateien ersetzt). Kennungen in älteren Dokumenten beziehen sich auf die Historie davor.
- Offen: Ein Installationspaket bündelt Software mit eigenen Pflichten, darunter einen GPL-Build von FFmpeg; diese Zusammenstellung ist nicht gemacht.

## ADR-024 Start ohne erneutes Lesen der Werkzeuge; Installationspaket ohne FFmpeg

- Status: akzeptiert
- Kontext: Jeder Start las die gepinnten Werkzeuge zweimal vollständig, um ihre SHA-256 zu prüfen: der Hauptprozess synchron alle fünf (Python, Node, FFmpeg, FFprobe, Electron, zusammen rund 800 MB), danach die Engine dieselben noch einmal. Zusätzlich prüfte die Engine bei jedem Start alle 110 Vertragsschemata gegen das JSON-Schema-Metaschema. Gemessen auf dem (ausgelasteten) Entwicklungsrechner: 6 s im Hauptprozess, 15 s in der Engine, davon 6 s Schemaprüfung; unter voller Last über eine Minute, wonach die Anwendung ohne Fenster endete. Ein Installationspaket gab es nicht; die Anwendung lief nur aus einem Checkout mit eingerichteter Werkzeugkette.
- Entscheidung:
  - Die Engine merkt sich den Hash eines Werkzeugs zusammen mit dessen Identität (aufgelöster Pfad, Volume, Datei-ID, Größe, Änderungs-, Erstell- und Geburtszeit) in `tools-cache.json` neben der Werkzeugkonfiguration; Worker-Prozesse erben die Datei über `FOLEY_TOOL_CACHE`. Ein Werkzeug wird nur gelesen, wenn sich eines dieser Merkmale geändert hat. Der Hauptprozess führt denselben Cache für seine eigene Prüfung (`tools-cache-node.json`). `npm run tools:verify` liest weiterhin jede Datei.
  - Geprüfte Vertragsschemata werden mit ihrem Digest und der jsonschema-Version in `contract-check.json` vermerkt; ein Schema wird erneut geprüft, sobald sein Text oder die Bibliotheksversion abweicht.
  - Installationspaket: ein NSIS-Setup je Benutzer ohne Administratorrechte (`scripts/build_exe.py`). Es enthält Electron, eine Python-Laufzeit, NumPy, SciPy, jsonschema, die Engine und die Oberfläche, **nicht aber FFmpeg**: Die verbreiteten Builds stehen unter der GPL, und ihre Weitergabe brächte Pflichten (Lizenztext, Angebot des vollständigen Quelltexts), die dieses Projekt nicht übernimmt.
  - Die installierte Anwendung sucht `ffmpeg.exe` und `ffprobe.exe` selbst (Ordner `ffmpeg` neben der Anwendung, `PATH`, winget, Scoop, Chocolatey, `C:\ffmpeg`; mit `FOLEY_FFMPEG_DIR` nur dort), lässt sie von der Engine eintragen (`foley_engine tools register`: Start mit `-version`, SHA-256, Version) und führt die Konfiguration unter den Einstellungen des Nutzers (`%APPDATA%\foley-sound-studio\tools.json`, der Engine über `FOLEY_TOOLS_CONFIG` genannt). Findet sie nichts, fragt sie nach dem Ordner. Meldet die Engine später einen abweichenden Hash, fragt die Anwendung, ob die jetzt vorhandenen Dateien gelten sollen; ohne Antwort wird nichts neu eingetragen.
- Abwägung: Der Cache erkennt keine Datei, die an Ort und Stelle verändert und deren Zeitstempel zurückgesetzt wurden. Wer das kann, kann ebenso den Pin in `tools.json` umschreiben, der im selben Ordner liegt; die Prüfung schützt vor versehentlich getauschten oder aktualisierten Werkzeugen, und das leistet sie weiterhin. Beim selbst gefundenen FFmpeg ist der Pin „Vertrauen beim ersten Mal“: Er hält fest, womit gearbeitet wurde, nicht, dass es ein bestimmter Build ist.
- Auswirkung: Der zweite und jeder weitere Start liest kein Werkzeug mehr (Hauptprozess 6 s → 0,01 s, Aufbau der Engine 6,7 s → 0,2 s auf demselben Rechner). Die Anwendung lässt sich ohne Python, Node und Checkout installieren.
- Grenzen: Das Setup ist nicht signiert (SmartScreen warnt), es gibt keine automatische Aktualisierung, ein anderes FFmpeg wählt man in den Einstellungen (Ordnerwahl im Hauptprozess, Eintrag über die Engine; die laufende Engine behält ihr FFmpeg bis zum Neustart). Installiert und geprüft auf einem Rechner mit Windows 11.
