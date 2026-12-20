param(
    [string]$OutputPath = (Join-Path $PSScriptRoot "..\..\dist\VLSI-AI-Timing-Closure-Setup.exe")
)

$ErrorActionPreference = "Stop"
$repositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$installerScript = Join-Path $PSScriptRoot "install.ps1"
$iexpress = Join-Path $env:WINDIR "System32\iexpress.exe"

if (-not (Test-Path $iexpress)) {
    throw "Windows IExpress is unavailable at $iexpress."
}
if (-not (Test-Path (Join-Path $repositoryRoot "Launch Dashboard.cmd"))) {
    throw "The project launcher is missing from the repository root."
}

$resolvedOutput = [System.IO.Path]::GetFullPath($OutputPath)
$outputDirectory = Split-Path -Parent $resolvedOutput
New-Item -ItemType Directory -Path $outputDirectory -Force | Out-Null
$staging = Join-Path ([System.IO.Path]::GetTempPath()) ("vlsi-iexpress-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $staging | Out-Null

try {
    $escapedOutput = $resolvedOutput.Replace('"', '""')
    $escapedStaging = ($staging.TrimEnd('\') + '\').Replace('"', '""')
    $sed = @"
[Version]
Class=IEXPRESS
SEDVersion=3
[Options]
PackagePurpose=InstallApp
ShowInstallProgramWindow=1
HideExtractAnimation=1
UseLongFileName=1
InsideCompressed=0
CAB_FixedSize=0
CAB_ResvCodeSigning=0
RebootMode=N
InstallPrompt=%InstallPrompt%
DisplayLicense=
FinishMessage=%FinishMessage%
TargetName=$escapedOutput
FriendlyName=VLSI AI-Assisted Timing Closure
AppLaunched=powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File install.ps1
PostInstallCmd=<None>
AdminQuietInstCmd=
UserQuietInstCmd=
SourceFiles=SourceFiles
[Strings]
InstallPrompt=
FinishMessage=
FILE0="install.ps1"
[SourceFiles]
SourceFiles0=$escapedStaging
[SourceFiles0]
%FILE0%=
"@
    $sedPath = Join-Path $staging "installer.sed"
    Set-Content -LiteralPath $sedPath -Value $sed -Encoding ASCII
    Copy-Item -LiteralPath $installerScript -Destination $staging

    $process = Start-Process -FilePath $iexpress -ArgumentList @("/N", $sedPath) -Wait -PassThru
    if ($process.ExitCode -ne 0) {
        throw "IExpress failed with exit code $($process.ExitCode)."
    }
    if (-not (Test-Path $resolvedOutput) -or (Get-Item $resolvedOutput).Length -lt 4096) {
        throw "IExpress did not create a valid installer at $resolvedOutput."
    }

    Write-Output ("Installer created: {0} ({1:N0} bytes)" -f $resolvedOutput, (Get-Item $resolvedOutput).Length)
} finally {
    if (Test-Path $staging) {
        Remove-Item -LiteralPath $staging -Recurse -Force
    }
}
