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
- Auswirkung: Die bestehende private Installation `../Foley Sound Studio` (r2, Commit `f07c5d388131647984a6935f54d892a72d903959`, Paket `out/Studio-Windows-x64-r2`) bleibt unverändert erhalten. Der geprüfte neue Entwicklungsbuild liegt unter `../Studio-Test-20261215-221717`, Laufzeit-Commit `2a4cdb5b3e27a4152d76226e4286c66729ea240c`; das Paket `out/Studio-Windows-x64-20261215-221717` hat die Manifest-Prüfsumme `2c270b295810d8e55231083d748aaa18519dabfab0c657347c4ced3491539afc` (SHA-256). Es gibt keinen MSI- oder Store-Weg und keine automatische Aktualisierung. Ein Code-Signatur-Schritt, Deinstallation und Rollback über mehrere Versionen fehlen. Lizenz- und Drittanbieterprüfung stehen aus, das Paket ist keine Freigabe.

## ADR-005 Eigene Canvas-Wellenform statt wavesurfer.js

- Status: akzeptiert als Abweichung (Privatentwicklung, keine Freigabe)
- Kontext: `wavesurfer.js` 7.11.1 ist weiterhin als Dev-Abhängigkeit gelistet. Die Wiedergabe soll über ein einzelnes HTML-Audioelement laufen, damit der Produkt-E2E-Test `HTMLMediaElement.play`, `duration` und `currentTime` beobachten kann. Die Wellenform muss Auswahlbereich, Kantenziehen und Peaks aus dem Controller anzeigen, ohne dass eine zweite Audiomaschine entsteht.
- Entscheidung: Die Wellenform im Editor wird auf einem Canvas selbst gezeichnet. Peaks kommen aus dem Python-Controller. Die Wiedergabe nutzt ein eigenes `Audio`-Objekt. `wavesurfer.js` wird nicht importiert.
- Auswirkung:
  - Weniger bewegliche Teile und ein Playback-Pfad, der zu Sequenz, Endlos und Loop passt.
  - Der E2E-Test kann Fortschritt und Play-Aufrufe ohne Ersatz-Audiosenke prüfen.
  - Eigene Pflege von Zeichnen, Skalierung, DPI und Kanteninteraktion. Keine Wellenform-Bibliothek für spätere Effekte oder Multispur.
  - Die ungenutzte Dev-Abhängigkeit `wavesurfer.js` steht noch in `package.json` und gehört in die offene Lizenz- und Drittanbieterprüfung.
