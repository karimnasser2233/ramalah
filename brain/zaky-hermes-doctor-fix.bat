@echo off
REM Hermes auto-fix - applies what doctor can fix (e.g. force IPv4), then re-checks.
hermes doctor --fix
echo.
echo ===== Re-check =====
hermes doctor
pause
