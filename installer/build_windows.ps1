# Ramalah Windows build script (v3 #46, rebranded v4).
# Run on a REAL Windows 10/11 machine (x64) - PyInstaller cannot
# cross-compile from Linux, and Inno Setup runs on Windows only.
# Run from the jarvis root:  powershell -ExecutionPolicy Bypass -File installer\build_windows.ps1
# Every step echoes progress; the script stops at the first failure.

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $Root
Write-Host "[1/7] Ramalah build - root: $Root"

Write-Host "[2/7] Creating Python venv (.venv)..."
if (-not (Test-Path "$Root\.venv\Scripts\python.exe")) {
    py -3.11 -m venv "$Root\.venv"
}
& "$Root\.venv\Scripts\python.exe" -m pip install --upgrade pip
& "$Root\.venv\Scripts\python.exe" -m pip install -r "$Root\installer\requirements.txt"
if ($LASTEXITCODE -ne 0) { throw "pip install failed (exit $LASTEXITCODE) - check installer/requirements.txt pins." }
if (-not (Test-Path "$Root\.venv\Scripts\pyinstaller.exe")) { throw "pyinstaller.exe missing after pip install - requirements.txt did not install fully." }
Write-Host "[2/7] OK - venv + free dependencies installed."

Write-Host "[3/7] Building the orb UI (Next.js production build)..."
Set-Location "$Root\orb-ui"
if (-not (Test-Path "$Root\orb-ui\node_modules")) { npm ci }
npm run build
Set-Location $Root
Write-Host "[3/7] OK - orb-ui/.next built."

Write-Host "[4/7] Freezing the Python app with PyInstaller (ramalah.spec)..."
& "$Root\.venv\Scripts\pyinstaller.exe" --noconfirm "$Root\installer\ramalah.spec"
Write-Host "[4/7] OK - dist\Ramalah\Ramalah.exe built."

Write-Host "[5/7] Bundling portable Node (orb server) next to the app..."
# The orb is served by the bundled Node runtime; download the portable
# Node zip once (free, nodejs.org) and extract it under dist\Ramalah\node.
if (-not (Test-Path "$Root\dist\Ramalah\node\node.exe")) {
    $nodeZip = "$env:TEMP\node-portable.zip"
    Invoke-WebRequest -Uri "https://nodejs.org/dist/v20.18.1/node-v20.18.1-win-x64.zip" -OutFile $nodeZip
    Expand-Archive -Path $nodeZip -DestinationPath "$env:TEMP\node-portable" -Force
    Copy-Item "$env:TEMP\node-portable\node-v20.18.1-win-x64" "$Root\dist\Ramalah\node" -Recurse
}
Write-Host "[5/7] OK - portable Node bundled."

Write-Host "[6/7] Building the installer with Inno Setup (ramalah.iss)..."
$iscc = "C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
if (-not (Test-Path $iscc)) { throw "Inno Setup 6 not found at $iscc - install it free from jrsoftware.org first." }
& $iscc "$Root\installer\ramalah.iss"
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed (exit $LASTEXITCODE) - see the ISCC error above." }
if (-not (Test-Path "$Root\dist\RamalahSetup-*.exe")) { throw "No installer produced in dist\ - ISCC did not write RamalahSetup-*.exe." }
Write-Host "[6/7] OK - installer in dist\RamalahSetup-*.exe"

Write-Host "[7/7] Smoke test (same probes as windows-ci.yml)..."
& "$Root\.venv\Scripts\python.exe" "$Root\updater\updater.py" check
Write-Host "[7/7] Build complete. Installer: dist\RamalahSetup-4.0.0.exe"
Write-Host "Ship BOTH: the installer AND a portable ZIP of dist\Ramalah (see website/index.html)."
