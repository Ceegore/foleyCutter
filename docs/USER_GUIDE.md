# Bedienung

Diese Anleitung beschreibt die Oberfläche von Foley Sound Studio Schritt für Schritt. Sie gilt
für den aktuellen Entwicklungsstand. Es gibt keine automatische Freigabe und keinen Export
ohne Prüfung.

## 1. Projekt vorbereiten

Starte die Anwendung.

Auf dem Startbildschirm stehen zwei Schaltflächen bereit.

- **Neues Projekt anlegen** legt ein neues Projekt im gewählten Ordner an. Der Ordner muss
  leer sein oder ein neuer Unterordner werden.
- **Vorhandenes Projekt öffnen** öffnet einen bestehenden Projektordner.

Alle Daten bleiben im Projektordner. Projekte werden nicht in die Cloud übertragen.

## 2. Quellen importieren

Im linken Bereich **Import** stehen drei Wege bereit.

- **Dateien wählen…** öffnet einen Dateiauswahldialog.
- **Ordner wählen…** öffnet einen Ordner. Erlaubte Medien werden gesammelt importiert.
- Du kannst Dateien aus dem Explorer in den gestrichelten Bereich ziehen.

Unter den Schaltflächen gibt es zwei Optionen.

- **Nur referenzieren statt kopieren** ist im Ausnahmefall sinnvoll. Das Original bleibt an
  seinem Ort. Standardmäßig wird die Datei ins Projekt kopiert und geprüft, damit sie später
  nicht unbemerkt verändert wird.
- **Vor dem Import Vorschau anzeigen** zeigt zuerst die erkannten Dateien, die Gesamtgröße,
  doppelte Namen und Fehler. In der Vorschau mit **Importieren** bestätigen oder mit
  **Abbrechen** verwerfen.

Jede importierte Quelle wird als Eintrag in der Liste **Quellen** angezeigt. Ein Klick wählt
eine Quelle aus.

## 3. Automatische Erkennung nutzen

Im Kopfbereich öffnet die Schaltfläche **Stapel** die Stapelverarbeitung. Ein Stapel ist eine
Menge von Quellen, die nacheinander bearbeitet werden.

So legst du einen Stapel an.

1. Ein Profil wählen. Es bestimmt die Erkennung. Zur Auswahl stehen **Allgemein**,
   **Ereignis**, **Impuls** und **Textur**.
2. Die gewünschten Quellen ankreuzen. Es können maximal 500 Quellen in einem Stapel liegen.
   Alle Quellen der aktuellen Seite lassen sich mit dem Kästchen im Spaltenkopf auswählen.
3. **Stapel starten** drücken. Der Stapel läuft im Hintergrund. Die Oberfläche bleibt bedienbar.
   Schließen beendet den Stapel nicht; beim erneuten Öffnen des Dialogs wird sein Fortschritt
   aktualisiert und die Abschlussmeldung angezeigt, sofern der Stapel inzwischen fertig wurde.

Der Abschnitt **Aktiver Stapel** zeigt den Fortschritt, die Zahl der erfolgreichen und
fehlgeschlagenen Quellen und pro Quelle den Status. Ein Balken fasst den Fortschritt zusammen.

Schaltflächen für die Steuerung.

- **Pausieren** hält den Stapel an der nächsten sinnvollen Stelle an.
- **Fortsetzen** setzt einen pausierten Stapel fort.
- **Abbrechen** stoppt den Stapel. Bereits fertige Quellen bleiben erhalten.
- **Wiederholen** startet fehlgeschlagene oder unterbrochene Quellen erneut.

Fehlgeschlagene Quellen erscheinen mit einem Fehlercode. Der übrige Stapel läuft weiter.
Ein Problem mit einer Quelle hält den Stapel nicht an.

Unter **Stapelverlauf** stehen frühere Stapel bereit. Ein Klick öffnet den zugehörigen Stand.

Die automatische Erkennung ist ein Vorschlag. Sie ersetzt kein Anhören. Die Qualität hängt
stark vom Profil und vom Material ab. Eine reale Kalibrierung für das gewünschte
Nachrichtenmaterial liegt noch nicht vor.

## 4. Varianten anhören

Rechts im Bereich **Varianten** siehst du die erzeugten Varianten aller Quellen. Feste
Schnitte aus dem Editor, Kandidaten aus der automatischen Erkennung und Loop-Varianten
erscheinen hier gemeinsam.

So hörst du Varianten an.

- Die Wiedergabeschaltfläche in einer Zeile startet eine Variante.
- **Sequenz** spielt alle nicht abgelehnten Varianten der aktuellen Filteransicht – auch über mehrere Seiten – nacheinander ab. Sind Varianten markiert, verwendet sie die markierten Varianten. Gehört die ausgewählte Variante zur Spielliste, beginnt die Runde bei ihr; sonst bei der ersten Variante.
- **Endlos** wiederholt die Runde. Zu Beginn jeder Runde wird die Spielliste neu bestimmt: markierte Varianten, sonst die aktuelle Filteransicht, jeweils ohne abgelehnte oder entfernte Varianten. Ist die Liste leer, stoppt die Wiedergabe.
- **Pause** und **Stop** in der Mitte des Fensters halten die Wiedergabe an. Ist eine Wiedergabe
  bereits beendet, startet die Leertaste sie nicht erneut; dafür nutzt du die Wiedergabeschaltfläche
  der Variante oder Quelle.

Markierte Varianten werden in **Sequenz** und **Endlos** bevorzugt. Sind keine Varianten
markiert, spielt die aktuelle Ansicht. Sind Varianten markiert, bleiben **Sequenz** und
**Endlos** auch dann nutzbar, wenn der aktuelle Filter keine Treffer zeigt; gespielt werden
die markierten Varianten.

Im mittleren Bereich siehst du oben die Wellenform der ausgewählten Quelle. Wählst du eine
Variante aus einer anderen Quelle, springt die Quellenauswahl auf deren Quelle, damit Editor
und Vorschläge denselben Kontext nutzen. Darunter liegen die Schaltflächen **Quelle hören**,
**Variante hören** und **Loop**. **Loop** wiederholt die gerade ausgewählte Variante in einer
Schleife. Eine laufende Wiedergabe endet, sobald du eine andere Quelle oder Variante
auswählst, die aktive Variante ablehnst oder eine neue Revision aktivierst.

## 5. Entscheidungen treffen

Jede Variante ist zunächst **Ungeprüft**. Du entscheidest dich nach dem Anhören für eine von
drei Möglichkeiten.

- **Akzeptieren** markiert die Variante als akzeptiert. Nur akzeptierte Varianten werden
  später exportiert.
- **Ablehnen** schließt die Variante vom Export aus und blendet sie in der Auswahl aus.
- **Zurückstellen** lässt die Variante offen. Sie bleibt in der Liste, zählt aber nicht als
  exportbereit.

Die Entscheidung lässt sich in jeder Zeile setzen. In der Mitte des Fensters stehen dieselben
Schaltflächen für die ausgewählte Variante bereit.

Hat eine Variante Warnungen, zum Beispiel wegen starker Pegel oder ungewöhnlicher Längen, muss
jede Warnung vor dem Annehmen einzeln bestätigt werden. Die Bestätigungen gelten nur für den
aktuellen Stand der Variante. Nach einer Änderung im Editor ist die Bestätigung zurückgesetzt.
Die Anwendung behauptet nicht, dass du die Variante wirklich angehört hast. Die Bestätigung
ist deine ausdrückliche Erklärung.

### Mehrere Varianten gleichzeitig

In der Liste **Varianten** hat jede Zeile ein Kästchen. Damit markierst du mehrere Varianten.

- **Alle gefilterten** markiert alle Varianten der aktuellen Ansicht.
- **Leeren** entfernt alle Markierungen.

Unter den Markierungen stehen drei Schaltflächen. **Annehmen**, **Ablehnen** und
**Zurückstellen** wirken jeweils auf alle markierten Varianten. In der Mitte des Fensters
heißt dieselbe Aktion für die ausgewählte Variante **Akzeptieren**.

Vor der Ausführung öffnet sich ein Bestätigungsfeld. Dort steht, wie viele Varianten betroffen
sind. Mit **Bestätigen** wird die Aktion ausgeführt, mit **Abbrechen** verworfen. Sind
Warnungen offen, muss zuerst jede einzelne bestätigt werden.

Nach der Ausführung erscheint eine Zusammenfassung mit der Zahl der übernommenen,
übersprungenen und in Konflikt geratenen Varianten. Solange die Zusammenfassung sichtbar ist,
kann die letzte Sammelaktion über **Undo** Zeile für Zeile zurückgenommen werden. Jede Zeile
meldet, ob das Rückgängigmachen geklappt hat. Sind Varianten in der Zwischenzeit geändert
worden, wird für diese Variante ein Konflikt gemeldet und nichts überschrieben.

### Liste filtern und suchen

Über der Liste stehen Registerkarten. Sie filtern nach **Alle**, **Offen**, **Akzeptiert**,
**Abgelehnt**, **Zurückgestellt** und **Mit Warnung**. Das Suchfeld durchsucht Namen und
Quellenangaben. Bei vielen Varianten blätterst du mit **Zurück** und **Weiter** unten in der
Liste.

## 6. Einzelne Ausschnitte schneiden und rendern

Im mittleren Bereich steht die Wellenform der ausgewählten Quelle.

1. Start- und Ende im Feld **Start (Frame)** und **Ende (exklusiv)** eintragen. Alternativ in
   der Wellenform ziehen. Die Kanten des Bereichs lassen sich mit der Maus bewegen.
   Die Schaltflächen **−**, **+** und **Gesamt** am oberen Rand der Wellenform zoomen die
   Ansicht, ohne die Auswahl zu verändern. Hat die Wellenform den Fokus, bewegen die
   Pfeiltasten links/rechts den Marker bzw. verschieben die gezoomte Ansicht; Pfeil
   hoch/runter wechselt weiterhin die Variante.
2. Optional **Präfix** und **Basisname** setzen. Der Name entsteht aus diesen Angaben.
3. Unter **Format & Render** Container (**WAV** oder **FLAC**), Bit-Tiefe (**PCM16** oder
   **PCM24**), Sample-Rate (**Native** oder **48 kHz**), Kanäle (**Native** oder **Mono**)
   sowie optional DC-Korrektur, Fade-In, Fade-Out, sicherer Vorlauf, sicherer Tail und
   Peak-Ziel einstellen. Hinweise im Bereich gelten für den nächsten Render.
4. **Variante rendern** erzeugt eine neue Variante aus dem gewählten Bereich. Sie erscheint in
   der Liste rechts und ist sofort ungeprüft abspielbar.

Das Original wird nie verändert. Eine falsche Variante lässt sich ablehnen, der Schnitt lässt
sich jederzeit neu rendern.

Der Button **Auswahl aufheben** entfernt den Bereich. **Auf letzte Variante** setzt den
Bereich auf den zuletzt gerenderten Ausschnitt.

## 7. Varianten als Vorschlag ändern

Über **Vorschläge** im Kopfbereich lässt sich eine Variante neu schneiden, ohne die bisherige
Fassung zu verlieren. Die Schaltfläche ist nur aktiv, wenn eine Quelle ausgewählt ist.

Der Ablauf ist bewusst getrennt.

- **Vorschlag rendern** erzeugt eine neue Fassung auf Basis des gewählten Bereichs und einer
  Variante im Editor.
- **Übernehmen & akzeptieren** macht den Vorschlag zur aktuellen Fassung und setzt die
  Entscheidung auf akzeptiert. Vorher müssen vorhandene Warnungen bestätigt werden.
- **Nur übernehmen** macht den Vorschlag zur aktuellen Fassung, ohne eine neue Entscheidung
  zu setzen. Die bisherige Entscheidung bleibt an der alten Fassung; die neue aktive Fassung
  ist ungeprüft.
- **Verwerfen** verwirft den Vorschlag. Er bleibt als verworfener Eintrag in der Liste sichtbar;
  die bisherige Fassung bleibt unberührt.

Solange ein Vorschlag nur erzeugt ist, ändert sich an der aktiven Variante nichts. Der
Vorschlag lässt sich vorher mit **Anhören** prüfen.

Derselbe Bereich enthält die Werkzeuge für Revisionen. Ein gespeicherter Entwurf merkt sich
den aktuellen Bereich und hilft nach einem Absturz. Mit **Laden** wird der gespeicherte
Bereich in den Editor übernommen. Änderungen am Projekt werden automatisch gespeichert.

## 8. Loop-Variante erzeugen

Über **Loop** im Kopfbereich lässt sich aus einer Quelle eine Loop-Variante bauen. Wähle
zuerst eine Quelle aus.

1. **Crossfade (Frames)** setzen. Der Wert 0 bedeutet kein Überblenden. Ein sinnvoller
   Startwert ist etwa eine Viertelhundertstel Sekunde, die Anwendung trägt diesen Wert beim
   Öffnen ein.
2. **Vorschlag berechnen** schätzt einen passenden Bereich. Start, Ende und Crossfade werden
   eingetragen. Daneben stehen Kennwerte zur Naht und Warnungen, zum Beispiel wenn der
   Ausschnitt zu kurz ist.
3. Wahlweise Start, Ende und Crossfade von Hand anpassen. Änderst du Start, Ende oder
   Crossfade, werden die Kennwerte des letzten Vorschlags ungültig und ausgeblendet;
   berechne den Vorschlag erneut, wenn du die Nahtwerte für die geänderten Einstellungen
   sehen willst.
4. **Basisname** und optional **Prefix** setzen.
5. **Als neue Variante rendern** erzeugt die Loop-Variante. Sie erscheint in der Liste rechts
   wie jede andere Variante und ist ungeprüft (Entscheidung `unreviewed`). Das Original
   bleibt unverändert.

Eine Prüfung auf sinnvolle Wiederholbarkeit im Höreindruck findet nicht statt. Die Qualität
muss immer gehört werden. Ist der Ausschnitt zu kurz für die gewählte Überblendung, lehnt die
Anwendung den Render ab und meldet den Grund.

## 9. Exportieren

Sind Varianten angenommen, zeigt die Schaltfläche **Export** unten rechts die Zahl der
exportbereiten Varianten. Ohne angenommene Variante bleibt sie gesperrt.

Im Exportfenster legst du Zieltyp und Modus fest.

- **Ordner** schreibt die Dateien in einen gewählten Ordner.
- **ZIP** schreibt alles in eine ZIP-Datei. Der Name muss auf `.zip` enden, vor `.zip`
  1 bis 251 Zeichen lang sein und darf nicht mit einem Punkt beginnen. Verboten sind
  `\ / : * ? " < > |` und Steuerzeichen.
- **Verwaltet** schreibt nur freigegebene Paare aus Sound und zugehöriger Beschreibungsdatei
  in ein Ziel und führt ein Manifest. Ein getrenntes Arbeitsverzeichnis nimmt frühere Fassungen
  auf. Das Arbeitsverzeichnis muss auf demselben Laufwerk liegen und darf nicht mit dem Ziel
  identisch sein.

Als Modus stehen **Voll** und **Delta** bereit. Delta schreibt nur, was sich seit dem letzten
Export geändert hat. **Voll** erzeugt bei Ordnern und ZIP einen vollständigen neuen Lauf mit
allen ausgewählten Varianten, auch wenn sie unverändert sind. Bei einem verwalteten Ziel
bleiben unveränderte Dateien an ihrem Platz; ein Lauf ohne Änderungen meldet das. Bei einem
verwalteten Ziel erscheint eine Liste mit Hinweisen, die vor dem Export bestätigt werden muss.
Fremde Dateien werden weder übernommen noch überschrieben.

Der Ablauf ist immer derselbe.

1. Ziel wählen. Bei verwaltetem Ziel zusätzlich das Arbeitsverzeichnis.
2. **Vorschau** erzeugt eine Liste der Dateien und der blockierten Einträge. Blockierte
   Einträge werden nicht exportiert. Der Grund steht jeweils am Eintrag.
3. **Export bestätigen** schreibt die Dateien. Die Anwendung meldet danach die Zahl der
   geschriebenen Dateien und den Verifikationsstatus. Bei einem verwalteten Ziel meldet sie
   außerdem, wie viele Dateien unverändert waren.

Ändert sich die Auswahl oder eine Exporteinstellung (Zieltyp, Modus, Ziel, ZIP-Name,
Arbeitsverzeichnis) zwischen Vorschau und Bestätigung, ist die Vorschau ungültig und muss
erneuert werden. Eine zu diesem Zeitpunkt noch laufende Vorschau wird verworfen. Ein Export
ohne gültige Vorschau ist nicht möglich.

## 10. Export prüfen

Jeder Export lässt sich später erneut prüfen. Die Anwendung vergleicht dazu die Dateien mit dem
gespeicherten Manifest. Bei jeder Abweichung nennt sie das betroffene Element und einen
Fehlercode. Ein Export gilt nur dann als verifiziert, wenn alle Prüfungen bestanden sind.

Fällt der Rechner während eines Exports aus, bleibt das Ziel in einem unterbrochenen
Zustand. Ein neuer Export an dasselbe Ziel wird abgelehnt. Wird der Export erneut bestätigt,
meldet die Anwendung den unterbrochenen Lauf. Unabhängig davon öffnet **Wiederherstellung** im
Aktionsbereich den Exportdialog; dieser Einstieg funktioniert auch dann, wenn keine Variante
mehr akzeptiert ist. Ziel und Zieltyp wählen und **Unterbrochenen Export prüfen** anklicken.
Die Anwendung prüft den Lauf dann lesend; ist einer vorhanden, erscheinen die
Wiederherstellungsoptionen. Bei einem verwalteten Ziel muss auch das Arbeitsverzeichnis gewählt
werden.

Bei einem verwalteten Ziel gibt es zwei Entscheidungen:

- **Unterbrochenen Export abschließen** übernimmt einen gültigen veröffentlichten Stand.
  Unvollständige oder abweichende Dateien werden nicht überschrieben.
- **Unterbrochenen Export zurückrollen** verwirft den unterbrochenen Lauf. Sofern zuvor ein
  vollständiger Bestand veröffentlicht war, werden dessen Paare und Manifest wiederhergestellt;
  neue Teilbytes bleiben privat gesichert.

Bei Ordnern und ZIP heißt die Aktion **Unterbrochenen Export auflösen**. Die Anwendung prüft
den tatsächlichen Zustand: Sie übernimmt einen gültigen veröffentlichten Stand, veröffentlicht
ein vollständig vorbereitetes Staging, wenn die ursprüngliche Freigabe noch gilt, oder
verwirft einen Lauf ohne nutzbares Staging. Hat sich die Freigabe geändert, wird das Staging
nicht veröffentlicht. Die Anwendung meldet das; für Ordner und ZIP bietet sie dann
**Unterbrochenen Export verwerfen** an, alternativ die Freigabe wiederherstellen und erneut
auflösen. Bei einem verwalteten Ziel steht dafür **Unterbrochenen Export zurückrollen** zur
Verfügung. Nach jeder Wiederherstellung ist eine neue Vorschau nötig. Bei einem verwalteten
Ziel müssen Ziel und Arbeitsverzeichnis mit dem unterbrochenen Lauf übereinstimmen. Kann der
Zustand nicht anders aufgelöst werden, meldet die Anwendung das und lässt die Dateien
unverändert.

## 11. Projekt schließen und wieder öffnen

**Projekt schließen** steht im Kopfbereich. Die Anwendung kehrt zum Startbildschirm zurück.
Schlägt das Schließen fehl, bleibt das Projekt geöffnet und die Anwendung meldet den Fehler.
Mit **Vorhandenes Projekt öffnen** kommen alle Quellen, Varianten, Entscheidungen und
Entwürfe zurück. Es geht nichts verloren.

Änderungen werden automatisch gespeichert. Nach einem Absturz hilft der Projektwiederaufbau.
Sind Daten beschädigt oder unklar, meldet die Anwendung das offen und verweigert den Export
dieser Dateien, anstatt fehlerhafte Dateien zu schreiben. Der restliche Stapel läuft weiter.

## 12. Aufträge und Namen

Über **Aufträge** im Kopfbereich kannst du zusätzliche Angaben zu den Quellen einlesen. Die
Quelle kann JSON, TXT oder Markdown sein. Jede Zeile hat eine Kennung und einen Basisnamen.
Optional kommen eine Sollzahl und ein Geltungsbereich hinzu.

**Vorschau** prüft den Text und zeigt die erkannten Zeilen. **Übernehmen** speichert den
Katalog. Gibt es Warnungen, müssen diese zuerst bestätigt werden. Änderst du den Text nach
einer Vorschau, wird diese ungültig; prüfe den geänderten Text erneut, bevor du übernimmst.
Nach erfolgreichem Übernehmen wird die Vorschau ebenfalls ungültig; für einen weiteren
Import prüfst du den Text erneut.

Unter **Aufträge** stehen die Sollzahlen neben den bisherigen Entscheidungen. Fehlt etwas,
steht die Zahl der fehlenden Varianten daneben und macht auf eine Lücke aufmerksam.

Im Bereich **Aufträge** im Kopfbereich ist der Katalog nach dem Übernehmen aufbewahrt.
Zuordnungen der Quellen lassen sich dort einsehen und von Hand ändern. Auch mehrdeutige
oder noch nicht zugeordnete Quellen lassen sich durch Eingabe der gewünschten
Auftragskennung manuell zuordnen. Die Zuordnung ist ausdrücklich manuell. Eine erkennende
oder generierende Zuordnung von Namen gibt es nicht.

Ein Namenspräfix lässt sich beim Rendern im Editor unter **Präfix** setzen.

## 13. Grenzen

- **Qualität.** Die automatische Erkennung ist ein Vorschlag. Es gibt noch keine echte
  Kalibrierung auf deine Aufnahmen und keine Messung, ob eine Variante klingt. Das Hören
  bleibt bei dir.
- **Automatischer Export.** Es gibt keinen automatischen Export. Jeder Export braucht eine
  Vorschau und deine Bestätigung.
- **KI.** Eine KI-Quellentrennung ist nicht freigegeben und bleibt abgeschaltet. Es gibt kein
  Modell. Der Bereich ist vorbereitet, damit später eine Freigabe ohne Umbau möglich wird.
- **Dateigrößen und Längen.** Quellen mit mehr als 16 GiB werden mit `SOURCE_SIZE_LIMIT`
  abgelehnt, Audiospuren über 30 Minuten mit `DECODE_LIMIT`. Mehr als 500 Dateien in einem
  Import werden mit `TOO_MANY_FILES` abgelehnt.
- **Netzwerk und Speicherorte.** Netzpunkte, Verknüpfungen und alternative Datenströme werden
  nicht importiert. Das Projekt bleibt auf dem lokalen Laufwerk.
- **Formate.** Nur Formate, die FFmpeg lesen kann. Ist die Audiospur mehrdeutig, bittet die
  Anwendung um Auswahl einer Spur.
- **Konflikte.** Wird eine Datei verändert oder gleichzeitig bearbeitet, meldet die Anwendung
  einen Konflikt und überschreibt nichts. Beim Sammelvorgang bleiben die übrigen Varianten
  unberührt.
- **Qualitätswarnungen.** Warnungen sind Hinweise auf Auffälligkeiten, keine Garantie und
  keine Fehlermeldung. Wer sie bestätigt, übernimmt die Entscheidung selbst.
- **Status des Werkzeugs.** Dies ist ein privates Entwicklungsprojekt. Die Lizenzprüfung der
  Abhängigkeiten steht noch aus. Siehe `README.md` und `docs/BUILD.md`.

## 14. Wenn etwas schiefgeht

Die Anwendung meldet Fehler sofort und verständlich. Häufige Fälle.

- **Datei wird nicht gelesen.** Format wird nicht unterstützt oder die Spur ist mehrdeutig.
  Erst die richtige Audiospur wählen, dann erneut importieren.
- **Quelle geändert.** Im Kopiermodus kann das nicht passieren. Im Referenzmodus muss die
  Quelle unverändert an ihrem Ort bleiben.
- **Export blockiert.** In der Vorschau stehen die blockierten Einträge mit Grund. Ursache
  beheben, zum Beispiel Warnungen bestätigen oder unzulässige Namen ändern, dann erneut
  ansehen und exportieren.
- **Konflikt beim Sammelvorgang.** Die Meldung nennt die betroffenen Varianten. Aktualisiere
  die Liste und wiederhole die Entscheidung für diese Varianten.
- **Stapel unterbrochen.** Nach dem Neustart bei **Stapelverlauf** öffnen und mit
  **Wiederholen** fortsetzen. Fertige Quellen bleiben erhalten.
- **Absturz beim Export.** Das Ziel erneut wählen, die Vorschau erneuern und den Export
  bestätigen. Meldet die Anwendung einen unterbrochenen Export, wähle bei Ordnern und ZIP
  **Unterbrochenen Export auflösen**; die Anwendung übernimmt einen gültigen veröffentlichten
  Stand, veröffentlicht ein vollständig vorbereitetes Staging bei weiterhin gültiger Freigabe
  oder verwirft einen Lauf ohne nutzbares Staging. Hat sich die Freigabe geändert, meldet die
  Anwendung das und bietet für Ordner/ZIP **Unterbrochenen Export verwerfen** an. Steht keine
  akzeptierte Variante mehr zur Verfügung, öffne **Wiederherstellung**, wähle Ziel (und bei
  verwalteten Zielen zusätzlich das Arbeitsverzeichnis), klicke **Unterbrochenen Export prüfen**
  und löse den angezeigten Lauf auf. Bei einem verwalteten Ziel wähle
  **Unterbrochenen Export abschließen** (übernimmt einen gültigen veröffentlichten Stand) oder
  **Unterbrochenen Export zurückrollen** (verwirft den unterbrochenen Lauf und stellt den
  zuvor veröffentlichten Bestand samt Manifest wieder her); Ziel und
  Arbeitsverzeichnis müssen mit dem unterbrochenen Lauf übereinstimmen. Danach die Vorschau
  erneut erneuern.

## 15. Tastatur

Die Tastenkürzel gelten im Editor, wenn kein Eingabefeld fokussiert und kein Dialog geöffnet ist. Ein geöffneter Dialog sperrt die globalen Tastenkürzel unabhängig davon, wo der Fokus liegt.

| Taste | Wirkung |
|---|---|
| Leertaste | Wiedergabe pausieren oder fortsetzen |
| Pfeil unten / rechts | nächste Variante auswählen |
| Pfeil oben / links | vorherige Variante auswählen |
| Escape | Wiedergabe stoppen; in einem geöffneten Dialog den Dialog schließen, sofern der Dialog nicht gerade gesperrt ist |
| A | aktive Variante akzeptieren, sofern Entscheidung nicht `accepted` und alle Warnungen bestätigt |
| D | aktive Variante ablehnen, sofern Entscheidung nicht `rejected` |
| S | aktive Variante zurückstellen |

In Buttons lösen Leertaste und Enter die Schaltfläche aus, nicht die Wiedergabe. Die Kürzel
A, D und S greifen auch dann, wenn ein Button den Fokus hat; ein geöffneter Dialog sperrt sie jedoch.
Gedrückt gehaltene Leertaste, A, D und S lösen nur einmal aus; die Pfeilnavigation darf sich
wiederholen.
