#requires -Version 5.1
<#
.SYNOPSIS
  Lokaler Developer-Installer fuer Foley Sound Studio.
.DESCRIPTION
  Installiert ein Payload-Verzeichnis nach -Destination, geprueft ueber den
  erwarteten SHA-256-Hash der manifest.json (keine Signaturpruefung).
  Kein Admin, keine Registry, keine Shortcuts, keine Loeschungen.
  Reihenfolge: Manifest-Hash -> Manifest-Schema -> Payload-Groesse -> Pre-Copy-Hashes ->
  Kopie in Staging -> Post-Copy-Hashes -> tools.json -> Start-Foley.cmd -> Directory.Move.
.PARAMETER PackageDir
  Verzeichnis mit Install.ps1, manifest.json und payload\.
.PARAMETER ManifestSha256
  Erwarteter SHA-256 des manifest.json (hex, lowercase oder uppercase, 64 Zeichen).
.PARAMETER Destination
  Absoluter Zielordner. Standard: %LOCALAPPDATA%\Programs\FoleySoundStudio-Dev.
#>
[CmdletBinding()]
param(
  [string]$PackageDir = $PSScriptRoot,
  [Parameter(Mandatory = $true)][string]$ManifestSha256,
  [string]$Destination
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$scriptFailed = $false

function Fail([string]$code, [string]$detail) {
  Write-Error -ErrorAction Continue ("PACKAGE_INSTALL_FAILED {0}: {1}" -f $code, $detail)
  exit 2
}

function Get-Sha256File([string]$path) {
  $sha = [System.Security.Cryptography.SHA256]::Create()
  try {
    $fs = [System.IO.File]::Open($path, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, [System.IO.FileShare]::Read)
    try { return ([System.BitConverter]::ToString($sha.ComputeHash($fs)) -replace '-', '').ToLowerInvariant() }
    finally { $fs.Dispose() }
  } finally { $sha.Dispose() }
}

function Test-Reparse([string]$path) {
  return (([System.IO.File]::GetAttributes($path) -band [System.IO.FileAttributes]::ReparsePoint) -ne 0)
}

function Assert-NoReparseChain([string]$root, [string]$relative) {
  $cur = $root
  foreach ($seg in $relative.Split('/')) {
    $cur = [System.IO.Path]::Combine($cur, $seg)
    if ([System.IO.File]::Exists($cur) -and (Test-Reparse $cur)) { Fail 'REPARSE_POINT' $relative }
    if ([System.IO.Directory]::Exists($cur) -and (Test-Reparse $cur)) { Fail 'REPARSE_POINT' $relative }
  }
}

function Assert-SafeRelative([string]$relative) {
  if ([string]::IsNullOrEmpty($relative)) { Fail 'PATH_EMPTY' '(leer)' }
  if ($relative.Contains('..')) { Fail 'PATH_TRAVERSAL' $relative }
  if ($relative.StartsWith('/')) { Fail 'PATH_ABSOLUTE' $relative }
  if ($relative.Contains('\')) { Fail 'PATH_BACKSLASH' $relative }
  if ($relative.Length -ge 2 -and $relative[1] -eq ':') { Fail 'PATH_DRIVE' $relative }
  if ($relative.Contains(':')) { Fail 'PATH_ADS_OR_DRIVE' $relative }
  foreach ($bad in [System.IO.Path]::GetInvalidPathChars()) { if ($relative.IndexOf($bad) -ge 0) { Fail 'PATH_INVALID_CHAR' $relative } }
  $segs = $relative.Split('/')
  foreach ($s in $segs) {
    if ($s -eq '' -or $s -eq '.' -or $s -eq '..') { Fail 'PATH_SEGMENT' $relative }
    if ($s.TrimEnd('.', ' ') -ne $s) { Fail 'PATH_SEGMENT' $relative }
    if ($s -match '^(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\.|$)') { Fail 'PATH_RESERVED' $relative }
  }
}

if ($ManifestSha256 -notmatch '^[0-9a-fA-F]{64}$') { Fail 'MANIFEST_HASH_FORMAT' 'erwartet 64 Hex-Zeichen' }
$ManifestSha256 = $ManifestSha256.ToLowerInvariant()

if (-not [System.IO.Path]::IsPathRooted($PackageDir)) { Fail 'PACKAGE_NOT_ABSOLUTE' $PackageDir }
$PackageDir = [System.IO.Path]::GetFullPath($PackageDir)
if (-not [System.IO.Directory]::Exists($PackageDir)) { Fail 'PACKAGE_NOT_FOUND' $PackageDir }

if (-not $Destination) { $Destination = [System.IO.Path]::Combine($env:LOCALAPPDATA, 'Programs', 'FoleySoundStudio-Dev') }
if (-not [System.IO.Path]::IsPathRooted($Destination)) { Fail 'DESTINATION_NOT_ABSOLUTE' $Destination }
$Destination = [System.IO.Path]::GetFullPath($Destination).TrimEnd('\')

$manifestPath = [System.IO.Path]::Combine($PackageDir, 'manifest.json')
$payloadPath  = [System.IO.Path]::Combine($PackageDir, 'payload')
if (-not [System.IO.File]::Exists($manifestPath)) { Fail 'MANIFEST_MISSING' $manifestPath }
if (-not [System.IO.Directory]::Exists($payloadPath)) { Fail 'PAYLOAD_MISSING' $payloadPath }
if (Test-Reparse $payloadPath) { Fail 'REPARSE_POINT' 'payload' }

if ((Get-Sha256File $manifestPath) -ne $ManifestSha256) { Fail 'MANIFEST_HASH_MISMATCH' 'manifest.json' }

# Manifest klein: einfaches Parsen per ConvertFrom-Json ist hier ok (keine Massenliste).
$manifest = [System.IO.File]::ReadAllText($manifestPath, [System.Text.Encoding]::UTF8) | ConvertFrom-Json
if ($null -eq $manifest -or $manifest.schema_version -ne 1) { Fail 'MANIFEST_SCHEMA' 'schema_version != 1' }
if ($null -eq $manifest.files -or $null -eq $manifest.tools) { Fail 'MANIFEST_SHAPE' 'files/tools fehlen' }

# Dateiliste einsammeln (case-folding Duplikate verhindern).
$fileProps = @()
foreach ($p in $manifest.files.PSObject.Properties) { $fileProps += , @($p.Name, [string]$p.Value) }
$seen = @{}
$expected = New-Object 'System.Collections.Generic.List[string]'
foreach ($pair in $fileProps) {
  $rel = $pair[0]; $hash = $pair[1]
  Assert-SafeRelative $rel
  if ($hash -notmatch '^[0-9a-fA-F]{64}$') { Fail 'FILE_HASH_FORMAT' $rel }
  $key = $rel.ToLowerInvariant()
  if ($seen.ContainsKey($key)) { Fail 'DUPLICATE_PATH' $rel }
  $seen[$key] = $true
  $expected.Add($key)
}

# Payload-Dateiliste per geprueftem rekursiven Enumerieren, jede Datei muss im Manifest stehen.
$payloadFiles = New-Object 'System.Collections.Generic.List[string]'
$stack = New-Object 'System.Collections.Generic.Stack[string]'
$stack.Push($payloadPath)
while ($stack.Count -gt 0) {
  $dir = $stack.Pop()
  foreach ($f in [System.IO.Directory]::EnumerateFiles($dir)) {
    if (Test-Reparse $f) { Fail 'REPARSE_POINT' $f }
    $payloadFiles.Add($f)
  }
  foreach ($d in [System.IO.Directory]::EnumerateDirectories($dir)) {
    if (Test-Reparse $d) { Fail 'REPARSE_POINT' $d }
    $stack.Push($d)
  }
}
$payloadRel = @{}
foreach ($pf in $payloadFiles) {
  $rel = $pf.Substring($payloadPath.Length + 1).Replace('\', '/')
  Assert-SafeRelative $rel
  $key = $rel.ToLowerInvariant()
  if ($payloadRel.ContainsKey($key)) { Fail 'DUPLICATE_PATH' $rel }
  $payloadRel[$key] = $pf
  if (-not $seen.ContainsKey($key)) { Fail 'EXTRA_FILE' $rel }
}
foreach ($key in $expected) { if (-not $payloadRel.ContainsKey($key)) { Fail 'MISSING_FILE' $key } }

# Tool-Pins pruefen (5 Stueck, jeweils im files-Set).
$toolKeys = @('python', 'node', 'ffmpeg', 'ffprobe', 'electron')
$toolRel = @{}
foreach ($tk in $toolKeys) {
  $tv = $manifest.tools.$tk
  if ($null -eq $tv) { Fail 'TOOL_MISSING' $tk }
  $rel = $null
  if ($tv -is [string]) { $rel = $tv } elseif ($null -ne $tv.path) { $rel = [string]$tv.path }
  if ([string]::IsNullOrEmpty($rel)) { Fail 'TOOL_PATH_MISSING' $tk }
  Assert-SafeRelative $rel
  $key = $rel.ToLowerInvariant()
  if (-not $seen.ContainsKey($key)) { Fail 'TOOL_NOT_IN_FILES' $tk }
  $toolRel[$tk] = $rel
}

# Zielpruefung: kein Ueberschreiben.
if ([System.IO.Directory]::Exists($Destination) -or [System.IO.File]::Exists($Destination)) { Fail 'DESTINATION_EXISTS' $Destination }
$destParent = [System.IO.Path]::GetDirectoryName($Destination)
if ([string]::IsNullOrEmpty($destParent)) { $destParent = [System.IO.Path]::GetPathRoot($Destination) }
if (-not [System.IO.Directory]::Exists($destParent)) { Fail 'DESTINATION_PARENT_MISSING' $destParent }

# Pre-Copy-Hashes.
foreach ($pair in $fileProps) {
  $rel = $pair[0]; $want = $pair[1].ToLowerInvariant()
  $src = $payloadRel[$rel.ToLowerInvariant()]
  if ((Get-Sha256File $src) -ne $want) { Fail 'PRE_HASH_MISMATCH' $rel }
}

# Staging als einzigartiger Geschwisterordner.
$installId = [Guid]::NewGuid().ToString('N').Substring(0, 12)
$stagingName = '.foley-install-' + $installId
$staging = [System.IO.Path]::Combine($destParent, $stagingName)
try {
  [System.IO.Directory]::CreateDirectory($staging) | Out-Null
  foreach ($pair in $fileProps) {
    $rel = $pair[0]
    $src = $payloadRel[$rel.ToLowerInvariant()]
    $dst = [System.IO.Path]::Combine($staging, $rel.Replace('/', '\'))
    [System.IO.Directory]::CreateDirectory([System.IO.Path]::GetDirectoryName($dst)) | Out-Null
    [System.IO.File]::Copy($src, $dst, $false)
  }
  # Post-Copy-Hashes.
  foreach ($pair in $fileProps) {
    $rel = $pair[0]; $want = $pair[1].ToLowerInvariant()
    $dst = [System.IO.Path]::Combine($staging, $rel.Replace('/', '\'))
    if (-not [System.IO.File]::Exists($dst)) { Fail 'POST_COPY_MISSING' $rel }
    if ((Get-Sha256File $dst) -ne $want) { Fail 'POST_HASH_MISMATCH' $rel }
  }

  # Aufloesungsmap fuer tools.json: electron liegt unter node_modules/electron/dist,
  # die uebrigen Tools unter runtime bzw. python.exe. Der Manifest-Eintrag
  # (tools.<k>) bleibt der Payload-Relativpfad, damit die Pruefungen oben gueltig
  # bleiben; hier wird auf die echten Endpfade aufgeloest, die engine und
  # local-tools.mjs nach Validierung erwarten.
  $toolResolved = @{
    python   = 'python.exe'
    node     = 'runtime/node.exe'
    ffmpeg   = 'runtime/ffmpeg.exe'
    ffprobe  = 'runtime/ffprobe.exe'
    electron = 'node_modules/electron/dist/electron.exe'
  }
  $finalRoot = $Destination
  $toolsObj = [ordered]@{}
  foreach ($tk in $toolKeys) {
    $rel = $toolResolved[$tk]
    $abs = [System.IO.Path]::Combine($finalRoot, $rel.Replace('/', '\'))
    $hash = $null
    foreach ($pair in $fileProps) {
      if ($pair[0].ToLowerInvariant() -eq $rel.ToLowerInvariant()) { $hash = $pair[1].ToLowerInvariant(); break }
    }
    if ($null -eq $hash) { Fail 'TOOL_NOT_RESOLVED' $tk }
    $toolsObj[$tk] = [ordered]@{ path = $abs; sha256 = $hash }
  }
  $toolsJson = [ordered]@{ schema_version = 1; tools = $toolsObj } | ConvertTo-Json -Depth 6
  $localDir = [System.IO.Path]::Combine($staging, '.local')
  [System.IO.Directory]::CreateDirectory($localDir) | Out-Null
  $toolsJsonPath = [System.IO.Path]::Combine($localDir, 'tools.json')
  $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
  [System.IO.File]::WriteAllText($toolsJsonPath, $toolsJson, $utf8NoBom)

  # Start-Foley.cmd: relative Pfade zum Skriptstandort, keine Untrusted-Interpolation.
  $launcherLines = @(
    '@echo off',
    'setlocal',
    'pushd "%~dp0"',
    'if not exist "node_modules\electron\dist\electron.exe" (echo FEHLT: node_modules\electron\dist\electron.exe 1>&2 & popd & exit /b 1)',
    'if not exist "package.json" (echo FEHLT: package.json 1>&2 & popd & exit /b 1)',
    'if not exist "apps\desktop\main\index.mjs" (echo FEHLT: apps\desktop\main\index.mjs 1>&2 & popd & exit /b 1)',
    '"node_modules\electron\dist\electron.exe" . %*',
    'set RC=%ERRORLEVEL%',
    'popd',
    'endlocal & exit /b %RC%'
  )
  $launcherPath = [System.IO.Path]::Combine($staging, 'Start-Foley.cmd')
  [System.IO.File]::WriteAllText($launcherPath, ($launcherLines -join "`r`n") + "`r`n", (New-Object System.Text.ASCIIEncoding))

  # Atomarer Move.
  [System.IO.Directory]::Move($staging, $Destination)
  Write-Output ("PACKAGE_INSTALLED {0}" -f $Destination)
} catch {
  $scriptFailed = $true
  if ([System.IO.Directory]::Exists($staging)) {
    try { [System.IO.Directory]::Delete($staging, $true) } catch { }
  }
  if ($_.Exception -is [System.Management.Automation.MethodInvocationException]) { throw }
  Fail 'INSTALL_EXCEPTION' $_.Exception.Message
}

if ($scriptFailed) { exit 1 }
exit 0
