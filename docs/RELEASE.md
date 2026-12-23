# Releases

Releases are published at <https://github.com/Ceegore/foleyCutter/releases>. Each one consists of
the tagged source code and, from 0.1.1 on, a Windows installer built from exactly that source.

The earlier content of this file (a gate matrix from the private development phase, in German)
described a state before the first public release; it is in the Git history.

## What a release contains

| Part | Content |
|---|---|
| Source code (tag `vX.Y.Z`) | Everything in this repository, MIT |
| `Foley-Sound-Studio-Setup-X.Y.Z.exe` | Installer for Windows 10/11 x64, per user, no administrator rights |
| `Foley-Sound-Studio-Setup-X.Y.Z.exe.sha256` | SHA-256 of the installer |

The installer contains the app, Electron, a Python runtime and the Python libraries the engine
needs. **It does not contain FFmpeg.** The app uses the FFmpeg that is installed on the
computer and asks for its folder when it finds none; see the manual. Why: the FFmpeg builds in
common use are GPL builds, and passing one on would bring duties (license text, offer of the
complete source) that this project does not take on. [`LICENSES.md`](LICENSES.md) has the
details and the list of what is inside the installer.

The installer is **not code-signed**. Windows SmartScreen therefore warns on the first start of
the setup ("Windows protected your PC" → "More info" → "Run anyway"). The SHA-256 file lets
you check that the download is the file that was built.

## How a release is made

All steps run locally on Windows; nothing is built on a server.

1. Set the version in `package.json`, `package-lock.json` and `engine/pyproject.toml`.
2. Run the tests ([`STATUS.md`](STATUS.md) lists the results of the last run):

   ```pwsh
   npm run test:python
   npm run renderer:typecheck
   npm run renderer:build
   npm run test:node
   node --test apps/desktop/tests/journey.e2e.mjs
   node --test apps/desktop/tests/product.e2e.mjs
   node --test apps/desktop/tests/blackspots.e2e.mjs
   node --test apps/desktop/tests/boot.e2e.mjs
   node --test apps/desktop/tests/language.e2e.mjs
   ```

3. Build the installer (needs NSIS 3 and rcedit, see [`BUILD.md`](BUILD.md)):

   ```pwsh
   .venv/Scripts/python -B scripts/build_exe.py
   ```

   The result is `out/release/Foley-Sound-Studio-Setup-X.Y.Z.exe` with its `.sha256` and a
   `build-info.json`.
4. Install it into a test folder and run the app tests against the installed program:

   ```pwsh
   & "out/release/Foley-Sound-Studio-Setup-X.Y.Z.exe" /S /D=D:\some\empty\folder
   $env:FOLEY_E2E_EXE = "D:\some\empty\folder\Foley Sound Studio.exe"
   node --test apps/desktop/tests/installed.e2e.mjs
   node --test apps/desktop/tests/journey.e2e.mjs
   Remove-Item Env:FOLEY_E2E_EXE
   & "D:\some\empty\folder\Uninstall Foley Sound Studio.exe" /S
   ```

5. Commit, tag `vX.Y.Z`, push, and create the GitHub release with the installer and its
   `.sha256` attached.

## What is not checked

- No listening test on real foley material and no test of what comes out of the loudspeaker.
- The installer has been installed and tested on one Windows 11 machine, not on a clean
  Windows and not on Windows 10.
- No code signing, no automatic update. A new version is installed over the old one with the
  new setup; settings and projects are kept (checked for 0.1.1 → 0.1.2). Close the app first.
  On a busy computer its process can take up to a minute to end after the window is gone; if
  the setup says the program is still running, try again a little later.
