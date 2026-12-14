#requires -Version 5.1
<#
.SYNOPSIS
    P0a Bootstrap: prüft gepinnte Toolchain und installiert Projekt-Abhängigkeiten
    aus lokalen, geprüften Quellen (npm ci, uv pip sync). KEINE automatische
    Installation von Node, Python, FFmpeg oder Electron.

.DESCRIPTION
    Schritte:
      1. .local/tools.json gegen reale Dateien prüfen (Hash, absoluter Pfad).
      2. Offline-Electron-Archiv (electron-v<ver>-win32-x64.zip) gegen die in
         node_modules/electron/checksums.json hinterlegte Prüfsumme prüfen.
      3. `npm ci --ignore-scripts --no-audit --no-fund` — nur wenn -Install.
         Electron-Install-Scripts sind gesperrt; das Binary wird über den
         Pfad-Pin aus .local/tools.json betrieben, nicht über node_modules.
      4. `uv pip sync --require-hashes` in das Projekt-venv — nur wenn -Install
         und uv als freigegebene Binärdatei vorliegt (siehe -Uv/-UvSha256).
      5. Doctor-Aufruf (nur Bericht).

    Exitcodes:
      0  Alles grün (oder Dry-Run erfolgreich).
      2  Tool-Verifikation fehlgeschlagen.
      3  Konfigurations-/Eingabefehler.
      4  Interner/unerwarteter Fehler.

.PARAMETER Install
    Führt npm ci und uv pip sync tatsächlich aus. Ohne Switch reine Prüfung.

.PARAMETER SkipNpm
    Npm-Install überspringen (nur Python-Sync).

.PARAMETER SkipPython
    Python-Sync überspringen (nur npm).

.PARAMETER Uv
    Absoluter Pfad zur uv.exe (freigegebene Binärdatei).

.PARAMETER UvSha256
    Erwarteter SHA-256 der uv.exe (64 Hex-Zeichen, klein).
#>
[CmdletBinding()]
param(
    [switch]$Install,
    [switch]$SkipNpm,
    [switch]$SkipPython,
    [string]$Uv = "",
    [string]$UvSha256 = ""
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $repoRoot

function Fail([int]$code, [string]$message) {
    Write-Host "ERROR: $message" -ForegroundColor Red
    exit $code
}

function Info([string]$message) {
    Write-Host "[bootstrap] $message"
}

function Sha256File([string]$path) {
    return (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
}

try {
    Info "Repository: $repoRoot"
    Info "Platform: $([System.Environment]::OSVersion.VersionString) ($env:PROCESSOR_ARCHITECTURE)"

    Info "Prüfe .local/tools.json gegen reale Hashes (read-only)"
    & node (Join-Path $repoRoot 'scripts/local-tools.mjs') verify
    if ($LASTEXITCODE -ne 0) {
        Fail 2 "Tool-Verifikation fehlgeschlagen (Exit $LASTEXITCODE). Vor Installation .local/tools.json korrigieren."
    }

    # Offline-Artefakt: Electron package checksums.json als Autorität.
    # Existiert node_modules/electron/checksums.json noch nicht, wird die Prüfung
    # auf den ersten npm ci verschoben (dieser läuft --ignore-scripts).
    $checksumsPath = Join-Path $repoRoot 'node_modules/electron/checksums.json'
    if (Test-Path -LiteralPath $checksumsPath -PathType Leaf) {
        Info "Prüfe offline Electron-Archiv (checksums.json)"
        & node (Join-Path $repoRoot 'scripts/local-tools.mjs') check-electron-archive
        if ($LASTEXITCODE -ne 0) {
            Fail 2 "Electron-Archiv-Prüfung fehlgeschlagen (Exit $LASTEXITCODE). Cache unter .local/cache/electron/ ergänzen."
        }
    } else {
        Info "node_modules/electron/checksums.json fehlt noch (wird nach npm ci geprüft)"
    }

    if (-not $Install) {
        Info "Dry-Run: kein npm ci, kein uv pip sync. Bei Bedarf -Install verwenden."
        exit 0
    }

    if (-not $SkipNpm) {
        Info "npm ci --ignore-scripts (lokale Registry gemäß .npmrc erforderlich)"
        & npm ci --ignore-scripts --no-audit --no-fund
        if ($LASTEXITCODE -ne 0) { Fail 4 "npm ci fehlgeschlagen (Exit $LASTEXITCODE)" }
        # Checksums sind jetzt vorhanden; Offline-Artefakt erneut prüfen.
        Info "Prüfe offline Electron-Archiv (checksums.json)"
        & node (Join-Path $repoRoot 'scripts/local-tools.mjs') check-electron-archive
        if ($LASTEXITCODE -ne 0) {
            Fail 2 "Electron-Archiv-Prüfung fehlgeschlagen (Exit $LASTEXITCODE). Cache unter .local/cache/electron/ ergänzen."
        }
    } else {
        Info "npm ci übersprungen (-SkipNpm)"
    }

    if (-not $SkipPython) {
        if ([string]::IsNullOrWhiteSpace($Uv)) {
            Fail 3 "Python-Sync angefordert, aber -Uv <uv.exe> fehlt. uv ist eine explizit freigegebene Binärdatei (kein neuer Pflicht-Dependency)."
        }
        if ([string]::IsNullOrWhiteSpace($UvSha256) -or $UvSha256 -notmatch '^[0-9a-f]{64}$') {
            Fail 3 "Python-Sync angefordert, aber -UvSha256 (64 Hex-Zeichen, klein) fehlt."
        }
        $uvPath = [System.IO.Path]::GetFullPath($Uv)
        if (-not (Test-Path -LiteralPath $uvPath -PathType Leaf)) {
            Fail 3 "uv nicht gefunden: $uvPath"
        }
        $uvActual = Sha256File $uvPath
        if ($uvActual -ne $UvSha256) {
            Fail 2 "uv-SHA256 stimmt nicht (erwartet $UvSha256, tatsächlich $uvActual)."
        }
        $lockFile = Join-Path $repoRoot 'locks/python-win-x64.txt'
        if (-not (Test-Path -LiteralPath $lockFile -PathType Leaf)) {
            Fail 3 "Python-Lock fehlt: $lockFile (mit uv pip compile aus locks/python.in erzeugen)."
        }
        $venvDir = Join-Path $repoRoot '.venv'
        if (-not (Test-Path -LiteralPath $venvDir -PathType Container)) {
            Info "Erzeuge Projekt-venv: $venvDir"
            & $uvPath venv $venvDir
            if ($LASTEXITCODE -ne 0) { Fail 4 "uv venv fehlgeschlagen (Exit $LASTEXITCODE)" }
        }
        Info "uv pip sync --require-hashes gegen $lockFile in $venvDir"
        & $uvPath pip sync --require-hashes --python (Join-Path $venvDir 'Scripts/python.exe') $lockFile
        if ($LASTEXITCODE -ne 0) { Fail 4 "uv pip sync fehlgeschlagen (Exit $LASTEXITCODE)" }
    } else {
        Info "Python-Sync übersprungen (-SkipPython)"
    }

    Info "Bootstrap abgeschlossen"
    exit 0
}
catch {
    Write-Host "INTERNAL: $($_.Exception.Message)" -ForegroundColor Red
    exit 4
}
