# Licenses and third-party inventory

## License of this project (as of 2026-12-23)

The source code in this repository is released under the **MIT License** (`LICENSE` in the
root folder).

This rests on a technical review, not on legal advice:

- **Own code.** The engine, the desktop app, the scripts and the tests were written for this
  project. The repository contains no third-party source code, no font, no icon set and no
  audio material; the test recordings are generated at run time. The app icon is generated
  from the app's own logo (`scripts/installer/make_icon.py`).
- **Dependencies.** The repository contains no libraries, only the lists of pinned versions
  (`package-lock.json`, `locks/`). Every package named there declares a permissive license
  (MIT, BSD, ISC, Apache-2.0, PSF-2.0, BlueOak-1.0.0). The one exception is `caniuse-lite`
  (CC-BY-4.0), a build-time data package that does not end up in the app. These are the
  authors' own declarations and have not been checked one by one.
- **License texts kept in the repository.** `scripts/installer/python-bundled-licenses.txt`
  and `scripts/installer/additional-notices.txt` are copies of other projects' license texts,
  each with its source, so that the installer can carry them (see below). They are not code.

## The installer (from 0.1.1)

`Foley-Sound-Studio-Setup-<version>.exe` passes on other people's software together with the
app. What is inside, and under which license:

| Component | License |
|---|---|
| Foley Sound Studio (app and engine) | MIT |
| Electron 43 | MIT |
| Chromium, Node.js, V8 and the libraries inside Electron | various, listed in `LICENSES.chromium.html` |
| Python 3.12 runtime | PSF-2.0; with OpenSSL (Apache-2.0), SQLite (public domain), libffi, expat, zlib, libmpdec and others |
| NumPy, SciPy | BSD-3-Clause, with the bundled libraries listed below |
| jsonschema, jsonschema-specifications, referencing, attrs, rpds-py | MIT |
| typing_extensions | PSF-2.0 |
| npm packages used by the main process (ajv, unified, remark and their dependencies) | MIT, one BSD-3-Clause |
| React, React DOM, scheduler (compiled into the user interface) | MIT |

The exact list with versions is printed by the build and written to `build-info.json`.

**Parts that are not purely permissive.** They are all inside libraries that are shipped
unchanged as separate, replaceable files, which is what their licenses ask for:

- `ffmpeg.dll` in the Electron folder is Chromium's own build of the FFmpeg libraries, under
  the LGPL v2.1 or later. Every Electron application ships it. It is used by the browser part
  for playback, not by the engine.
- The OpenBLAS DLLs inside NumPy and SciPy contain the GCC runtime library (GPL-3.0 with the
  GCC Runtime Library Exception, which allows exactly this use), and NumPy's states
  libquadmath (LGPL-2.1 or later) as statically linked into its OpenBLAS DLL.
- `LICENSES.chromium.html` also lists LGPL and MPL components of Chromium (for example WebKit
  and hunspell). Which of them are in the Windows build has not been checked one by one.

None of these changes the license of the app's own code: they are other people's libraries in
their own files, loaded at run time.

**Where the texts are.** The installed app has a `licenses` folder:

- `README.txt`: what is in the package.
- `Foley-Sound-Studio-LICENSE.txt`, `Python-LICENSE.txt`, `Python-bundled-LICENSES.txt`.
- `THIRD-PARTY-NOTICES.txt`: generated at build time from what is actually in the package;
  for every Python and npm package its name, version, declared license and the full text of
  its license files. The build fails if a package has no license text.
- `ADDITIONAL-NOTICES.txt`: license texts of code that is compiled into SciPy and rpds-py but
  that their own packages do not carry (SuperLU, HiGHS, Boost.Math and others; the Rust
  libraries inside rpds-py). Each text was fetched from the project's own repository at the
  matching version, and the entry names the address.
- Electron's `LICENSE` and `LICENSES.chromium.html` stay in the program folder, where
  Electron puts them.

**What is not included: the FFmpeg programs.** `ffmpeg.exe` and `ffprobe.exe` are not in the
installer. The builds in common use are GPL builds (`--enable-gpl --enable-version3`).
Passing one on would mean meeting the GPL for it: the license text and the complete
corresponding source, including the sources of every library compiled in. This project does
not take that on. The app uses the FFmpeg the user installed, as a separate program through
its command line: to read media files and to encode FLAC. WAV files it writes itself.

**Known gaps.**

- The notices were assembled by scripts and read through, not reviewed by a lawyer.
- Codec patents (for example H.264, HEVC, AAC) are a separate matter from copyright licenses
  and have not been looked at. The app does not ship decoders of its own for them, but
  Chromium's `ffmpeg.dll` and the user's FFmpeg contain some.
- SciPy contains further vendored code whose notice exists only inside source files; it has
  not been searched file by file.
- NSIS, which builds the setup, is under the zlib/libpng license; its LZMA part is under the
  CPL-1.0 with an exception for the installers it produces.

The rest of this document (in German) is the inventory from the private development phase.
It describes a package that contained FFmpeg and was never passed on.

## Inventar (P0b/P11a – Kandidat, nicht freigegeben)

Diese Datei beschreibt den Umgang mit Lizenzen, Laufzeiten und nativen
Artefakten. Sie enthält **keine Freigabe** und keine rechtliche Bewertung.
Jedes generierte Artefakt trägt `review_status = "unreviewed"` und das
Dokument ist als Kandidat im Sinne von §2 und §34 zu lesen.

## Erzeugung (lokal, offline)

```powershell
.venv/Scripts/python scripts/inventory.py
```

Liest ausschließlich lokale Quellen:

- `package.json`, `package-lock.json` (Lockfile v2/v3) und installierte
  `node_modules`.
- `.venv`-Distributionen über `importlib.metadata` (inkl. `license_files`).
- `.local/tools.json` (absolute Toolpfade, SHA-256).
- Tatsächliche `-version`, `-buildconf`, `-L`-Ausgaben von `ffmpeg.exe`
  und `ffprobe.exe`, `--version`/`-e` von `node.exe` und `electron.exe`.

Kein Netzwerkzugriff, kein Download, kein Install. Speichergrenzen:
Lockfile ≤ 32 MiB, Tool-Log ≤ 1 MiB, Notiz-Snippets ≤ 24 KiB, Binärdatei-Hashes
≤ 512 MiB. Benutzerpfade erscheinen in versionierten Artefakten nur als
`<HOME>` oder `<external>/<dateiname>`.

Erzeugte Dateien (versioniert):

| Datei | Zweck |
|---|---|
| `third_party/inventory.json` | Vollständiger Kandidatenbericht, Plattform, Tools (inkl. Hashes), Python-Pakete, npm-Pakete, FFmpeg-Build-Screen, `approved: false` |
| `third_party/sbom.cdx.json` | CycloneDX 1.5 SBOM, nur tatsächlich beobachtete Komponenten, alle `unreviewed` |
| `third_party/NOTICES.txt` | Lesbare Sammel-Notices inkl. FFmpeg-Buildflags und `-L`-Kopf |
| `third_party/NOTICES_LICENSE_INDEX.json` | Index der gefundenen Lizenz-/Notice-Dateien mit Pfad, SHA-256 und gekapptem Textausschnitt |

Nicht-Befehls-Zusammenfassung (stdout): `--stdout-only` (schreibt keine Dateien).

## Was **nicht** im Inventar vollständig ist

- **Chromium / Node / V8** in Electron: eingebettete Notices sind nicht
  extrahiert; sie müssen vor jeder Distribution aus einem passenden
  Electron-Release zusammengestellt und reviewed werden.
- **Python-Runtime** (`python.exe`), `sqlite3`, `zipfile`, `zlib` und
  Stdlib-Notices sind nur mit PSF-Upstream-Hinweis erfasst, nicht als
  konkrete Binär-Notices.
- **Wheel-eigene native Bibliotheken** (z. B. OpenBLAS / LAPACK aus
  NumPy/SciPy, soxr, SoundFile-Bundles) sind nicht einzeln inventarisiert.
- **Transitive Abhängigkeiten** aus Lockfiles: Struktur wird erfasst, aber
  Lizenzbehauptungen sind Upstream-Angaben, keine geprüften SPDX-Ausdrücke.
- **Modelle / ML-Runtime**: in P0 nicht freigegeben, Registry-Status
  `not_released`.
- **FFmpeg-Lizenz**: Build-Screen (`nonfree_blocked`, `gpl_review_required`,
  `lgpl_candidate_review_required`, `unknown`) ist ein Kandidat.
  `--enable-nonfree` ist strikt blockiert. Codec-Patentfragen (z. B. H.264,
  HEVC) sind **nicht** mit Open-Source-Freiheit identisch und erfordern
  eine separate rechtliche Prüfung.

## Packaging-Intent und Weitergabe

- Aktueller Intent: **private_dev_only**. Das bedeutet: Packaging ist
  ausschließlich für lokale Entwicklung/Prüfung deklariert. Eine
  Weitergabe an Dritte (auch intern in einem Unternehmen) ist **nicht**
  bewertet.
- Interne kommerzielle Nutzung und externe Distribution werden getrennt
  bewertet (§2). Beide sind derzeit offen.
- `approved` bleibt in allen Artefakten `false`. Es gibt keinen Weg,
  diesen Status über `scripts/inventory.py` zu setzen.

## Prüfschritte vor einer Distribution (nicht Teil von P0b)

1. `third_party/NOTICES.txt` gegen die tatsächlich gepackten Artefakte
   abgleichen (Electron, Node, Python, FFmpeg, Wheels).
2. Electron-Chromium/Node-Notices aus dem Release-Bundle übernehmen und
   dem SBOM zuordnen.
3. FFmpeg-Buildflags und `-L` gegen die Distributions-Policy prüfen
   (`--enable-gpl`, `--enable-version3`, `--enable-nonfree`).
4. Wheel-eigene Binaries (OpenBLAS etc.) separat inventarisieren und
   Lizenztexte in `NOTICES.txt` aufnehmen.
5. Juristische Prüfung von Codec-Patenten, Marken und
   Weitergabepflichten; danach `review_status` durch ein
   Freigabedokument ersetzen (nicht durch dieses Skript).

## Bezug

- §2 und §34 (V2.9): Dependency- und Lizenzstrategie, `agent/doctor.py`,
  `agent/license_inventory.py` sowie `second_party/inventory.json`.
- `agent/RELEASE_WALKTHROUGH.md`: kopierfertige Befehle und Paketlayout.
- Vertragsgrenzen: keine Installation, keine automatische Freigabe, keine
  Annahme „fertig“ ohne Review.

Die Datei enthält absichtlich keine konkreten Patch-Versionen als bereits
getestet. Tatsächliche Versionen und Hashes ergeben sich ausschließlich aus
dem erzeugten `third_party/inventory.json` auf der jeweiligen Maschine.
