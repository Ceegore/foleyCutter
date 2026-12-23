# Bedienung

Englische Fassung: `USER_GUIDE.md`.

Diese Anleitung führt dich durch Foley Sound Studio, von der Aufnahme bis zu den fertigen
Dateien. Sie gilt für den aktuellen Entwicklungsstand. Nichts wird von selbst angenommen oder
exportiert.

Der Weg in Kurzform:

1. Projekt anlegen und Videos oder Audiodateien importieren.
2. **Ereignisse erkennen** lassen. Aus jedem gefundenen Klang wird eine Variante (ein Clip).
3. Rechts durchhören und mit **A**, **D** oder **S** entscheiden.
4. Wo nötig den Schnitt in der Wellenform nachziehen.
5. Die angenommenen Varianten exportieren.

Das Fenster hat drei Spalten: links **Import** und die **Quellen**, in der Mitte den Editor mit
der Wellenform, rechts die **Varianten**. Oben liegen **Aufträge**, **Stapel**, **Loop** und
**Projekt schließen**, unten die Zählerleiste mit **Export**.

## Installieren und erster Start

Lade `Foley-Sound-Studio-Setup-<Version>.exe` von der
[Release-Seite](https://github.com/Ceegore/foleyCutter/releases/latest) und starte sie. Das
Setup installiert nur für dein Benutzerkonto, ohne Administratorrechte, in der Voreinstellung
nach `%LOCALAPPDATA%\Programs\Foley Sound Studio`, und trägt **Foley Sound Studio** ins
Startmenü ein. Das Setup ist nicht signiert; Windows zeigt deshalb unter Umständen „Der
Computer wurde durch Windows geschützt“: **Weitere Informationen**, dann **Trotzdem ausführen**.

**FFmpeg.** Die Anwendung liest Video- und Audiodateien mit FFmpeg, einem eigenen, freien
Programm, das nicht im Setup enthalten ist. Wenn du es noch nicht hast, installiere es, zum
Beispiel in einem Terminal mit `winget install Gyan.FFmpeg`, oder lade einen Windows-Build von
ffmpeg.org und entpacke ihn.

Beim ersten Start sucht die Anwendung `ffmpeg.exe` und `ffprobe.exe`: in einem Ordner `ffmpeg`
neben der Anwendung, in den Ordnern aus `PATH`, in den Ordnern von winget, Scoop und Chocolatey
und in `C:\ffmpeg`. Findet sie beide, startet sie ohne Rückfrage. Sonst erscheint **FFmpeg wird
benötigt**:

- **Ordner wählen …**: den Ordner angeben, in dem beide Programme liegen (meist der Ordner `bin`
  des entpackten FFmpeg).
- **Erneut suchen**: die Suche wiederholen, nachdem du FFmpeg installiert hast.
- **Beenden**: die Anwendung schließen.

Die Anwendung merkt sich, welches FFmpeg sie benutzt, weil jeder Clip festhält, mit welchem
FFmpeg er gelesen wurde. Ändern sich diese Dateien später, etwa durch ein Update, meldet sie
**FFmpeg hat sich geändert** und fragt, ob die jetzt vorhandenen Dateien verwendet werden
sollen. Ein anderes FFmpeg wählst du selbst in den **Einstellungen** (siehe unten).

Zum Entfernen **Installierte Apps** in den Windows-Einstellungen benutzen oder
`Uninstall Foley Sound Studio.exe` im Installationsordner. Einstellungen und Projekte bleiben
erhalten.

Entwickler können die Anwendung auch aus dem Quelltext starten; siehe `BUILD.md`.

## 1. Projekt vorbereiten

Starte die Anwendung. Auf dem Startbildschirm hast du folgende Möglichkeiten.

- **Neues Projekt anlegen**: Der gewählte Ordner muss leer sein oder ein neuer Unterordner.
- **Vorhandenes Projekt öffnen**: öffnet einen bestehenden Projektordner.
- **Zuletzt geöffnet**: Ein Klick öffnet das Projekt wieder. Das Kreuz daneben nimmt nur den
  Eintrag aus der Liste, das Projekt bleibt erhalten.

Alle Daten bleiben im Projektordner auf deinem Rechner.

### Einstellungen

Die Anwendung startet auf Englisch, oder auf Deutsch, wenn Windows auf Deutsch eingestellt ist.
Der Zahnrad-Knopf auf dem Startbildschirm und im Kopf des Projekts öffnet die
**Einstellungen**, dort wählst du unter **Sprache** zwischen **English** und **Deutsch**. Die
Änderung gilt sofort und wird gemerkt. Meldungen, die schon auf dem Bildschirm stehen, können
bis zur nächsten Aktion in der bisherigen Sprache bleiben.

Ist die Verarbeitung in dem Moment beschäftigt, weist die Anwendung darauf hin, dass ihre
Meldungen bis zum Neustart in der bisherigen Sprache bleiben können.

**FFmpeg.** Unter der Sprache zeigen die Einstellungen, welches FFmpeg die Anwendung benutzt:
die Version und die Pfade von `ffmpeg.exe` und `ffprobe.exe`. In der installierten Anwendung
wählst du mit **Ändern …** einen anderen Ordner, in dem beide Programme liegen. Die Anwendung
prüft sie und meldet dann, dass das neue FFmpeg nach einem Neustart gilt; **Jetzt neu starten**
startet sofort neu (ein offenes Projekt wird geschlossen, es geht nichts verloren), oder du
arbeitest weiter und die Änderung gilt ab dem nächsten Start. Liegen in dem Ordner nicht beide
Programme oder sind die Dateien kein FFmpeg, sagt die Anwendung das und behält das bisherige.
Läuft die Anwendung aus dem Quelltext, legt die Entwicklungsumgebung das FFmpeg fest; es wird
dann nur angezeigt.

## 2. Quellen importieren

Im linken Bereich **Import** gibt es drei Wege.

- **Dateien wählen…** für einzelne oder mehrere Dateien.
- **Ordner wählen…** nimmt alle Mediendateien des Ordners und seiner Unterordner.
- Dateien oder Ordner aus dem Explorer ins Fenster ziehen. Das geht nicht, solange ein Dialog
  offen ist.

Unterstützt werden diese Formate.

| Art | Endungen |
|---|---|
| Video | mp4, m4v, mov, mkv, webm, avi, mts, m2ts |
| Audio | wav, flac, mp3, ogg, opus, m4a, aac, aif, aiff |

Zwei Kästchen bestimmen, wie importiert wird.

- **Nur referenzieren statt kopieren** (normalerweise aus): Das Original bleibt an seinem Ort
  und darf danach nicht verschoben oder geändert werden. Ohne Häkchen wird die Datei ins
  Projekt kopiert und geprüft.
- **Vor dem Import Vorschau anzeigen** (normalerweise an): zeigt erst Größe, Länge, Tonspuren
  und Fehler je Datei.

In der Vorschau wählst du bei Dateien mit mehreren Tonspuren die richtige Spur aus. Ohne
Auswahl wird die erste verwendet. Mit **Importieren** (beim Referenzieren **Referenzieren**)
bestätigst du, mit **Abbrechen** verwirfst du die Auswahl.

Jede Quelle steht danach unter **Quellen** mit Kanälen und Länge. Ein Klick wählt sie aus. Ein
Warnzeichen an der Quelle weist auf eine Besonderheit hin; der Text erscheint beim
Darüberfahren.

| Hinweis beim Import | Bedeutung |
|---|---|
| Mehrere Tonspuren – die erste wird verwendet | Prüfe, ob das die richtige Spur ist. |
| Mehr als zwei Kanäle – wird zu Stereo gemischt | Die Mischung ist Grundlage aller Schnitte. |
| Der Ton beginnt später als das Bild | Zeiten zählen ab Tonbeginn, nicht ab Bildbeginn. |
| Lücken in der Tonspur wurden mit Stille gefüllt | Die Zeiten passen weiter zum Bild. |
| Lücken in der Tonspur – Zeiten können vom Bild abweichen | Beim Vergleich mit dem Bild nachprüfen. |
| Ton kürzer als angegeben – Datei ist vermutlich unvollständig | Original prüfen, ggf. neu kopieren. |
| Beschädigte Stellen wurden übersprungen | An den Stellen kann Ton fehlen. |
| Unvollständiger WAV-Kopf – Aufnahme wurde vermutlich abgebrochen | Ende der Aufnahme prüfen. |
| Bereits bekannte Quelle – neu verknüpft | Die Datei war schon im Projekt. |

## 3. Automatische Erkennung nutzen

Nach dem Import erscheint links **Nächster Schritt: Klänge finden**. Wähle ein **Profil** und
klicke **Ereignisse erkennen**. Die Zahl im Knopf sagt, wie viele neue Quellen bearbeitet
werden. Die Varianten erscheinen nach und nach rechts in der Liste.

### Stapelverarbeitung

Willst du die Quellen selbst zusammenstellen, etwa um sie mit anderem Profil noch einmal zu
erkennen, öffne oben **Stapel**.

1. Unter **Neuen Stapel anlegen** das **Profil** wählen.
2. Quellen ankreuzen, oder **Alle auswählen**. Höchstens 500 Quellen je Stapel.
3. **Stapel starten** drücken.

Der Stapel läuft im Hintergrund weiter, auch wenn du den Dialog schließt. Am Knopf **Stapel**
steht der Fortschritt, am Ende erscheint eine Meldung. Unter **Aktiver Stapel** siehst du je
Quelle den Status und die Zahl der Varianten.

- **Pausieren** und **Fortsetzen** halten den Stapel an und lassen ihn weiterlaufen.
- **Abbrechen** beendet ihn endgültig. Fertige Varianten bleiben erhalten.
- **Wiederholen** startet fehlgeschlagene oder unterbrochene Quellen erneut.

Ein Problem mit einer Quelle hält die übrigen nicht auf. Frühere Stapel findest du unter
**Stapelverlauf**; ein Klick öffnet den Stand.

Erkennst du dieselbe Quelle noch einmal, entstehen völlig gleiche Schnitte nicht doppelt.

### Was die Erkennung tut

Die Erkennung sucht, wo in der Aufnahme Klang ist und wo nur der Raum zu hören ist. Aus
jedem Klang wird eine Variante: mit etwa 5 ms Vorlauf vor dem Einsatz, dem vollständigen
Ausklang bis zurück zum Raumpegel und kurzen Fades (2 ms ein, 5 ms aus), damit die Kanten
nicht klicken. Ein Klang bleibt ganz, egal wie lang er ist. Die Varianten sind WAV, PCM24,
48 kHz mit den Kanälen der Quelle.

Das Profil legt fest, was als *eine* Geste gilt.

| Profil | Zusammengefasst wird, was näher liegt als | Gedacht für |
|---|---|---|
| **Impuls** | 40 ms | einzelne Klicks, Tasten, schnelle Schläge |
| **Allgemein** | 150 ms | Schritte (Ferse und Ballen bleiben ein Schritt), Griffe, Türen |
| **Ereignis** | 350 ms | längere Gesten, Phrasen, Abläufe aus mehreren Teilen |
| **Textur** | – | gleichmäßige Flächen (Regen, Stoff, Raumton) als Grundlage für Loops |

Klingen zwei Ereignisse ineinander (ein Schlag fällt in den Ausklang des vorigen), wird
kurz vor dem zweiten Anschlag getrennt. Solche Varianten tragen die Warnung
**Fade liegt im Klang – Anfang und Ende prüfen**; hier lohnt genaues Hinhören.

Grenzen, die du kennen solltest.

- Ein Ereignis muss etwa 10 dB über dem Raumpegel liegen. Was leiser ist, wird nicht
  vorgeschlagen; schneide es von Hand.
- Hebt sich nichts vom Raum ab, entsteht keine Variante. Die Quelle zählt dann als
  **Ohne einzelne Ereignisse**. Das ist kein Fehler. Bei einer durchgehend gleichmäßigen,
  lauten Aufnahme ist das Profil **Textur** das richtige.
- Eine einzelne Variante ist höchstens 5 Minuten lang, die Quelle höchstens 60 Minuten.
- Die Erkennung ist ein Vorschlag und ersetzt kein Anhören. Sie wurde an synthetischen
  Aufnahmen mit bekannten Ereignissen geprüft, nicht an deinem Material.

## 4. Varianten anhören

Rechts unter **Varianten** stehen die Varianten aller Quellen. Jede Zeile zeigt den Namen, eine
kleine Wellenform, die Länge und hinter **@** die Position in der Quelle. Die kleine Wellenform
ist auf den eigenen Spitzenpegel gezogen: Sie zeigt die Form, nicht die Lautstärke.

### Schnell durchhören

- **Automatisch abspielen** (an): Eine Variante spielt, sobald du sie auswählst.
- **Nach Entscheidung weiter** (an): Nach Annehmen, Ablehnen oder Zurückstellen ist sofort die
  nächste Variante gewählt.
- **Pfeil unten/oben** wechselt die Variante, auch über den Seitenrand hinaus.
- **Zurücknehmen** oder **Strg+Z** nimmt die letzte Entscheidung zurück.

Damit reicht meist: hören, **A**, **D** oder **S** drücken, weiter hören.

Beim Auswählen springt der Editor zur Quelle der Variante, markiert ihren Bereich und zoomt
mit etwas Umfeld darauf.

### Weitere Wege

- Der Wiedergabeknopf in der Zeile spielt die Variante, auch wenn das automatische Abspielen
  aus ist.
- Unter dem Editor: **Quelle hören** (bei einem gewählten Bereich nur diesen),
  **Variante hören**, **Wiederholen** (Variante in Schleife), **Pause** und **Stop**.
- **Mit Umfeld hören** (**V**) spielt den Bereich aus der Quelle mit je 0,5 s davor und danach.
  So merkst du, ob Anschlag oder Ausklang abgeschnitten sind.
- **Sequenz** spielt eine Liste einmal durch, **Endlos** wiederholt sie. Sind Varianten
  markiert, spielen die markierten, sonst alle der aktuellen Ansicht (alle Seiten). Abgelehnte
  werden übersprungen. Die Runde beginnt bei der ausgewählten Variante.

Während einer Sequenz folgt die Auswahl der Wiedergabe: **A**, **D** und **S** treffen immer die
Variante, die du gerade hörst.

### Liste filtern und suchen

Die Reiter **Alle**, **Offen**, **Angenommen**, **Abgelehnt**, **Zurückgestellt** und
**Mit Warnung** filtern die Liste, das Suchfeld sucht in Name und Quelle. Darunter stehen die
Zähler. Ab 200 Varianten blätterst du unten mit **Zurück** und **Weiter**.

## 5. Entscheidungen treffen

Jede neue Variante ist **Ungeprüft**. Nach dem Hören entscheidest du.

| Knopf | Taste | Wirkung |
|---|---|---|
| **Annehmen** | A | wird exportiert |
| **Ablehnen** | D | wird nicht exportiert, bleibt aber in der Liste |
| **Zurückstellen** | S | noch offen, wird nicht exportiert |

Die Knöpfe gibt es in jeder Zeile der Liste und unter dem Editor für die gewählte Variante. Du
kannst eine Entscheidung jederzeit ändern. Ob du wirklich gehört hast, prüft die Anwendung
nicht; die Entscheidung ist deine Erklärung.

### Warnungen

Eine saubere Variante hat keine Warnung, du kannst sie direkt annehmen. Hat sie Warnungen,
musst du jede abhaken, bevor **Annehmen** möglich ist. **Alle** hakt alle Warnungen einer
Zeile ab, die Taste **B** die der gewählten Variante. Die Häkchen gelten nur für den aktuellen
Stand: Nach einer Änderung am Schnitt prüfst du neu.

| Warnung | Bedeutung | Was du prüfst |
|---|---|---|
| Fade liegt im Klang – Anfang und Ende prüfen | Ein Fade oder Schnitt greift in Nutzsignal. | **V** drücken; ggf. Kante verschieben oder Fade kürzen. |
| Quelle ist an der Aussteuerungsgrenze – auf Verzerrung prüfen | Die Aufnahme erreicht Vollaussteuerung. | Auf Kratzen und Verzerrung hören; sonst ablehnen. |
| Gleichspannungsanteil (DC-Offset) vorhanden | Das Signal liegt nicht mittig. | Auf Klicks hören; ggf. **DC-Offset entfernen**. |
| Mono-Mischung löscht Teile des Klangs aus | Die Kanäle arbeiten gegeneinander. | Bei **Kanäle** auf **Native** bleiben. |
| Sehr leise | Nach dem Rendern ist kaum Pegel da. | Ist der richtige Bereich gewählt? Ggf. **Peak-Ziel**. |
| Extrem kurz | Der Schnitt ist nur wenige Samples lang. | Bereich verlängern oder ablehnen. |
| Loop-Naht anhören | Steht an jedem Loop. | Mit **Wiederholen** mehrere Durchläufe hören. |
| Peak-Ziel nicht erreicht (Anhebung auf +12 dB begrenzt) | Die Variante ist leiser als gewünscht. | Pegel für dich akzeptabel? |
| Wurde abgesenkt, um Übersteuerung zu vermeiden | Der ganze Clip ist etwas leiser. | Kurz hören; bei Verzerrung die Quelle prüfen. |

Warnungen sind Hinweise, kein Urteil über den Klang. Auch eine Variante ohne Warnung kann
unbrauchbar sein.

### Mehrere Varianten gleichzeitig

1. Zeilen ankreuzen oder **Alle gefilterten** wählen. **Leeren** entfernt die Markierungen.
2. **Annehmen**, **Ablehnen** oder **Zurückstellen** über der Liste drücken.
3. Im Bestätigungsfeld **Bestätigen** oder **Abbrechen**.

Zum gemeinsamen Annehmen müssen alle Warnungen der markierten Varianten abgehakt sein. Danach
steht da, wie viele übernommen, übersprungen oder in Konflikt geraten sind. **Rückgängig** nimmt
die letzte Sammelaktion zurück und meldet je Variante, ob das geklappt hat.

## 6. Einzelne Ausschnitte schneiden und rendern

### Schnitt einer Variante nachziehen

1. Variante auswählen. Ihr Bereich ist in der Wellenform markiert.
2. Kante mit der Maus ziehen, oder mit den Tasten verschieben: **Q**/**W** schiebt den Start
   1 ms früher/später, **E**/**R** das Ende. Mit **Umschalt** sind es 10 ms.
3. Mit **V** (**Mit Umfeld hören**) oder der Leertaste prüfen. Solange **Geändert, noch nicht
   gerendert** dasteht, hörst du den neuen Bereich aus der Quelle, ohne Fades.
4. **Schnitt aktualisieren** (**U**) drücken.

Die Variante behält ihren Namen und bekommt eine neue Fassung. Die neue Fassung ist
**Ungeprüft**: Hör sie an und entscheide neu. **Grenzen zurücksetzen** verwirft die Änderung,
solange du noch nicht aktualisiert hast.

### Neue Variante schneiden

1. Quelle auswählen und in der Wellenform einen Bereich aufziehen.
2. Wenn du willst, **Präfix** und **Basisname** eintragen. Ohne Basisname heißt die Variante
   nach dem zugeordneten Auftrag, sonst nach der Quelldatei, zum Beispiel `tuer_v003.wav`.
3. **Variante rendern**.

Das Original wird nie verändert. Ein Schnitt darf höchstens 5 Minuten lang sein.

**Bereich aufheben** unter der Wellenform entfernt den Bereich, **Auf letzte Variante** holt den
zuletzt neu gerenderten Ausschnitt zurück. **Variante abwählen** (neben **Zurückstellen** unter
dem Editor) hebt nur die Wahl der Variante auf; der Bereich bleibt markiert.

### Wellenform bedienen

- Ziehen auf freier Fläche wählt einen neuen Bereich. **Umschalt** + Ziehen beginnt auch
  innerhalb der Markierung neu.
- Ziehen an einer Kante ändert Start oder Ende, Ziehen in der Mitte verschiebt den Bereich.
- Doppelklick spielt die Quelle ab dieser Stelle.
- **−**, **+** und **Gesamt** oder **Strg** + Mausrad zoomen. Gezoomt verschiebt das Mausrad die
  Ansicht. Die Auswahl ändert sich dabei nicht.
- Hat die Wellenform den Fokus: **+**, **−** und **0** zoomen; gezoomt verschieben die
  Pfeiltasten links/rechts, **Bild auf/ab**, **Pos1** und **Ende** die Ansicht.

### Zeiten eintippen

Die Felder **Start** und **Ende** übernehmen die Eingabe mit **Enter** oder beim Verlassen des
Felds. **Escape** verwirft sie.

| Eingabe | Bedeutet |
|---|---|
| `1.25` oder `1,25 s` | Sekunden |
| `250 ms` | Millisekunden |
| `1:02.5` | Minuten und Sekunden |
| `48000 f` | Frames der Quelle |

Liegt ein neuer Start hinter dem Ende, wandert der ganze Bereich mit gleicher Länge mit.

### Format & Render

Klapp **Format & Render** auf. Die Kopfzeile zeigt die aktuelle Einstellung.

| Feld | Auswahl | Vorgabe von Hand gerendert |
|---|---|---|
| **Container** | WAV, FLAC | WAV |
| **Bit-Tiefe** | PCM16, PCM24 | PCM24 |
| **Sample-Rate** | Native, 48 kHz | 48 kHz |
| **Kanäle** | Native, Mono | Native |
| **DC-Offset entfernen (Mittelwert je Kanal)** | an/aus | aus |
| **Fade-In** | 0–30000 ms | 2 ms |
| **Fade-Out** | 0–30000 ms | 10 ms |
| **Peak-Ziel** | -60 bis -3 dBFS, leer = aus | leer |

- Jede Variante bringt ihre eigenen Einstellungen mit. Was du änderst, wird auch die Vorgabe
  für neu von Hand gerenderte Varianten.
- Änderungen wirken erst mit **Schnitt aktualisieren** oder **Variante rendern**.
- Fades werden in der eingestellten Länge angewendet. Reichen sie in den Klang, bekommt die
  Variante eine Warnung. Ist der Schnitt kürzer als beide Fades zusammen, entfallen sie, ebenfalls
  mit Warnung.
- Das **Peak-Ziel** hebt höchstens um 12 dB an.

## 7. Varianten als Vorschlag ändern

**Schnitt aktualisieren** ersetzt die aktuelle Fassung sofort. Willst du erst vergleichen, nimm
**Vorschläge** (unter **Format & Render**).

1. Variante wählen und im Editor den gewünschten Bereich einstellen.
2. **Vorschläge** öffnen. Unter **Ziel** **Bestehende Variante** wählen (oder **Neue Variante**,
   dann ist der **Basisname** Pflicht).
3. **Vorschlag rendern** und mit **Anhören** prüfen.

Für jeden offenen Vorschlag gibt es drei Möglichkeiten.

- **Übernehmen & annehmen** macht ihn zur aktuellen Fassung und nimmt ihn an. Warnungen
  musst du vorher abhaken.
- **Nur übernehmen** macht ihn zur aktuellen Fassung, sie bleibt ungeprüft.
- **Verwerfen** lässt die bisherige Fassung unverändert.

Bis dahin ändert sich an der Variante nichts.

## 8. Loop-Variante erzeugen

Wähle eine Quelle und öffne oben **Loop**. (Der Knopf **Wiederholen** unter dem Editor spielt
nur die gewählte Variante in Schleife.)

1. **Crossfade (ms, leer = automatisch)** ausfüllen oder leer lassen.
2. **Vorschlag berechnen** sucht den längsten gleichmäßigen Abschnitt (Pegel innerhalb von
   6 dB). Der Crossfade ist automatisch etwa ein Achtel der Länge, zwischen 50 und 500 ms.
3. Die Kennwerte ansehen: **Loop-Länge**, **Sprung an der Naht** (mit der Einschätzung
   **unauffällig** oder **auffällig – bitte anhören**), **Ähnlichkeit Ende/Anfang** und **Pegel**.
4. Unter **Render (neue Variante)** bei Bedarf **Start**, **Ende** und
   **Crossfade (ms, 0 = aus)** anpassen. Dann verschwinden die Kennwerte; rechne neu, wenn du
   sie für die neuen Werte brauchst.
5. **Basisname (Pflicht)** (vorbelegt mit dem Quellnamen) und bei Bedarf **Präfix (optional)**.
6. **Als neue Variante rendern**.

Der Crossfade muss 0 oder kürzer als die Hälfte des Bereichs sein. Loops werden mit 48 kHz
erzeugt. Die Überblendung hält den Pegel in der Naht, auch bei Regen, Stoff oder Raumton. Ob
der Loop gut klingt, hörst nur du: über mehrere Durchläufe mit **Wiederholen** (**L**).

## 9. Exportieren

Unten rechts zeigt **Export** die Zahl der angenommenen Varianten. Exportiert werden alle
angenommenen, unabhängig von Filter und Markierung. Der Knopf ist verfügbar, sobald eine
Variante angenommen ist oder das Projekt schon ein Exportziel hat.

Im Dialog stellst du ein:

- **Zieltyp Ordner**: Jeder Export legt im Ziel einen neuen Unterordner `foley-export-…` an.
- **Zieltyp ZIP**: eine ZIP-Datei mit dem Namen aus **ZIP-Dateiname** (vorbelegt `export.zip`).
  Er muss auf `.zip` enden, darf nicht mit einem Punkt beginnen und weder `\ / : * ? " < > |`
  noch Steuerzeichen enthalten.
- **Zieltyp Verwaltet**: ein Zielordner, der immer den aktuellen Stand deiner freigegebenen
  Sounds enthält. Frühere Fassungen wandern ins **Arbeitsverzeichnis**. Beide Ordner müssen
  auf demselben Laufwerk liegen und dürfen nicht gleich oder ineinander sein.
- **Modus Voll**: alle angenommenen Varianten. **Delta**: nur, was sich seit dem letzten Export
  dorthin geändert hat.

Das Ziel darf nicht im Projektordner liegen. Ziel und Zieltyp des letzten Exports sind schon
eingetragen.

Jede Sounddatei bekommt eine Beschreibungsdatei daneben (`<Name>.provenance.json`), dazu kommt
eine `manifest.json` mit dem Inhaltsverzeichnis des Exports.

So exportierst du:

1. **Ziel wählen**, bei **Verwaltet** auch **Arbeitsverzeichnis wählen**.
2. **Vorschau**. Bei vielen Varianten zählt ein Fortschritt mit; **Vorschau abbrechen** hält an.
3. Die Liste prüfen. Unter **Wird nicht exportiert** steht je Variante der Grund. Bei
   verwalteten Zielen steht unter **Wird aus dem Ziel entfernt**, was nicht mehr freigegeben ist
   (die Dateien bleiben im Arbeitsverzeichnis). **Weitere anzeigen** lädt lange Listen nach.
4. Bei **Verwaltet** **Hinweise verstanden und bestätigt** ankreuzen.
5. **Export bestätigen**. Am Ende stehen die Zahl der Dateien und **verifiziert**.

Gibt es die ZIP-Datei schon, wird nichts überschrieben. Der Dialog bietet mit
**Stattdessen … verwenden** einen freien Namen an.

Änderst du nach der Vorschau Zieltyp, Modus, Ziel, ZIP-Namen, Arbeitsverzeichnis oder die
angenommenen Varianten, brauchst du eine neue Vorschau.

Ein verwalteter Ordner lässt sich auch dann aktualisieren, wenn keine Variante mehr angenommen
ist: So entfernst du zurückgenommene Sounds. Fremde Dateien im Ziel werden weder übernommen
noch überschrieben.

Exportierte Dateien und angenommene Varianten bleiben auch nach einem Programmupdate nutzbar.
In der Vorschau steht dann **mit früherer Programmversion gerendert**.

## 10. Export prüfen

Öffne den Export-Dialog, wähle das Ziel und klicke **Export prüfen**. Geprüft wird

- bei **Ordner** der gerade erzeugte, sonst der neueste Export im Ziel,
- bei **ZIP** die Datei mit dem eingetragenen Namen,
- bei **Verwaltet** der Zielordner.

Das Ergebnis lautet **Alles in Ordnung** oder nennt die Probleme je Datei, etwa **Datei fehlt**
oder **Inhalt wurde verändert**. Zusätzliche Dateien im Ordner werden genannt, sind aber kein
Fehler.

### Unterbrochener Export

Wurde ein Export unterbrochen (Absturz, Stromausfall), prüft die Anwendung das selbst: Unten
erscheint **Wiederherstellung** (nur solange der Export offen ist), und im Export-Dialog steht
beim Ziel **Unterbrochener Export**. Bis das gelöst ist, gibt es dort keine neue Vorschau.

- **Ordner und ZIP**: **Unterbrochenen Export auflösen** schließt ihn ab, wenn die Dateien
  vollständig sind und die Freigabe noch gilt, sonst wird er verworfen. Lässt er sich nicht
  auflösen, erscheint zusätzlich **Unterbrochenen Export verwerfen**.
- **Verwaltet**: **Unterbrochenen Export abschließen** übernimmt den fertigen Stand,
  **Unterbrochenen Export zurückrollen** stellt den vorherigen Bestand wieder her.

Danach machst du eine neue Vorschau.

## 11. Projekt schließen und wieder öffnen

**Projekt schließen** führt zurück zum Startbildschirm. Quellen, Varianten, Entscheidungen und
Aufträge werden laufend gespeichert und sind beim nächsten Öffnen wieder da.

Nicht gespeichert werden: ein Bereich, den du noch nicht gerendert hast, gesetzte Häkchen ohne
anschließendes Annehmen und die Liste für **Zurücknehmen**. Deine Einstellungen (automatisch
abspielen, weiter nach Entscheidung, Profil, Format-Vorgabe, Exportart) merkt sich die
Anwendung.

## 12. Aufträge und Namen

Eine Auftragsliste sagt, welche Sounds du brauchst, wie viele davon und wie sie heißen sollen.
Öffne oben **Aufträge**.

### Liste einlesen

1. Format **JSON**, **TXT** oder **Markdown** wählen und den Text einfügen.
2. **Vorschau** zeigt je Auftrag **Kennung**, **Name**, **Soll** und ob die Zahl **insgesamt**
   oder **je Quelle** gilt. **Hinweise** nennen Zeilen, die nicht verstanden wurden.
3. Gibt es Warnungen, **Warnungen bestätigt** ankreuzen.
4. **Übernehmen**.

Am einfachsten ist TXT mit einem Auftrag pro Zeile:

```
Tür zu, Anzahl: 3
Schritte Kies 8x
TUER-02: Tür auf
```

Markdown geht als Tabelle mit den Spalten `ID`, `Dateiname` und `Anzahl`, JSON als Liste mit
`id`, `filename` und `expected_count`. Ein Import fasst 1 bis 2000 Aufträge. Änderst du den
Text, brauchst du eine neue **Vorschau**.

### Soll und Ist

Die Tabelle **Aufträge** zeigt je Auftrag **Soll**, **Ang.** (angenommen), **Offen** und
**Fehlt**, bei Zählung je Quelle auch eine Zeile pro Quelle.

### Quellen zuordnen

Passt eine Quelle eindeutig zu einem Auftrag (gleicher Name, oder der Auftrag nennt die
Quelldatei), wird sie automatisch zugeordnet, und neue Varianten heißen nach dem Auftrag.
Importiere die Liste also am besten vor der Erkennung. Unter **Zuordnung** siehst du Stand und
Grund.

Von Hand: Zeile anklicken, Kennung eintragen (leer = kein Auftrag), **Zuordnen**. Gibt es schon
Clips dieser Quelle, behalten sie Namen und Auftrag, solange du nicht **Vorhandene Clips
mitnehmen und umbenennen** ankreuzt.

### Namen ändern

Unter **Namenspräfix und einzelne Namen**:

- **Präfix für alle gezeigten Namen**: Präfix eintragen (zum Beispiel `PK_SFX`), **Vorschau**,
  **Anwenden**. Bei mehr als 200 Clips gilt das je Seite.
- **Einzelner Clip**: ohne Präfix **Vorschau**, den Namen unter **Eigener Name** ändern und
  **Umbenennen** (oder **Enter**). Die Variantennummer und die Endung bleiben.
- Lassen sich Namen nicht vergeben, überspringt **Diese auslassen** sie.

## 13. Grenzen

- **Qualität.** Die Erkennung ist ein Vorschlag, die Warnungen sind Hinweise. Wie gut etwas
  klingt, beurteilst du. Erprobt ist die Erkennung an synthetischen Aufnahmen mit bekannten
  Ereignissen, nicht an deinem Material.
- **Längen und Mengen.** Quelle höchstens 60 Minuten und 16 GiB, Schnitt höchstens 5 Minuten,
  höchstens 500 Dateien je Import und 500 Quellen je Stapel. Ein Erkennungslauf übernimmt
  höchstens 1024 Klänge je Quelle. Ordner werden bis 16 Ebenen tief gelesen.
- **Speicherorte.** Netzwerkpfade, Verknüpfungen und alternative Datenströme werden nicht
  importiert.
- **KI.** Eine KI-Quellentrennung gibt es nicht.
- **Stand.** Quellstand unter MIT-Lizenz, ohne fertiges Installationspaket. FFmpeg und FFprobe
  gehören nicht dazu und stehen unter eigenen Lizenzen (siehe `docs/LICENSES.md`).

## 14. Wenn etwas schiefgeht

Meldungen erscheinen unten als Hinweis oder direkt im betroffenen Bereich. Wo es einen
Fehlercode gibt, steht er beim Darüberfahren.

### Import und Erkennung

| Meldung | Was du tust |
|---|---|
| Keine einzelnen Ereignisse gefunden. Bei gleichmäßigem Klang das Profil „Textur“ wählen. | Profil **Textur** probieren oder von Hand schneiden. |
| Die Tonspur ist länger als 60 Minuten. | Die Datei vorher teilen. |
| Die Datei ist größer als 16 GiB. | Datei teilen oder nur den Ton exportieren. |
| Die Datei enthält keine Tonspur. | Richtige Datei wählen. |
| Dieses Dateiformat wird nicht unterstützt. | In WAV oder ein anderes Format aus Abschnitt 2 wandeln. |
| FFmpeg hat zu lange gebraucht. / Das Lesen der Tonspur hat zu lange gedauert. | Andere Last beenden und erneut versuchen, im Stapel mit **Wiederholen**. |
| Zu wenig freier Arbeitsspeicher. | Andere Programme schließen, dann **Wiederholen**. |
| Zu wenig freier Speicherplatz. / Der Datenträger ist voll. | Platz schaffen, dann **Wiederholen**. |
| Die Quelldatei wurde nicht gefunden. / … wurde verändert. | Bei referenzierten Quellen das Original zurücklegen oder neu importieren. |

### Stapel unterbrochen

Oben **Stapel** öffnen, unter **Stapelverlauf** den Stapel mit **Unterbrochen** anklicken und
**Wiederholen**. Fertige Quellen bleiben erhalten. Ein pausierter Stapel läuft mit
**Fortsetzen** weiter. Ein abgebrochener Stapel lässt sich nicht wiederholen; starte dafür
einen neuen.

### Entscheiden und Namen

| Meldung | Was du tust |
|---|---|
| Vor dem Annehmen müssen alle Warnungen bestätigt werden. | Jede Warnung abhaken. |
| Die Variante wurde inzwischen geändert. | Die Liste ist aktualisiert; neu entscheiden. |
| Der neue Schnitt ist gerendert, aber nicht übernommen. | Unter **Vorschläge** übernehmen. |
| Dieser Name ist bereits vergeben. / Der Name ist bereits an einen anderen Clip vergeben. | Anderen Namen oder ein Präfix wählen. |
| Ein unterbrochener Export verwendet diesen Clip unter seinem jetzigen Namen. | Zuerst den Export wiederherstellen (Abschnitt 10). |

### Export blockiert

In der Vorschau steht unter **Wird nicht exportiert** der Grund.

| Grund | Was du tust |
|---|---|
| Die aktuelle Fassung wurde noch nicht angenommen. | Variante hören und annehmen. |
| Nicht bestätigte Warnung: … | Warnung abhaken und erneut annehmen. |
| Gleicher Name wie … / Der Name gehört im Ziel schon zu … | Einen der Clips umbenennen. |
| Die Datei im Ziel wurde seit dem letzten Export verändert. | Die geänderte Datei sichern, dann anderes Ziel wählen. |
| Im Ziel liegt schon eine fremde Datei mit diesem Namen. | Datei wegräumen oder Clip umbenennen. |
| Die Audiodatei hat die Prüfung nicht bestanden. | Schnitt neu rendern und annehmen. |

Weitere Meldungen beim Export:

- **Im Ziel liegt eine fremde oder veränderte manifest.json.** Datei verschieben oder anderes
  Ziel wählen.
- **Dieser Zielordner wird von einem anderen Projekt verwaltet.** Eigenen Ordner wählen.
- **Das Ziel wird gerade von einem anderen Programm benutzt.** Programm schließen (auch
  Explorer-Vorschau oder DAW), erneut versuchen.
- **Die Vorschau ist veraltet.** / **Die Freigabe hat sich geändert.** Neue Vorschau.

### Sonstiges

- **Die Verarbeitung antwortet nicht** oder **ist unterbrochen**: Anwendung neu starten.
- **Die Verarbeitung hat nicht rechtzeitig geantwortet. Das Ergebnis ist unklar**: Liste
  aktualisieren und nachsehen, bevor du es wiederholst.
- **Das Projekt ist in einer anderen Instanz geöffnet**: das andere Fenster schließen.

## 15. Tastatur

Die Kürzel wirken, solange kein Eingabefeld oder Auswahlmenü den Fokus hat und kein Dialog oder
Bestätigungsfeld offen ist. Unter dem Editor steht eine Kurzfassung.

| Taste | Wirkung |
|---|---|
| Leertaste | Pause oder weiter; läuft nichts, die Variante hören (bei geändertem Schnitt den Bereich) |
| Pfeil unten / rechts | nächste Variante |
| Pfeil oben / links | vorherige Variante |
| A / D / S | annehmen / ablehnen / zurückstellen |
| B | alle Warnungen der Variante abhaken oder wieder lösen |
| Q / W | Start 1 ms früher / später |
| E / R | Ende 1 ms früher / später |
| Umschalt + Q, W, E, R | dasselbe in 10-ms-Schritten |
| U | Schnitt aktualisieren |
| V | mit Umfeld hören |
| L | Variante wiederholen (in Schleife hören) |
| Strg+Z | letzte Entscheidung zurücknehmen |
| Escape | Wiedergabe stoppen; in Dialogen den Dialog schließen, wenn nichts läuft |
| Enter | angekreuztes Kästchen mit Fokus umschalten |

Die Leertaste steuert immer die Wiedergabe, auch wenn ein Knopf oder Kästchen den Fokus hat.
Gedrückt gehalten wiederholen sich nur die Pfeiltasten und Q, W, E, R.
