@echo off
REM Ramalah autostart setup - run ONCE by double-clicking this file.
REM Registers the brain server and the orb to start automatically at Windows logon,
REM so you never have to start them by hand again. No admin needed.
REM FIX: path-relative - the install folder is resolved from this file's own location.
setlocal EnableDelayedExpansion
set "JARVIS=%~dp0.."
for %%I in ("!JARVIS!") do set "JARVIS=%%~fI"
if exist "%USERPROFILE%\Downloads\zaky-brain.bat" copy /Y "%USERPROFILE%\Downloads\zaky-brain.bat" "!JARVIS!\brain\zaky-brain.bat" >nul
if exist "%USERPROFILE%\Downloads\zaky-orb.bat" copy /Y "%USERPROFILE%\Downloads\zaky-orb.bat" "!JARVIS!\orb-ui\zaky-orb.bat" >nul
if not exist "!JARVIS!\brain\zaky-brain.bat" echo MISSING: zaky-brain.bat - download it first & pause & exit /b 1
if not exist "!JARVIS!\orb-ui\zaky-orb.bat" echo MISSING: zaky-orb.bat - download it first & pause & exit /b 1
schtasks /create /tn "Ramalah Brain Server" /tr "\"!JARVIS!\brain\zaky-brain.bat\"" /sc onlogon /delay 0000:30 /f
schtasks /create /tn "Ramalah Orb" /tr "\"!JARVIS!\orb-ui\zaky-orb.bat\"" /sc onlogon /delay 0001:00 /f
echo.
echo Done. Brain server + orb will start automatically at next Windows logon.
pause
