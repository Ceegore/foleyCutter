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

## 4. Build a local package (into a new folder)

```pwsh
.venv/Scripts/python -B scripts/inventory.py
pwsh -NoProfile -File scripts/build.ps1 -PackageOutput out/Studio-Windows-x64
```

`out/Studio-Windows-x64` must not exist yet.

A package contains Electron, Python, the Python libraries and your FFmpeg build. If you pass
it on to someone else, you have to meet the licenses of all of them; `docs/LICENSES.md` lists
what has not been assembled for that yet.

## 5. Developer installation (SHA-256 check only)

```pwsh
pwsh -NoProfile -File scripts/package-install.ps1 `
  -PackageDir (Resolve-Path out/Studio-Windows-x64).Path `
  -ManifestSha256 (Get-FileHash out/Studio-Windows-x64/manifest.json).Hash `
  -Destination "$env:LOCALAPPDATA\Programs\FoleySoundStudio-Dev"
```

No signature check, nothing is overwritten. This is not a release installer.
