#requires -Version 5.1
<#
.SYNOPSIS
    P0a Build: reproduzierbarer Renderer-Build. Packaging ist NICHT Teil dieses
    Skripts. Das tatsächliche Paket (Installer/portable) wird in einem späteren
    Schritt gegen einen geprüften Forge-/Electron-Builder-Kandidaten gebaut.
    Ein leerer oder scheinbarer Packaging-Schritt ist bewusst nicht enthalten.

.DESCRIPTION
    Schritte:
      1. Tool-Pins gegen .local/tools.json prüfen.
      2. `tsc --noEmit` (TypeGate).
      3. `vite build` nach apps/desktop/dist.
      4. SHA-256-Manifest der Build-Artefakte nach
         apps/desktop/dist/BUILD-MANIFEST.json.

    Existiert bereits ein dist-Ordner mit Manifest, wird er ohne
    -Force nicht überschrieben; das verhindert unbeabsichtigte Release-
    Verwechslungen.

.PARAMETER Force
    Erlaubt das Überschreiben eines bestehenden dist-Ordners.
#>
[CmdletBinding()]
param(
    [switch]$Force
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
    $dist = Join-Path $repoRoot 'apps/desktop/dist'
    if ((Test-Path -LiteralPath $dist -PathType Container) -and -not $Force) {
        Write-Host "[build] Vorhandenes dist/ gefunden. Überschreiben mit -Force."
        exit 3
    }

    & node (Join-Path $repoRoot 'scripts/local-tools.mjs') verify
    if ($LASTEXITCODE -ne 0) { Fail 2 "Tool-Verifikation fehlgeschlagen" }

    & npm run --silent renderer:typecheck
    if ($LASTEXITCODE -ne 0) { Fail 4 "TypeScript-Check fehlgeschlagen" }

    & npm run --silent renderer:build
    if ($LASTEXITCODE -ne 0) { Fail 4 "Vite-Build fehlgeschlagen" }

    $indexPath = Join-Path $dist 'index.html'
    if (-not (Test-Path -LiteralPath $indexPath -PathType Leaf)) {
        Fail 4 "Renderer-Ausgabe fehlt: $indexPath"
    }

    $files = Get-ChildItem -LiteralPath $dist -Recurse -File |
        Where-Object { $_.Name -ne 'BUILD-MANIFEST.json' } |
        Sort-Object FullName
    $entries = foreach ($f in $files) {
        $rel = [System.IO.Path]::GetRelativePath($dist, $f.FullName).Replace('\', '/')
        $hash = (Get-FileHash -LiteralPath $f.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
        [ordered]@{ path = $rel; sha256 = $hash; bytes = $f.Length }
    }
    $manifest = [ordered]@{
        schema_version = 1
        kind           = 'renderer-build'
        generated_utc  = [DateTime]::UtcNow.ToString('o')
        node           = (& node --version 2>$null)
        files          = @($entries)
    }
    $manifestPath = Join-Path $dist 'BUILD-MANIFEST.json'
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($manifestPath, ($manifest | ConvertTo-Json -Depth 6), $utf8)
    Write-Host "[build] Manifest: $manifestPath"
    Write-Host "[build] Fertig (kein Packaging in P0a)."
    exit 0
}
catch {
    Write-Host "INTERNAL: $($_.Exception.Message)" -ForegroundColor Red
    exit 4
}
