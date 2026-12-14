#Requires -Version 5.1
<#
.SYNOPSIS
    P0a doctor: sechs Schritte, keine Installation, keine Freigabe.

.DESCRIPTION
    Ruft ausschliesslich lokal vorhandene, vom Menschen eingetragene Werkzeuge
    ueber scripts/toolchain.py auf. Zusaetzlich werden die mitgelieferten
    Referenzwerkzeuge scripts/reference/doctor.py und
    scripts/reference/license_inventory.py unveraendert ausgefuehrt, um ihre
    Beobachtungen in denselben neuen Reportordner abzulegen.

    Alle Ausgaben gehen in neue Zielordner unterhalb von .local/reports/.
    Existierende Pfade werden nicht ueberschrieben.

.PARAMETER Enroll
    Fehlende .local/tools.json erzeugen (explizite Enrollment). Ohne diesen
    Schalter wird eine vorhandene Datei erwartet.

.PARAMETER Config
    Pfad zur tools.json (Default: <repo>/.local/tools.json).

.PARAMETER Label
    Optionales Suffix fuer den Reportordner.

.EXAMPLE
    powershell -NoProfile -ExecutionPolicy Bypass -File scripts/doctor.ps1 `
        -Enroll `
        -Python  "C:/Program Files/Python312/python.exe" `
        -Node    "C:/Program Files/nodejs/node.exe" `
        -FFmpeg  "C:/ffmpeg/bin/ffmpeg.exe" `
        -FFprobe "C:/ffmpeg/bin/ffprobe.exe" `
        -Electron "C:/electron/electron.exe"
#>
param(
    [switch]$Enroll,
    [string]$Config = "",
    [string]$Label = "",
    [string]$Python = "",
    [string]$Node = "",
    [string]$FFmpeg = "",
    [string]$FFprobe = "",
    [string]$Electron = "",
    [string]$NpmLock = ""
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
if (-not $Config) {
    $Config = Join-Path $RepoRoot '.local/tools.json'
}
$Script = Join-Path $PSScriptRoot 'toolchain.py'
$RefDir = Join-Path $PSScriptRoot 'reference'
$RefDoctor = Join-Path $RefDir 'doctor.py'
$RefLicense = Join-Path $RefDir 'license_inventory.py'

function Fail([int]$Code, [string]$Message) {
    Write-Host "FEHLER ($Code): $Message" -ForegroundColor Red
    exit $Code
}

if (-not (Test-Path $Script)) { Fail 3 "toolchain.py fehlt: $Script" }
if (-not (Test-Path $RefDoctor)) { Fail 3 "Referenz-Doctor fehlt: $RefDoctor" }
if (-not (Test-Path $RefLicense)) { Fail 3 "Referenz-Lizenzinventar fehlt: $RefLicense" }

# --- 1. Enrollment (explizit)
if ($Enroll) {
    foreach ($name in 'Python','Node','FFmpeg','FFprobe','Electron') {
        $val = Get-Variable -Name $name -ValueOnly
        if (-not $val) { Fail 3 "Fuer -Enroll wird -$name mit absolutem Pfad benoetigt." }
    }
    & $Python -B $Script enroll --config $Config `
        --python $Python --node $Node --ffmpeg $FFmpeg --ffprobe $FFprobe --electron $Electron
    if ($LASTEXITCODE -ne 0) { Fail $LASTEXITCODE "Enrollment fehlgeschlagen (Exit $LASTEXITCODE)." }
}

if (-not (Test-Path $Config)) { Fail 3 "tools.json fehlt. Erst mit -Enroll erzeugen." }

# Ausgewaehlter Python aus der Enrollment-Datei statt PATH.
$cfg = Get-Content -Raw -LiteralPath $Config | ConvertFrom-Json
$EnrolledPython = [string]$cfg.tools.python.path
if (-not $EnrolledPython -or -not (Test-Path -LiteralPath $EnrolledPython)) {
    Fail 3 "python.path in tools.json ungueltig: $EnrolledPython"
}

# --- 2. Verify
$Stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$Tag = if ($Label) { "-$Label" } else { '' }
$VerifyDir = Join-Path $RepoRoot ".local/reports/verify-$Stamp$Tag"
if (Test-Path -LiteralPath $VerifyDir) { Fail 3 "Zielordner existiert bereits: $VerifyDir" }
& $EnrolledPython -B $Script verify --config $Config --out $VerifyDir
$verifyCode = $LASTEXITCODE
if ($verifyCode -ne 0) {
    Fail 2 "Verifikation fehlgeschlagen (Exit $verifyCode). Siehe $VerifyDir."
}

# --- 3. Report (doctor + Inventare)
$ReportDir = Join-Path $RepoRoot ".local/reports/doctor-$Stamp$Tag"
if (Test-Path -LiteralPath $ReportDir) { Fail 3 "Zielordner existiert bereits: $ReportDir" }
$ReportArgs = @('-B', $Script, 'report', '--config', $Config, '--out', $ReportDir)
if ($NpmLock) { $ReportArgs += @('--npm-lock', $NpmLock) }
& $EnrolledPython @ReportArgs
if ($LASTEXITCODE -ne 0) { Fail $LASTEXITCODE "Report fehlgeschlagen (Exit $LASTEXITCODE)." }

# --- 4. Referenz-Doctor (unveraendert), Beobachtung in eigenem Unterordner.
# Die Referenz-CLI erfragt den Python-Pfad NICHT als separates Argument; der
# ausgewaehlte Interpreter ist bereits der laufende Prozess.
$RefDoctorOut = Join-Path $ReportDir 'reference'
if (Test-Path -LiteralPath $RefDoctorOut) { Fail 3 "Zielordner existiert bereits: $RefDoctorOut" }
$RefDoctorArgs = @('-B', $RefDoctor, '--out', $RefDoctorOut,
    '--node', $cfg.tools.node.path,
    '--ffmpeg', $cfg.tools.ffmpeg.path,
    '--ffprobe', $cfg.tools.ffprobe.path,
    '--electron', $cfg.tools.electron.path,
    '--execute-approved-tools')
& $EnrolledPython @RefDoctorArgs
$refCode = $LASTEXITCODE
# Exit 2 = fehlende Voraussetzungen, noch immer Beobachtung; andere Fehler blockieren.
if ($refCode -notin 0, 2) { Fail $refCode "Referenz-Doctor fehlgeschlagen (Exit $refCode)." }

# --- 5. Referenz-Lizenzinventar (unveraendert), nie Freigabe
$RefLicenseOut = Join-Path $ReportDir 'python_inventory_reference.json'
if (Test-Path -LiteralPath $RefLicenseOut) { Fail 3 "Datei existiert bereits: $RefLicenseOut" }
$LicenseArgs = @('-B', $RefLicense, '--out', $RefLicenseOut)
if ($NpmLock) { $LicenseArgs += @('--npm-lock', $NpmLock) }
& $EnrolledPython @LicenseArgs
if ($LASTEXITCODE -ne 0) { Fail $LASTEXITCODE "Lizenzinventar fehlgeschlagen (Exit $LASTEXITCODE)." }

# --- 6. Zusammenfassung
$Summary = [ordered]@{
    status             = 'observations_only'
    approved           = $false
    verify_dir         = $VerifyDir
    report_dir         = $ReportDir
    reference_exit     = $refCode
    npm_lock_collected = [bool]$NpmLock
}
$SummaryPath = Join-Path $RepoRoot ".local/reports/summary-$Stamp$Tag.json"
if (Test-Path -LiteralPath $SummaryPath) { Fail 3 "Datei existiert bereits: $SummaryPath" }
($Summary | ConvertTo-Json -Depth 4) | Set-Content -LiteralPath $SummaryPath -Encoding utf8

Write-Host "P0a-Belege: $VerifyDir ; $ReportDir"
Write-Host "Zusammenfassung: $SummaryPath"
Write-Host "Hinweis: Beobachtung, KEINE Produkt-/Lizenzfreigabe." -ForegroundColor Yellow
exit 0
