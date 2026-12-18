# QA Coverage Exclusion Audit (Plan 1 Freeze)

Stand: 18.12.2026, Runde 159. Referenzmessung: R158 (Haupt-E2E 278 Schritte + Boot 4 Szenarien), statisch Babel/Istanbul: Statements 96,75 % (3128/3233), Lines 98,64 % (2754/2792), Branches 91,51 % (2404/2627), Functions 100,00 % (606/606). Offen: 105 Statements auf 104 Zeilen (50 Zeilen vollständig ungedeckt) und 223 Branches.

Dieses Audit begruendet jede verbleibende Statement-Luecke. Alle genannten Zeilen wurden im Quellstand geprueft; soweit moeglich wurde die Unerreichbarkeit durch die Testanordnung (frozen bridge, Composition, Render-Reihenfolge) belegt. Die verbleibenden Branch-Luecken sind ueberwiegend optionale Verkettungen/Nullish-Fallbacks auf immer definierte IPC-Antworten oder die unten genannten unerreichbaren Zweige.

## 1. Nicht verfuegbare Desktop-Bruecke (`window.studio` fehlt/null)

Electron exposed `window.studio` per contextBridge als frozen, non-configurable Objekt. In der ausgelieferten App ist die Bruecke beim Mount des React-Baums immer vorhanden; Boot bricht bei fehlender Bruecke vor dem Provider-Mount mit dem boot-error-Bildschirm ab. Die `!studio`-Guards sind daher in der regulaeren UI nicht ausloesbar.

- ImportPanel 204-205 (commit), 274-275 (runPreview), 358-359 (pickFiles), 379-380 (pickFolder)
- RightRail 152 (fetchList), 185 (Effekt), 253 (fetchAllFiltered), 278 (markAllFiltered), 364 (applyBulk), 477 (undoBulk)
- StudioStore 199 (refreshItems), 220 (loadPeaksInternal), 249 (loadCandidates), 308 (commitRender), 338 (setDecision), 385-386 (closeProject)
- RequestsPanel 153 (loadList), 177-178 (onParse), 282-283 (onNamingPreview)
- RevisionTools 243 (loadDraft), 336 (saveDraft), 434 (createProposal)
- BatchPanel 224-225 (loadTracks), 268 (loadBatchList), 296 (pollStatus), 354 (selectBatch)
- LoopPanel 136 (runPropose), 163 (runRender)
- ExportDialog 155 (chooseTarget)
- SplashView 25-26 (openProject)
- CenterView 166 (handlePlaySource: zusaetzlich activeItem-Zweig)
- StudioProvider 66-67 (hello), 112 (useStudio ausserhalb Provider)
- studio-api.ts 89 (candidate ?? undefined)
- src.tsx 29-30 (fehlende Bruecke); zusaetzlich src 17 (fehlendes #root) und src 25 (Zweitaufruf bootCheck; StrictMode-Doppel nur im Dev-Build)

Hinweis: Der Bridge-missing-Fall wird als Blackspot B1 in Plan 2 ohne Coverage-Instrumentierung behaviorell geprueft.

## 2. Optionale Props, die in der App-Komposition nie fehlen

- BatchPanel 214 (`onChange` fehlt; AppHeader uebergibt immer handleBatchChange)
- RightRail 568/593 (`onSequence` fehlt; AppView uebergibt immer eine Funktion)
- Wave 391 (`onSeek` fehlt; CenterView uebergibt immer onSeek); Wave 323 (disabled ist in CenterView immer false); Wave 49 (ariaLabel-Default wird nie genutzt); Logo 1 (size wird von beiden Aufrufern uebergeben); Busy 6 (label wird von allen Aufrufern uebergeben); Field 44 (`suffix` wird von keinem Aufrufer verwendet)
- CenterView 103/105 (`playbackRef` fehlt; AppView uebergibt immer einen Ref; leere ids werden von RightRail/PlaybackRef-Guards vorher abgefangen)
- RevisionTools 244 (Default-Parameter `withBusy` wird von keinem Aufrufer explizit gesetzt), RevisionTools 604 (activeItem fehlt; Trigger wird nur mit aktivem Item bedienbar gerendert); RevisionTools 218/237 (activeItem/scope fehlen waehrend des Dialogs)

## 3. Render-/Aufraeum-Reihenfolge und gleichtickige Guards

- RightRail 427 (mounted-Check nach der Schleife: jede Iteration prueft mounted bereits nach ihrem await und kehrt zurueck; zwischen letzter Pruefung und Zeile 427 liegt kein await)
- RightRail 532 (unmounted-Fruehreturn im aeusseren Catch: der aeussere try-Block enthaelt ausserhalb der inneren try/catches nur loadCandidates()/fetchList(), die eigene Fehler abfangen; Fehler entstehen vor dem Unmount)
- RightRail 482-483 (leere applied-Liste: lastBulkActions wird nur mit nicht-leeren applied_ids befuellt)
- RightRail 343 (leerer Name-Fallback: Kandidatenname ist aus dem Backend immer nicht-leer; Fallback bleibt defensiv)
- ImportPanel 237/240 (Session-Generation: projectId kann sich nicht aendern, waehrend ImportPanel gemountet ist; Schliessen unmountet)
- ImportPanel 277 (busyRef in runPreview: startFromEntry prueft busyRef vorher)
- ImportPanel 427 (confirmPreview: Button wird nur bei preview.done gerendert; preview.busy ist nur bei done=false gesetzt)
- useMediaPlayer 151-152 (signal.aborted zwischen Listener-Registrierung und synchrone Pruefung; kein Async-Gap); 188/201 (current()-Pruefungen nach synchronen Schleifenschritten); 103 (onErr mit bereits abgebrochenem Signal: abort-Listener entfernt error-Listener synchron); 80 (!studio); 177-178 (ungueltige playList-Argumente werden von keinem internen Aufrufer uebergeben)
- StudioProvider 73/82 (cancelled-Guards: Reload zerstoert den Kontext, der Root-Provider wird innerhalb einer Seite nicht unmounted); StudioProvider 46 (unbekannte Reducer-Action wird nie dispatcht)
- CenterView 208/218/228 (Entscheidungsbuttons und Tastaturpfade existieren nur mit activeCandidate); CenterView 273/289 (next/prev kann bei nicht-leerer Liste nicht fehlen); CenterView 415 (sel?.-Fallback fuer Startframe: End-/Startfeld-Bearbeitung mit geloeschter Auswahl deckte 422 ab; 415 bleibt als symmetrischer Fallback offen)
- RevisionTools 517/554 (Buttons nur bei actionable = proposal_id vorhanden; listState liefert proposals); RevisionTools 391 (Dialog nur mit activeItem, scopeKey dann gesetzt)

## 4. Feste interne Aufrufer / toter Code

- FormatControls 65, 67-68 (`channelLossDb` wird ausschliesslich mit (2,1) aufgerufen; die allgemeinen Zweige sind toter Verallgemeinerungs-Code)
- Wave 80 (clampView-Span < 1: zoomBy nutzt >=16 Frames, followPlayhead erhaelt Span >=1, panBy erhaelt den Span); Wave 122 (followPlayhead wird nur bei isZoomed aufgerufen); Wave 139/160 (Refs sind bei Effects gesetzt); Wave 325/354/393 (wrapRef ist in eigenen DOM-Handlern gesetzt)
- ExportDialog 86 (`stem.length<1` ist durch die vorherige Regel `raw.startsWith('.')` unerreichbar: nur '.zip' haette leeren Stem und wird vorher abgelehnt); ExportDialog 269-270 (managed ohne workTarget im Recovery: recoveryPending entsteht nur nach managed-Preview, die workTarget voraussetzt; workTarget ist nicht loeschbar)
- ImportPanel 406-407 (preload-drop lehnt ohne gueltigen Token per Reject ab; die Bruecke liefert nie ein tokenloses Erfolgsobjekt)
- RevisionTools 138 (`parseSaveDraftResult`: `parseDraftOrNull` liefert nur bei null/undefined null, der Aufrufer hat das per isRecord bereits ausgeschlossen; ungueltige Records werfen vorher)
- AppHeader 29 (closeProject wirft nur Bruecken-Error); AppHeader 47 (AppHeader wird nur bei gesetzter projectId gerendert)
- RequestsPanel 243/246-247 (Buttons werden nur mit listing und ausgewaehltem Alias gerendert; row findet denselben Alias)
- StudioStore 115 (Reducer-Default), 279 (setSelection-Aufruf ohne Item), 319-320/322 (optionale commitRender-Argumente candidateId/baseRevisionId/expectedStateVersion werden von CenterView nicht gesetzt), 374-375 (openProject-Fallbacks), 444 (Provider-Gate ausserhalb des App-Baums)

## 5. Schlussfolgerung Plan 1

Alle 104 offenen Quellzeilen sind defensiv und im ausgelieferten Electron-Fenster nicht ausloesbar; die Branch-Luecken sind ueberwiegend dieselben Zweige sowie optionale/nullish Zugriffe auf immer vorhandene IPC-Objekte. Ein weiterer Coverage-getriebener Lauf wuerde keine erreichbare Funktionalitaet mehr abdecken. Plan 1 wird daher an dieser Stelle eingefroren; die weitere Pruefung erfolgt mit Plan 2 (Blackspots, siehe QA_TEST_PLAN_PLAN2.md).
