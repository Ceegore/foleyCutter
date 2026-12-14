#Requires -Version 7.0
<#
.SYNOPSIS
  Bootstrap/Verifikation des lokalen Foley Sound Studio.
.DESCRIPTION
  Ohne -Install: prueft gepinnte Tools (.local/tools.json) und beendet mit dessen Exitcode.
  Mit -Install: richtet eine frische Repo-Kopie ein. Nutzt ausschliesslich angegebene,
  bereits freigegebene Artefakte; keine Downloads, keine globalen Veraenderungen.
#>
[CmdletBinding()]
param(
  [switch]$Install,
  [string]$Python,
  [string]$Uv,
  [string]$UvSha256,
  [string]$ElectronArchive
)

$ErrorActionPreference = 'Stop'
$script:Root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $script:Root

function Fail([string]$code, [string]$detail) {
  [Console]::Error.WriteLine("BOOTSTRAP_ERROR: ${code}: $detail")
  exit 2
}

if (-not $Install) {
  & node scripts/local-tools.mjs verify
  exit $LASTEXITCODE
}

# --- -Install: Argumentpruefung -------------------------------------------------
if ([string]::IsNullOrWhiteSpace($Python))      { Fail 'ARG_MISSING' '-Python (absoluter Pfad zu python 3.12.15)' }
if ([string]::IsNullOrWhiteSpace($Uv))          { Fail 'ARG_MISSING' '-Uv (absoluter Pfad zu uv.exe)' }
if ([string]::IsNullOrWhiteSpace($UvSha256))    { Fail 'ARG_MISSING' '-UvSha256 (SHA-256 hex)' }
if ([string]::IsNullOrWhiteSpace($ElectronArchive)) { Fail 'ARG_MISSING' '-ElectronArchive (Pfad zu electron-v43.2.0-win32-x64.zip)' }
foreach ($p in @($Python, $Uv, $ElectronArchive)) {
  if (-not [System.IO.Path]::IsPathRooted($p)) { Fail 'PATH_NOT_ABSOLUTE' $p }
  if (-not (Test-Path -LiteralPath $p -PathType Leaf)) { Fail 'PATH_NOT_FOUND' $p }
}
if ($UvSha256 -notmatch '^[0-9a-f]{64}$') { Fail 'SHA256_INVALID' 'UvSha256 muss 64 Kleinbuchstaben-Hex sein' }

$actualUv = (Get-FileHash -LiteralPath $Uv -Algorithm SHA256).Hash.ToLowerInvariant()
if ($actualUv -ne $UvSha256) { Fail 'UV_SHA256_MISMATCH' "erwartet $UvSha256, gefunden $actualUv" }

# --- Caches ausschliesslich skriptlokal unter .local ----------------------------
$cacheRoot = Join-Path $script:Root '.local\cache'
New-Item -ItemType Directory -Force -Path $cacheRoot | Out-Null
$env:UV_CACHE_DIR      = Join-Path $cacheRoot 'uv'
$env:PIP_CACHE_DIR     = Join-Path $cacheRoot 'pip'
$env:npm_config_cache  = Join-Path $cacheRoot 'npm'
$env:npm_config_fund   = 'false'
$env:npm_config_audit  = 'false'
$env:PYTHONNOUSERSITE  = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'

function Invoke-Checked([string]$label, [string]$exe, [string[]]$argv) {
  & $exe @argv
  if ($LASTEXITCODE -ne 0) { Fail 'COMMAND_FAILED' "$label (exit $LASTEXITCODE)" }
}

# --- Virtuelle Umgebung -----------------------------------------------------------
$venvDir     = Join-Path $script:Root '.venv'
$venvPython  = Join-Path $venvDir 'Scripts\python.exe'
if (-not (Test-Path -LiteralPath $venvPython -PathType Leaf)) {
  Invoke-Checked 'venv' $Python @('-m', 'venv', $venvDir)
}
Invoke-Checked 'uv pip sync' $Uv @(
  'pip', 'sync', '--require-hashes', '--only-binary', ':all:',
  '--python', $venvPython, 'locks/python-win-x64.txt'
)

# --- npm-Abhaengigkeiten ----------------------------------------------------------
Invoke-Checked 'npm ci' 'npm.cmd' @('ci', '--ignore-scripts', '--no-fund', '--no-audit')

# --- Electron-Distribution (nur, wenn noch nicht vorhanden; nie ueberschreiben) ---
$electronDir  = Join-Path $script:Root 'node_modules\electron'
$distDir      = Join-Path $electronDir 'dist'
$pathTxt      = Join-Path $electronDir 'path.txt'
$checksumFile = Join-Path $electronDir 'checksums.json'
$archiveName  = [System.IO.Path]::GetFileName($ElectronArchive)

if (Test-Path -LiteralPath $distDir) { Fail 'DIST_EXISTS' "$distDir existiert bereits; wird nicht ueberschrieben" }
if (-not (Test-Path -LiteralPath $checksumFile -PathType Leaf)) { Fail 'CHECKSUMS_MISSING' $checksumFile }
$sums = Get-Content -LiteralPath $checksumFile -Raw | ConvertFrom-Json
$expected = $sums.PSObject.Properties[$archiveName]
if ($null -eq $expected -or [string]::IsNullOrWhiteSpace($expected.Value)) {
  Fail 'CHECKSUM_ENTRY_MISSING' "kein Eintrag fuer $archiveName in checksums.json"
}
$actualZip = (Get-FileHash -LiteralPath $ElectronArchive -Algorithm SHA256).Hash.ToLowerInvariant()
if ($actualZip -ne ([string]$expected.Value).ToLowerInvariant()) {
  Fail 'ELECTRON_SHA256_MISMATCH' "erwartet $($expected.Value), gefunden $actualZip"
}
New-Item -ItemType Directory -Force -Path $electronDir | Out-Null
Expand-Archive -LiteralPath $ElectronArchive -DestinationPath $distDir -Force
if (-not (Test-Path -LiteralPath (Join-Path $distDir 'electron.exe') -PathType Leaf)) {
  Fail 'ELECTRON_EXE_MISSING' "$distDir\electron.exe"
}
[System.IO.File]::WriteAllText($pathTxt, 'electron.exe', (New-Object System.Text.UTF8Encoding($false)))

Write-Output ''
Write-Output 'Bootstrap abgeschlossen. Naechste Schritte (separat, nicht Teil dieses Skripts):'
Write-Output '  1. Gepinnte Tools enroln und .local/tools.json mit absoluten Pfaden und SHA-256 schreiben.'
Write-Output '  2. node scripts/local-tools.mjs verify'
Write-Output '  3. npm run test:node / npm run test:python / npm run renderer:typecheck'
exit 0
