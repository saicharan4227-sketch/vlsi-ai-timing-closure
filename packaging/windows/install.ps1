param(
    [string]$InstallRoot = $(if ($env:VLSI_INSTALL_ROOT) { $env:VLSI_INSTALL_ROOT } else { Join-Path $env:LOCALAPPDATA "Programs\VLSI-AI-Timing-Closure" }),
    [switch]$NoShortcut = ($env:VLSI_INSTALLER_NO_SHORTCUT -eq "1")
)

$ErrorActionPreference = "Stop"
$repository = "https://github.com/saicharan4227-sketch/vlsi-ai-timing-closure.git"
$branch = "repair/ci-hardening"

function Show-InstallMessage([string]$Message, [string]$Title, [int]$Buttons = 0) {
    Add-Type -AssemblyName System.Windows.Forms
    return [System.Windows.Forms.MessageBox]::Show($Message, $Title, $Buttons, 64)
}

$gitCommand = Get-Command git -ErrorAction SilentlyContinue
if (-not $gitCommand) {
    $knownGit = Join-Path $env:ProgramFiles "Git\cmd\git.exe"
    if (Test-Path $knownGit) {
        $gitPath = $knownGit
    } else {
        [void](Show-InstallMessage "Git for Windows is required to download and update the project. Install Git, then run this installer again." "Git is required")
        exit 1
    }
} else {
    $gitPath = $gitCommand.Source
}

$parent = Split-Path -Parent $InstallRoot
if (-not (Test-Path $parent)) {
    New-Item -ItemType Directory -Path $parent -Force | Out-Null
}

if (Test-Path $InstallRoot) {
    $isRepository = & $gitPath -C $InstallRoot rev-parse --is-inside-work-tree 2>$null
    if ($LASTEXITCODE -ne 0 -or $isRepository -ne "true") {
        [void](Show-InstallMessage "The install folder already exists and is not a Git checkout. Choose another folder or move it aside; the installer will not overwrite it.`n`n$InstallRoot" "Install folder already exists")
        exit 1
    }

    $currentBranch = & $gitPath -C $InstallRoot branch --show-current
    if ($LASTEXITCODE -ne 0 -or $currentBranch -ne $branch) {
        [void](Show-InstallMessage "The existing project checkout is on a different branch. The installer will not change it.`n`nExpected: $branch`nFound: $currentBranch" "Project update stopped")
        exit 1
    }

    $changes = & $gitPath -C $InstallRoot status --porcelain --untracked-files=all
    if ($LASTEXITCODE -ne 0 -or $changes) {
        [void](Show-InstallMessage "The existing project folder contains local changes. Commit or back them up before running the installer again; nothing was overwritten.`n`n$InstallRoot" "Project update stopped")
        exit 1
    }

    Write-Host "Updating the existing project checkout..."
    & $gitPath -C $InstallRoot pull --ff-only origin $branch
    if ($LASTEXITCODE -ne 0) {
        [void](Show-InstallMessage "Could not update the project from GitHub. Check your internet connection and retry. Existing project files were not reset." "Project update failed")
        exit 1
    }
} else {
    Write-Host "Downloading the project from its public GitHub repository..."
    & $gitPath clone --branch $branch --single-branch $repository $InstallRoot
    if ($LASTEXITCODE -ne 0) {
        [void](Show-InstallMessage "Could not download the project. Check your internet connection and retry. No EDA tools or other software were installed." "Project download failed")
        exit 1
    }
}

if (-not $NoShortcut) {
    $startMenu = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
    $shortcutPath = Join-Path $startMenu "VLSI AI Timing Closure.lnk"
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut($shortcutPath)
    $shortcut.TargetPath = Join-Path $env:WINDIR "System32\cmd.exe"
    $shortcut.Arguments = '/c ""' + (Join-Path $InstallRoot "Launch Dashboard.cmd") + '""'
    $shortcut.WorkingDirectory = $InstallRoot
    $shortcut.Description = "Launch the VLSI timing-closure dashboard and cloud upload interface"
    $shortcut.Save()
}

Write-Host "Project installed at: $InstallRoot"
Write-Host "EDA tools remain in GitHub Actions; this installer did not install local EDA software."
if (-not $NoShortcut) {
    [void](Show-InstallMessage "Installation is complete.`n`nOpen “VLSI AI Timing Closure” from the Start menu. Python 3, Git, and an authenticated GitHub CLI (gh auth login) are required to submit designs. EDA runs in GitHub Actions; no EDA software was installed locally.`n`nProject folder: $InstallRoot" "Installation complete")
}
