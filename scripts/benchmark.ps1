$ErrorActionPreference='Stop'
Set-Location -Path (Split-Path -Parent $PSScriptRoot)
$py='.venv/Scripts/python.exe'
$ts=(Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ')
$out=".local/benchmark-$ts.json"
Write-Host ">>> $py -B engine/scripts/benchmark.py --out $out"
& $py -B engine/scripts/benchmark.py --out $out
if($LASTEXITCODE -ne 0){ exit $LASTEXITCODE }
