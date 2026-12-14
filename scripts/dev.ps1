#requires -Version 5.1
<#
.SYNOPSIS
    P0a Dev-Start: baut das Renderer-Bundle und startet Electron mit dem
    gepinnten Binary aus .local/tools.json.

.DESCRIPTION
    Voraussetzungen: `scripts/bootstrap.ps1 -Install` wurde ausgeführt, sodass
    `apps/desktop/dist/index.html` und `node_modules/electron` vorhanden sind.
    Diese Datei installiert nichts und lädt nichts nach.

    Der Main (apps/desktop/main/index.mjs) liest den Pfad zum Electron-Binary
    per `scripts/local-tools.mjs show` und erhält ausschließlich autorisierte
    Projektpfade über die Main-Prozess-Bootstrap-Logik. Dev-Serve (Vite mit
    HTTP) ist bewusst NICHT enthalten: der Produktvertrag schreibt `app://`
    vor.

.PARAMETER SkipBuild
    Überspringt den Renderer-Build (nur wenn dist/ bereits aktuell ist).

.PARAMETER ProjectRoot
    Optionaler absoluter Projektordner; wird als Argument an den Main
    weitergegeben. Wird unverändert dem Controller-Protokoll übergeben.
#>
[CmdletBinding()]
param(
    [switch]$SkipBuild,
    [string]$ProjectRoot
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $repoRoot

function Fail([int]$code, [string]$message) {
    Write-Host "ERROR: $message" -ForegroundColor Red
    exit $code
}

try {
    if (-not $SkipBuild) {
        Write-Host '[dev] vite build'
        & npm run renderer:build
        if ($LASTEXITCODE -ne 0) { Fail 4 "Renderer-Build fehlgeschlagen (Exit $LASTEXITCODE)" }
    } else {
        Write-Host '[dev] Renderer-Build übersprungen'
    }

    $dist = Join-Path $repoRoot 'apps/desktop/dist/index.html'
    if (-not (Test-Path -LiteralPath $dist -PathType Leaf)) {
        Fail 3 "dist fehlt. Ohne -SkipBuild ausführen."
    }

    $electronExe = (& node (Join-Path $repoRoot 'scripts/local-tools.mjs') show).Trim() | ConvertFrom-Json
    if (-not $electronExe.electron) {
        Fail 2 "Electron-Pfad nicht verifiziert. .local/tools.json prüfen."
    }

    $args = @((Join-Path $repoRoot 'apps/desktop'))
    if (-not [string]::IsNullOrWhiteSpace($ProjectRoot)) {
        $abs = [System.IO.Path]::GetFullPath($ProjectRoot)
        if (-not (Test-Path -LiteralPath $abs -PathType Container)) {
            Fail 3 "ProjectRoot nicht gefunden: $abs"
        }
        $args += "--project-root=$abs"
    }

    Write-Host "[dev] $($electronExe.electron) $($args -join ' ')"
    & $electronExe.electron @args
    if ($LASTEXITCODE -ne 0) {
        Fail 4 "Electron beendet mit Exit $LASTEXITCODE"
    }
    exit 0
}
catch {
    Write-Host "INTERNAL: $($_.Exception.Message)" -ForegroundColor Red
    exit 4
}
