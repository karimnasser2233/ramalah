@echo off
REM Ramalah scrcpy launcher - live phone screen + orb frame endpoint.
REM Starts scrcpy (its own window, live video + touch) and the local
REM frame endpoint (http://127.0.0.1:8765) together. Audio is off by
REM default so it never mixes into the calls path.
REM Needs: scrcpy installed (winget install Genymobile.scrcpy) and the
REM phone connected over ADB. Close this window to stop both.
setlocal
cd /d "%~dp0"
where scrcpy >nul 2>&1
if errorlevel 1 goto :no_scrcpy
start "Ramalah scrcpy" python scrcpy.py start --serial P2226H000067
python scrcpy.py serve --port 8765 --serial P2226H000067
exit /b 0
:no_scrcpy
echo scrcpy is not installed. Run: winget install Genymobile.scrcpy
pause
exit /b 1
