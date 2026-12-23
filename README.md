# Foley Sound Studio

A local Windows tool for foley recordings. It imports video and audio files, finds the
individual sounds in them, turns each one into a clip you can listen to, accept, reject and
trim, and exports the accepted clips as named WAV or FLAC files together with a record of where
each one came from. Everything stays on your machine: no cloud, no accounts, no telemetry.

The app is available in English and German.

![Reviewing detected clips](docs/screenshots/03-review.png)

## Quick guide

**Set up once (Windows 10/11).** There is no installer; the tool runs from this repository.
You need Python 3.12, Node 22, PowerShell 7, the `uv` installer, the Electron 43.2.0 archive
for Windows and your own `ffmpeg.exe` and `ffprobe.exe` (not included).
[`docs/BUILD.md`](docs/BUILD.md) has the exact versions and steps: one script creates the
Python environment and installs the pinned packages, a second one registers your tools. This
setup has only been run on the developer's machine so far. Then:

```powershell
npm run tools:verify
npm run renderer:build
npm start
```

**Use it.**

1. **Create a project.** Click **Create new project** and choose an empty folder. Everything
   stays in that folder.

   ![Start screen](docs/screenshots/01-start.png)

2. **Import your recordings.** Use **Choose files…** or **Choose folder…**, or drag files into
   the window. Video (mp4, mov, mkv, webm, avi, …) and audio (wav, flac, mp3, ogg, …) work, up
   to 60 minutes per file. The originals are never changed.
3. **Find the sounds.** Pick a **Profile** and click **Detect sounds**. Every sound becomes a
   clip in the list on the right, named after its source file. *General* suits footsteps and
   handling, *Impulse* single clicks and hits, *Event* longer gestures, *Texture* steady beds
   for loops.

   ![Imported sources and detected clips](docs/screenshots/02-detect.png)

4. **Listen and decide.** Move through the list with **↑ ↓** and play with **Space**. Press
   **A** to accept, **D** to reject, **S** to defer; **Ctrl+Z** takes a decision back. **V**
   plays the clip with half a second before and after, which shows whether the attack or the
   tail is cut off.
5. **Fix a cut where needed.** Drag the edges in the waveform, or nudge the start with **Q/W**
   and the end with **E/R** (1 ms, with **Shift** 10 ms). Then press **U** (**Update cut**).
   The clip keeps its name; listen again and accept it.

   ![Trimming a clip in the waveform](docs/screenshots/04-edit.png)

6. **Export.** Click **Export** at the bottom right and choose a folder, a ZIP file or a managed
   folder. Only accepted clips are written, by default as 24-bit WAV at 48 kHz.

   ![Export dialog](docs/screenshots/05-export.png)

Good to know: the detection is a suggestion, so nothing is accepted or exported on its own. A
clip that carries a warning can only be accepted after each warning has been ticked.

The full manual, including batches, loops, request lists and renaming, is
[`docs/USER_GUIDE.md`](docs/USER_GUIDE.md).

## Language

The app starts in English, or in German when Windows is set to German. You can change this at
any time under **Settings** (the gear button on the start screen and in the project header);
the choice is remembered.

![Settings dialog with the language choice](docs/screenshots/06-settings.png)

## What else it does

- **Batches**: detect the sounds of many sources in one run, with pause, resume and retry.
- **Loops**: turn a steady stretch into a seamless loop.
- **Request lists**: paste a list of the sounds you need; the app tracks how many clips each
  request has and names the clips after it.
- **Renaming**: rename a single clip or give all clips a prefix.
- **Export check**: every export can be verified afterwards against what was accepted.
- **Managed folders**: a target folder that always holds the current state of your accepted
  clips; earlier versions are moved aside, and files you changed yourself are never overwritten.

## What the tests check

- `engine/tests/test_segment_ground_truth.py`: the detection, on generated recordings whose
  sounds are known exactly (nothing split, cut short or invented).
- `engine/tests/test_e2e_ground_truth.py`: whole runs with the real controller and a real
  FFmpeg, from import through detection and decisions to export; the written files are
  compared with the source sample by sample.
- `apps/desktop/tests/journey.e2e.mjs`: the same journey in the real app (Electron with the
  real engine), operated by mouse and keyboard, including a restart and the comparison of the
  exported files with the source.
- More tests are in `engine/tests` and `apps/desktop/tests`; what the other app tests cover is
  described in `apps/desktop/tests/README.md` (German).

```powershell
npm run test:python
npm run test:node
node --test apps/desktop/tests/journey.e2e.mjs
node --test apps/desktop/tests/product.e2e.mjs
```

The app tests run with audio output switched off (a real media element, but no audio device).
No test checks what actually comes out of the loudspeaker.

The recordings used as ground truth are synthetic. An evaluation on real foley material by
listening has not been done yet.

## Limits

- The detection is a suggestion, not a quality measurement. Nothing is accepted automatically.
- A source can be up to 60 minutes long, a single clip up to 5 minutes.
- There is no AI source separation.
- This is a source release without an installer. It is tested on Windows only.

## License

The source code in this repository is released under the MIT License, see [`LICENSE`](LICENSE).

That covers the code here and nothing else. Libraries and runtimes (Electron, React, NumPy,
SciPy and others) are downloaded during setup and keep their own licenses; the inventory is in
`third_party/`. FFmpeg and FFprobe are separate programs that the app runs as separate
processes; depending on the build they are licensed under the LGPL or the GPL. Anyone who
distributes a package that contains them has to meet those licenses. More in
[`docs/LICENSES.md`](docs/LICENSES.md).

## More documents

- [`docs/USER_GUIDE.md`](docs/USER_GUIDE.md): the manual, from import to export
  ([German version](docs/USER_GUIDE.de.md)).
- [`docs/BUILD.md`](docs/BUILD.md): tools, offline installation, building a package.
- [`docs/LICENSES.md`](docs/LICENSES.md): the project's license and how third-party software
  is handled.
- `third_party/inventory.json`: list of third-party components, not a reviewed approval.

The development notes are in German: `docs/STATUS.md` (current state and what was tested),
`docs/decisions.md` (architecture decisions) and the QA documents.
