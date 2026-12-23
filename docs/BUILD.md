# Build (Windows, from a fresh clone)

Use absolute paths throughout. The scripts need no administrator rights and no bypass flags,
and the app needs no network access when it runs.

These steps have only been run on the developer's machine. They have not been tried on a clean
Windows installation.

## What you need (installed once, by you)

- Python 3.12.15 with SQLite 3.53.1, and Node 22.23.4
- `uv` (check its SHA-256 yourself) and the archive `electron-v43.2.0-win32-x64.zip`
- `ffmpeg.exe` and `ffprobe.exe`, version 8.1.2 (the builds from gyan.dev were used)
- PowerShell 7 (`pwsh`)

FFmpeg and FFprobe are not part of this repository and keep their own license. Builds with
`--enable-nonfree` are refused. See `docs/LICENSES.md`.

## 1. Bootstrap: `.venv`, uv sync, npm ci, unpack Electron

```pwsh
pwsh -NoProfile -File scripts/bootstrap.ps1 -Install `
  -Python $Python -Uv $Uv -UvSha256 $UvSha256 -ElectronArchive $ElectronArchive
```

Creates `.venv`, downloads the hashed wheels (`uv sync`), runs `npm ci --ignore-scripts` and
unpacks the verified Electron archive.

## 2. Register the tools and run the doctor

```pwsh
pwsh -NoProfile -File scripts/doctor.ps1 -Enroll `
  -Python (Resolve-Path .venv/Scripts/python.exe).Path `
  -Node (Get-Command node.exe).Source `
  -FFmpeg $FFmpeg -FFprobe $FFprobe `
  -Electron (Resolve-Path node_modules/electron/dist/electron.exe).Path `
  -NpmLock (Resolve-Path package-lock.json).Path
```

This records the paths and SHA-256 hashes of the tools in `.local/tools.json`. It is an
observation, not an approval. Reports are written to `.local/reports/`.

## 3. Verify and start

```pwsh
npm run tools:verify
npm run renderer:build
npm start
```

The app starts in English, or in German when Windows is set to German; the language can be
changed under **Settings**.

## 4. Build the installer

```pwsh
npm run renderer:build
.venv/Scripts/python -B scripts/build_exe.py
```

This writes `out/release/Foley-Sound-Studio-Setup-<version>.exe`, its `.sha256` and a
`build-info.json` (version, commit, component list). The version comes from `package.json`.
The build works offline and takes about 12 minutes, most of it compression.

It needs two tools that are not part of this repository:

- **NSIS 3** (`makensis.exe`) builds the setup.
- **rcedit** (`rcedit-x64.exe`) gives the program its icon and version information.

The script looks for them in this order: the options `--makensis` / `--rcedit`, the environment
variables `MAKENSIS` / `RCEDIT`, `PATH`, the standard NSIS folders, and the cache of
electron-builder if that tool was ever used on the machine.

What the script does: it copies Electron (renamed to `Foley Sound Studio.exe`), the app, the
engine, the Python runtime and only those Python and npm packages the app needs into a staging
folder, compiles the Python code to bytecode so the installed app never writes into its own
folder, collects all license texts into `licenses`, checks the staged interpreter and engine,
checks that no path or name of the build machine is in the package, and compiles the setup.
`--stage-only` stops before the setup is compiled; `--keep-stage` keeps the staging folder.

**FFmpeg is not put into the installer.** The installed app looks for the user's FFmpeg; see
`docs/RELEASE.md` and `docs/LICENSES.md` for the reason.

The icon is `scripts/installer/icon.ico`, generated from the app's own logo by
`scripts/installer/make_icon.py`. The installer script is `scripts/installer/installer.nsi`.

To test an installer, install it into an empty folder and run the app tests against it:

```pwsh
& "out/release/Foley-Sound-Studio-Setup-<version>.exe" /S /D=D:\some\empty\folder
$env:FOLEY_E2E_EXE = "D:\some\empty\folder\Foley Sound Studio.exe"
node --test apps/desktop/tests/installed.e2e.mjs
node --test apps/desktop/tests/journey.e2e.mjs
```

## 5. Build a portable folder (older packager)

```pwsh
.venv/Scripts/python -B scripts/inventory.py
pwsh -NoProfile -File scripts/build.ps1 -PackageOutput out/Studio-Windows-x64
```

`out/Studio-Windows-x64` must not exist yet.

A package contains Electron, Python, the Python libraries and your FFmpeg build. If you pass
it on to someone else, you have to meet the licenses of all of them; `docs/LICENSES.md` lists
what has not been assembled for that yet.

## 6. Developer installation of a portable folder (SHA-256 check only)

```pwsh
pwsh -NoProfile -File scripts/package-install.ps1 `
  -PackageDir (Resolve-Path out/Studio-Windows-x64).Path `
  -ManifestSha256 (Get-FileHash out/Studio-Windows-x64/manifest.json).Hash `
  -Destination "$env:LOCALAPPDATA\Programs\FoleySoundStudio-Dev"
```

No signature check, nothing is overwritten. This is not a release installer.
