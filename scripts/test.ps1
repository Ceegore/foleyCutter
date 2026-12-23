param([ValidateSet("all","engine","desktop","e2e","quick")][string]$Suite="all")
$ErrorActionPreference='Stop'
Set-Location -Path (Split-Path -Parent $PSScriptRoot)
$py='.venv/Scripts/python.exe'
$env:PYTHONPATH='engine'
function Invoke-Step([string]$exe,[string[]]$a){ Write-Host ">>> $exe $($a -join ' ')"; & $exe @a; if($LASTEXITCODE -ne 0){ exit $LASTEXITCODE } }
switch($Suite){
 'engine' { Invoke-Step $py @('-B','-m','pytest','-v','--tb=short','engine/tests','scripts/test_toolchain.py','scripts/test_win_metrics.py') }
 'desktop' { Invoke-Step 'npm' @('run','renderer:typecheck'); Invoke-Step 'npm' @('run','renderer:build'); Invoke-Step 'npm' @('run','test:node') }
 'e2e' { Invoke-Step 'node' @('--test','apps/desktop/tests/journey.e2e.mjs'); Invoke-Step 'node' @('--test','apps/desktop/tests/product.e2e.mjs'); Invoke-Step 'node' @('--test','apps/desktop/tests/blackspots.e2e.mjs'); Invoke-Step 'node' @('--test','apps/desktop/tests/boot.e2e.mjs'); Invoke-Step 'node' @('--test','apps/desktop/tests/language.e2e.mjs') }
 'quick' { Invoke-Step 'node' @('--test','apps/desktop/tests/bridge.test.mjs','apps/desktop/tests/import_windows.test.mjs'); Invoke-Step $py @('-B','-m','pytest','-v','--tb=short','engine/tests/test_store.py') }
 'all' { Invoke-Step $py @('-B','-m','pytest','-v','--tb=short','engine/tests','scripts/test_toolchain.py','scripts/test_win_metrics.py'); Invoke-Step 'npm' @('run','renderer:typecheck'); Invoke-Step 'npm' @('run','renderer:build'); Invoke-Step 'npm' @('run','test:node'); Invoke-Step 'node' @('--test','apps/desktop/tests/journey.e2e.mjs'); Invoke-Step 'node' @('--test','apps/desktop/tests/product.e2e.mjs'); Invoke-Step 'node' @('--test','apps/desktop/tests/blackspots.e2e.mjs'); Invoke-Step 'node' @('--test','apps/desktop/tests/boot.e2e.mjs'); Invoke-Step 'node' @('--test','apps/desktop/tests/language.e2e.mjs') }
}
