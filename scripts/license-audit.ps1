$ErrorActionPreference='Stop'
Set-Location -Path (Split-Path -Parent $PSScriptRoot)
$py='.venv/Scripts/python.exe'
Write-Host ">>> $py -B scripts/inventory.py"
& $py -B scripts/inventory.py
if($LASTEXITCODE -ne 0){ exit $LASTEXITCODE }
