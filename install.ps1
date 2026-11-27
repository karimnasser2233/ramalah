#Requires -Version 5.1
<#
.SYNOPSIS
  Zaky - one-command installer for Karim's Windows 11 laptop.
  Installs Hermes, Python deps, the orb UI, and copies configs.
  It NEVER asks for or stores any password or API key - those go into
  brain\.env by hand (see SETUP.md). Safe to re-run: it skips what is
  already installed and never overwrites an existing brain\.env.

.PARAMETER SkipBrowser
  Skip the Playwright Chromium download (~150 MB).

.PARAMETER SkipHermes
  Skip the Hermes install (use if Hermes is already installed).
#>
param(
    [switch]$SkipBrowser,
    [switch]$SkipHermes
)

$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot

function Step($msg) { Write-Host "`n=== $msg ===" -ForegroundColor Cyan }
function Ok($msg)   { Write-Host "  [OK] $msg" -ForegroundColor Green }
function Warn($msg) { Write-Host "  [!] $msg" -ForegroundColor Yellow }

Step "Zaky installer - checking tools"
$python = Get-Command python -ErrorAction SilentlyContinue
if (-not $python) { throw "Python not found. Install Python 3.12+ from python.org (tick 'Add to PATH'), then re-run." }
Ok "Python: $(python --version)"
$node = Get-Command node -ErrorAction SilentlyContinue
if (-not $node) { Warn "Node.js not found - the orb UI step will be skipped. Install Node.js 20+ from nodejs.org, then re-run." }
else { Ok "Node: $(node --version)" }

if (-not $SkipHermes) {
    Step "Installing Hermes Agent (brain)"
    & "$Root\brain\hermes-install.ps1"
    Ok "Hermes install script finished"
} else { Warn "Skipping Hermes install (-SkipHermes)" }

Step "Config files (never overwrites your .env)"
$envExample = "$Root\brain\.env.example"
$envFile    = "$Root\brain\.env"
if (-not (Test-Path $envFile)) {
    Copy-Item $envExample $envFile
    Ok "Created brain\.env from the example - PASTE YOUR 3 KEYS into it (see SETUP.md)"
} else { Ok "brain\.env already exists - left untouched" }

$hermesHome = Join-Path $env:LOCALAPPDATA "hermes"
if (Test-Path "$hermesHome") {
    # Hermes creates its home folder but not the memory/skills subfolders
    # yet; Copy-Item to a missing folder fails with "The directory name
    # is invalid" and stops the installer, so create them first.
    New-Item -ItemType Directory -Force -Path "$hermesHome\memory" | Out-Null
    New-Item -ItemType Directory -Force -Path "$hermesHome\skills" | Out-Null
    Copy-Item "$Root\brain\config\config.yaml" "$hermesHome\config.yaml" -Force
    Copy-Item "$Root\brain\memory\*" "$hermesHome\memory\" -Force -ErrorAction SilentlyContinue
    Copy-Item "$Root\brain\skills\*" "$hermesHome\skills\" -Force -Recurse -ErrorAction SilentlyContinue
    Ok "Copied config + memory + skills into $hermesHome"
} else {
    Warn "Hermes home folder not found yet ($hermesHome) - copy config/memory/skills there after the first Hermes run (see brain\README.md)"
}

Step "Python environments"
$venvPy = $null
$venvDir = "$Root\.venv"
if (-not (Test-Path "$venvDir\Scripts\python.exe")) {
    python -m venv $venvDir
    Ok "Created project venv at $venvDir"
}
$venvPy = "$venvDir\Scripts\python.exe"
& $venvPy -m pip install --upgrade pip --quiet
foreach ($req in @("voice\requirements.txt", "calls\requirements.txt",
                   "phone-control\requirements.txt", "browser-automation\requirements.txt")) {
    $p = Join-Path $Root $req
    if (Test-Path $p) { & $venvPy -m pip install -r $p --quiet; Ok "Installed $req" }
}
# Gestures needs heavier deps (opencv + mediapipe); install separately so a
# failure there does not block the rest.
try {
    & $venvPy -m pip install -r "$Root\gestures\requirements.txt" --quiet
    Ok "Installed gestures\requirements.txt"
} catch { Warn "Gestures deps failed - install later with: .venv\Scripts\python.exe -m pip install -r gestures\requirements.txt" }

if ($node) {
    Step "Orb UI (Next.js)"
    Push-Location "$Root\orb-ui"
    npm install --no-audit --no-fund
    npm run build
    Pop-Location
    Ok "Orb UI installed and built - run it with: cd orb-ui; npm run dev"
}

if (-not $SkipBrowser) {
    Step "Browser automation (Playwright Chromium, ~150 MB download)"
    & $venvPy -m playwright install chromium
    Ok "Chromium installed for browser automation"
} else { Warn "Skipping Chromium download (-SkipBrowser)" }

Step "Done - what is left for you (see SETUP.md)"
Write-Host @"
  1. Paste your 3 keys into brain\.env:
       GOOGLE_API_KEY, TELEGRAM_BOT_TOKEN, TELEGRAM_ALLOWED_USER_ID
  2. Start Hermes:  hermes gateway setup   (then talk to Zaky on Telegram)
  3. Orb UI:         cd orb-ui; npm run dev   -> http://localhost:3000
  4. Voice test:     .venv\Scripts\python.exe voice\voice_loop.py --test
  5. Phone:          enable USB debugging, connect the phone, see phone-control\WINDOWS_SETUP.md
  6. Calls:          pair Phone Link + install VB-Cable, see calls\phone-link-setup.md
"@ -ForegroundColor Yellow
