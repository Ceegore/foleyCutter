param([string]$PackageOutput)
$ErrorActionPreference='Stop'
Set-Location -Path (Split-Path -Parent $PSScriptRoot)
function Invoke-Step([string]$exe,[string[]]$a){ Write-Host ">>> $exe $($a -join ' ')"; & $exe @a; if($LASTEXITCODE -ne 0){ exit $LASTEXITCODE } }
Invoke-Step 'npm' @('run','renderer:typecheck')
Invoke-Step 'npm' @('run','renderer:build')
if($PackageOutput){
  Invoke-Step '.venv/Scripts/python.exe' @('-B','scripts/package.py','build','--output',$PackageOutput)
} else {
  Write-Host "PackageOutput nicht angegeben: nur Typecheck und Renderer-Build ausgeführt."
}
