#requires -Version 5.1
<#
Reproduzierbarer Engineering-Benchmark (PowerShell-Launcher).
Liest die lokale Toolkonfiguration (.local/tools.json) für den Python-Pfad,
ruft scripts/benchmark.py auf und schreibt .local/benchmark.json.
Keine Downloads, keine Freigabe, keine Hörbeurteilung.
#>
[CmdletBinding()]
param(
    [string]$Out = ""
)

$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$engineDir = Split-Path -Parent $scriptDir
$repoDir = Split-Path -Parent $engineDir

$toolsPath = Join-Path $repoDir ".local/tools.json"
if (-not (Test-Path -LiteralPath $toolsPath)) {
    Write-Error "Toolkonfiguration nicht gefunden: $toolsPath"
    exit 2
}

$tools = Get-Content -LiteralPath $toolsPath -Raw | ConvertFrom-Json
$python = $null
if ($tools.PSObject.Properties.Name -contains "tools" -and $null -ne $tools.tools.python) {
    $pyObj = $tools.tools.python
    if ($pyObj -is [string]) {
        $python = $pyObj
    } elseif ($pyObj.PSObject.Properties.Name -contains "path") {
        $python = $pyObj.path
    }
}
if ([string]::IsNullOrWhiteSpace($python)) {
    $python = "python"
}

if ([string]::IsNullOrWhiteSpace($Out)) {
    $Out = Join-Path $repoDir ".local/benchmark.json"
}

$benchmarkPy = Join-Path $scriptDir "benchmark.py"
if (-not (Test-Path -LiteralPath $benchmarkPy)) {
    Write-Error "Benchmark-Skript nicht gefunden: $benchmarkPy"
    exit 2
}

Push-Location -LiteralPath $engineDir
try {
    & $python $benchmarkPy --out $Out
    if ($LASTEXITCODE -ne 0) {
        Write-Error "Benchmark fehlgeschlagen (Exitcode $LASTEXITCODE)"
        exit $LASTEXITCODE
    }
} finally {
    Pop-Location
}
exit 0
