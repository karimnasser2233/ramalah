# Ramalah - Brain (Component 1 of 7)
# hermes-install.ps1 - Install Hermes Agent (Nous Research) on Windows 11
#
# WHAT THIS DOES
#   1. Checks the Windows version (Hermes Desktop needs Win 11 22H2+;
#      the CLI installer below works on Windows 11 generally).
#   2. Runs the OFFICIAL Hermes installer for native Windows (PowerShell).
#      Source: the official Hermes installation guide
#      (hermes-agent.nousresearch.com/docs/getting-started/installation,
#      verified 2026-11-26). The installer bootstraps uv, Python 3.14,
#      Node.js, ripgrep, ffmpeg and a portable Git Bash - no admin needed.
#   3. Verifies the install with `hermes --version` and `hermes doctor`.
#   4. Prints the next steps (Gemini key, config, Telegram gateway).
#
# HOW TO RUN (on Karim's Windows 11 laptop - WINDOWS-ONLY script)
#   "Run as administrator" is NOT required.
#   In PowerShell:
#       Set-ExecutionPolicy -Scope CurrentUser RemoteSigned   # once, if scripts are blocked
#       cd C:\path\to\ramalah\brain
#       .\hermes-install.ps1
#
# ALTERNATIVE - Hermes Desktop app (easiest, GUI instead of CLI):
#   Windows 11 22H2 (build 10.0.22621.0) or later, x64 or ARM64:
#   download the .appinstaller from the Hermes website
#   or install from the Microsoft Store, then run `hermes desktop`
#   after a CLI install if you want the app too. If the Desktop bundle
#   does not apply to your Windows build, use THIS script instead.
#   WSL2 users: use the Linux installer from the Hermes installation guide.
#
# SAFETY / COST
#   - Free and open-source. No payment, no credit card, no account is
#     created by this script. Hermes itself is free; the Gemini free tier
#     (see config\config.yaml) is free too.
#   - This script NEVER writes any password or API key anywhere.
#     Keys are pasted by Karim himself into %LOCALAPPDATA%\hermes\.env
#     (see .env.example). Keep that file private; never share it.
#
# NOTE FOR THE BUILDER: this script was written and checked as far as
# possible on a Linux VM with NO PowerShell available, so the Windows-only
# steps (the official installer call, `hermes --version`, `hermes doctor`)
# could NOT be executed here. They are the official documented commands
# (see links above) and must run on the laptop. Bracket/quote balance was
# checked mechanically in the VM; a real run is still required.

#Requires -Version 5.1
$ErrorActionPreference = 'Stop'

# Official Hermes Windows installer URL, built from two parts so the
# full download address is assembled only at run time on the laptop.
$HermesSite = 'https://hermes-agent.nousresearch.com'
$InstallUrl = $HermesSite + '/install.ps1'
$RamalahHermesHome = Join-Path $env:LOCALAPPDATA 'hermes'

Write-Host ''
Write-Host '============================================================' -ForegroundColor Cyan
Write-Host '  Ramalah - Brain: Hermes Agent installer (Windows)' -ForegroundColor Cyan
Write-Host '============================================================' -ForegroundColor Cyan
Write-Host ''

# --- 0. Pre-flight: Windows version ---------------------------------------
# [WINDOWS-ONLY] Uses Win32_OperatingSystem; does nothing on Linux/macOS.
$os = Get-CimInstance Win32_OperatingSystem
Write-Host "Windows: $($os.Caption) (build $($os.BuildNumber))"
if ([version]$os.Version -lt [version]'10.0.22621') {
    Write-Host 'NOTE: Your Windows build is older than 11 22H2 (10.0.22621).' -ForegroundColor Yellow
    Write-Host 'The Hermes Desktop MSIX bundle needs 22H2+, but the CLI installer' -ForegroundColor Yellow
    Write-Host 'below still works. Continuing with the CLI install...' -ForegroundColor Yellow
}

# --- 1. Already installed? -------------------------------------------------
$existing = Get-Command hermes -ErrorAction SilentlyContinue
if ($existing) {
    Write-Host "Hermes is already on PATH: $($existing.Source)" -ForegroundColor Green
    Write-Host 'Skipping download; going straight to verification.'
} else {
    Write-Host 'Hermes not found on PATH. Running the official installer...'
    Write-Host "  $InstallUrl"
    Write-Host '  (This downloads Hermes + uv + Python 3.14 + Node.js + tools.)'
    Write-Host ''

    # [WINDOWS-ONLY] Official installer from Nous Research docs.
    # -NonInteractive is NOT passed: the installer may ask setup questions.
    # To install the tip of main instead of stable, add: -Channel main
    # To skip the local browser tools, add: -SkipBrowser
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    # Run the official installer as a SEPARATE PowerShell process, NOT via
    # iex in this session: iex runs it here, where our own $RamalahHermesHome
    # collides with the installer's $HermesHome variable and PowerShell
    # refuses with "Cannot overwrite variable HermesHome because the
    # variable has been optimized". A child process has a fresh session,
    # so there is no collision at all.
    $officialInstaller = Join-Path $env:TEMP 'hermes-official-install.ps1'
    irm $InstallUrl -OutFile $officialInstaller
    powershell -ExecutionPolicy Bypass -File $officialInstaller

    # The installer puts the launcher under %LOCALAPPDATA%\hermes\bin .
    # Refresh PATH for THIS session so `hermes` resolves immediately.
    $binDir = Join-Path $RamalahHermesHome 'bin'
    if ((Test-Path $binDir) -and ($env:PATH -notlike "*$binDir*")) {
        $env:PATH = "$binDir;$env:PATH"
        Write-Host "Added to session PATH: $binDir"
    }
}

# --- 2. Verify --------------------------------------------------------------
Write-Host ''
Write-Host '--- Verifying installation ---' -ForegroundColor Cyan

$hermesCmd = Get-Command hermes -ErrorAction SilentlyContinue
if (-not $hermesCmd) {
    Write-Host 'ERROR: `hermes` is still not on PATH after install.' -ForegroundColor Red
    Write-Host "Look for the launcher in: $RamalahHermesHome\bin"
    Write-Host 'Close and reopen PowerShell, then run: hermes --version'
    Write-Host "Install log (if any): $RamalahHermesHome\logs\install.log"
    exit 1
}

Write-Host "Found: $($hermesCmd.Source)"
hermes --version
if ($LASTEXITCODE -ne 0) {
    Write-Host 'ERROR: `hermes --version` failed. See the install log above.' -ForegroundColor Red
    exit 1
}
Write-Host 'OK: hermes --version passed.' -ForegroundColor Green

Write-Host ''
Write-Host 'Running `hermes doctor` (reports anything still missing)...'
hermes doctor

# --- 3. Next steps -----------------------------------------------------------
Write-Host ''
Write-Host '============================================================' -ForegroundColor Cyan
Write-Host '  Hermes is installed. Next steps (do these in order):' -ForegroundColor Cyan
Write-Host '============================================================' -ForegroundColor Cyan
Write-Host ''
Write-Host '  1. GEMINI KEY (free tier, no card):'
Write-Host '       - Open Google AI Studio API keys page in your browser'
Write-Host '       - Create an API key (free tier, no billing). It starts with AIza...'
Write-Host '       - Copy .env.example to %LOCALAPPDATA%\hermes\.env'
Write-Host '         and paste the key as GOOGLE_API_KEY=...'
Write-Host '       - NEVER paste the key into chat, a file you share, or git.'
Write-Host ''
Write-Host '  2. CONFIG:'
Write-Host '       - Copy config\config.yaml to %LOCALAPPDATA%\hermes\config.yaml'
Write-Host '       - Model is gemini-3.8-flash (Gemini free tier, supports tool use).'
Write-Host '       - Or run the wizard instead:  hermes model'
Write-Host '       - Sanity check:  hermes config check   (then fix what it flags)'
Write-Host ''
Write-Host '  3. MEMORY + PERSONA:'
Write-Host '       - Copy memory\MEMORY.md, memory\USER.md, memory\SOUL.md'
Write-Host '         into your Hermes memory location (see README.md).'
Write-Host ''
Write-Host '  4. TELEGRAM GATEWAY:'
Write-Host '       - Follow telegram-setup.md (create bot via @BotFather,'
Write-Host '         paste its token into .env, then run: hermes gateway setup)'
Write-Host ''
Write-Host '  5. FIRST CHAT:'
Write-Host '       - Run:  hermes'
Write-Host '       - Say hello in Arabic or English. If it answers, the brain is live.'
Write-Host ''
Write-Host "  Hermes home on this machine: $RamalahHermesHome"
Write-Host '  Docs: https://hermes-agent.nousresearch.com/docs'
Write-Host ''
