@echo off
REM Hermes IPv6 fix - adds network.force_ipv4: true to the live config.
REM (doctor --fix did not apply it.) Restart Windows afterwards so the
REM gateway picks up the new config.
set CFG=%LOCALAPPDATA%\hermes\config.yaml
if not exist "%CFG%" echo ERROR: config not found at %CFG% & pause & exit /b 1
findstr /C:"force_ipv4" "%CFG%" >nul
if %ERRORLEVEL%==0 echo Already set in %CFG%. & goto done
echo.>>"%CFG%"
echo # --- Network: force IPv4 (doctor: dead IPv6 route stalls connects) --- >>"%CFG%"
echo network:>>"%CFG%"
echo  force_ipv4: true>>"%CFG%"
echo Added force_ipv4 to %CFG%.
:done
echo.
hermes doctor
pause
