#requires -Version 5.1
<#
.SYNOPSIS
    P0a Test-Runner: Tool-Verifikation, Renderer-Build, Node-Tests und
    Python-Tests. Es wird nichts installiert und nichts aus dem Netz geladen.

.DESCRIPTION
    Reihenfolge:
      1. Tool-Pins prüfen (.local/tools.json vs. reale Dateien).
      2. `tsc --noEmit` für Renderer-Styping (kein Build-Artefakt).
      3. `vite build` in apps/desktop/dist.
      4. `node --test apps/desktop/tests/*.test.mjs`.
      5. Python-Tests mit gepinntem Interpreter und PYTHONPATH=engine.

    -Only filtert auf Teilschritte: 'tools', 'tsc', 'build', 'node', 'python'.

.PARAMETER Only
    Optionaler Filter; mehrere Werte als Komma-Liste, z. B. "tools,node".

.PARAMETER PytestArgs
    Zusätzliche Argumente für pytest (werden an gepinnten Python übergeben).
#>
[CmdletBinding()]
param(
    [string[]]$Only = @('tools', 'tsc', 'build', 'node', 'python'),
    [string[]]$PytestArgs = @()
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $repoRoot

function Fail([int]$code, [string]$message) {
    Write-Host "ERROR: $message" -ForegroundColor Red
    exit $code
}

# Normalisierte Filterliste (Komma und Array erlaubt).
$selected = @()
foreach ($entry in $Only) {
    if ($null -eq $entry) { continue }
    foreach ($piece in ($entry -split ',')) {
        $t = $piece.Trim()
        if ($t.Length -gt 0) { $selected += $t.ToLowerInvariant() }
    }
}
$known = @('tools', 'tsc', 'build', 'node', 'python')
foreach ($s in $selected) {
    if ($known -notcontains $s) { Fail 3 "Unbekannter Schritt: $s (erlaubt: $($known -join ', '))" }
}

$results = [ordered]@{}
function Run-Step([string]$name, [scriptblock]$action) {
    Write-Host "[test] $name"
    $code = & $action
    $results[$name] = $code
    if ($code -ne 0) {
        Write-Host "[test] $name FAILED (exit $code)" -ForegroundColor Red
    } else {
        Write-Host "[test] $name ok" -ForegroundColor Green
    }
}

try {
    if ($selected -contains 'tools') {
        Run-Step 'tools' {
            & node (Join-Path $repoRoot 'scripts/local-tools.mjs') verify
            if ($LASTEXITCODE -ne 0) { return $LASTEXITCODE } else { return 0 }
        }
    }
    if ($selected -contains 'tsc') {
        Run-Step 'tsc' {
            & npm run --silent renderer:typecheck
            if ($LASTEXITCODE -ne 0) { return $LASTEXITCODE } else { return 0 }
        }
    }
    if ($selected -contains 'build') {
        Run-Step 'build' {
            & npm run --silent renderer:build
            if ($LASTEXITCODE -ne 0) { return $LASTEXITCODE } else { return 0 }
        }
    }
    if ($selected -contains 'node') {
        Run-Step 'node' {
            $files = Get-ChildItem -LiteralPath (Join-Path $repoRoot 'apps/desktop/tests') -Filter '*.test.mjs' -File -ErrorAction SilentlyContinue
            if ($null -eq $files -or $files.Count -eq 0) {
                Write-Host '[test] keine node --test Dateien vorhanden'
                return 0
            }
            & node --test $files.FullName
            if ($LASTEXITCODE -ne 0) { return $LASTEXITCODE } else { return 0 }
        }
    }
    if ($selected -contains 'python') {
        Run-Step 'python' {
            $env:PYTHONPATH = (Join-Path $repoRoot 'engine')
            $pytest = @('-m', 'pytest', '-c', (Join-Path $repoRoot 'engine/pyproject.toml'))
            $paths = @(
                (Join-Path $repoRoot 'engine/tests'),
                (Join-Path $repoRoot 'scripts/test_toolchain.py')
            )
            foreach ($p in $paths) {
                if (Test-Path -LiteralPath $p) { $pytest += $p }
            }
            if ($PytestArgs.Count -gt 0) { $pytest += $PytestArgs }
            & node (Join-Path $repoRoot 'scripts/local-tools.mjs') run-python -- @pytest
            $code = $LASTEXITCODE
            Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
            return $code
        }
    }
}
catch {
    Write-Host "INTERNAL: $($_.Exception.Message)" -ForegroundColor Red
    exit 4
}

$failures = $results.GetEnumerator() | Where-Object { $_.Value -ne 0 }
if ($failures) {
    Write-Host "`n[test] Fehlgeschlagene Schritte:" -ForegroundColor Red
    foreach ($f in $failures) { Write-Host "  - $($f.Key) (exit $($f.Value))" }
    exit 2
}
Write-Host "`n[test] Alle Schritte erfolgreich" -ForegroundColor Green
exit 0
