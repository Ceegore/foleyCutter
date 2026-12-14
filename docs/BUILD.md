# Build (Windows, frisch aus dem Repository)

Alle Pfade absolut. Keine Bypass-Flags, keine Adminrechte, kein Netzwerk zur Laufzeit.

## Voraussetzungen (approved, extern, einmalig installiert)

- Python 3.12.15 mit SQLite 3.53.1, Node 22.23.4
- uv (SHA-256 selbst geprueft), cached `electron-v43.2.0-win32-x64.zip`
- Gyan ffmpeg/ffprobe 8.1.2
- PowerShell 7 (pwsh)

## 1. Bootstrap: `.venv`, uv sync, npm ci, Electron entpacken

```pwsh
pwsh -NoProfile -File scripts/bootstrap.ps1 -Install `
  -Python $Python -Uv $Uv -UvSha256 $UvSha256 -ElectronArchive $ElectronArchive
```

Erzeugt `.venv`, laedt gehashte Wheels (`uv sync`), fuehrt `npm ci --ignore-scripts`
aus und entpackt das verifizierte Electron-Archiv.

## 2. Toolchain enrollment und Doctor

```pwsh
pwsh -NoProfile -File scripts/doctor.ps1 -Enroll `
  -Python (Resolve-Path .venv/Scripts/python.exe).Path `
  -Node (Get-Command node.exe).Source `
  -FFmpeg $FFmpeg -FFprobe $FFprobe `
  -Electron (Resolve-Path node_modules/electron/dist/electron.exe).Path `
  -NpmLock (Resolve-Path package-lock.json).Path
```

Beobachtung, keine Freigabe. Belege unter `.local/reports/`.

## 3. Verifikation und Start

```pwsh
npm run tools:verify
npm run renderer:build
npm start
```

## 4. Lokales Paket bauen (neues Zielverzeichnis)

```pwsh
.venv/Scripts/python -B scripts/inventory.py
pwsh -NoProfile -File scripts/build.ps1 -PackageOutput out/Studio-Windows-x64
```

`out/Studio-Windows-x64` muss neu sein.

## 5. Developer-Installation (nur SHA-256-Pruefung)

```pwsh
pwsh -NoProfile -File scripts/package-install.ps1 `
  -PackageDir (Resolve-Path out/Studio-Windows-x64).Path `
  -ManifestSha256 (Get-FileHash out/Studio-Windows-x64/manifest.json).Hash `
  -Destination "$env:LOCALAPPDATA\Programs\FoleySoundStudio-Dev"
```

Keine Signaturpruefung, kein Ueberschreiben. Gilt nicht als Release und ist nicht auf einer leeren VM erprobt.
