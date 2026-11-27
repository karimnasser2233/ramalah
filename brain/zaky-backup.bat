@echo off
REM Ramalah nightly encrypted backup - runs brain/backup.py --to drive.
REM Registered by the installer as a Daily 03:30 schtasks task "Ramalah Nightly Backup".
REM The passphrase comes from the scheduler's stored credential: the task is
REM created with the passphrase in a DPAPI-protected file brain/backup-passphrase.dpapi
REM (created once from the dashboard: "Save backup passphrase"); this .bat
REM decrypts it with brain/privacy.py and pipes it to backup.py on stdin.
REM It is NEVER written in this file and never logged.
setlocal EnableDelayedExpansion
set "D=%~dp0"
cd /d "!D!.."
if exist "!D!..\.venv\Scripts\python.exe" set "PY=!D!..\.venv\Scripts\python.exe"
if not defined PY set "PY=python"
"!PY!" -u brain\privacy.py decrypt --file brain\backup-passphrase.dpapi > "%TEMP%\zaky-bp.txt" 2>nul
if not exist "%TEMP%\zaky-bp.txt" echo [backup] no saved passphrase - set one from the dashboard first & exit /b 1
set /p BP=<"%TEMP%\zaky-bp.txt"
del "%TEMP%\zaky-bp.txt"
echo !BP! | "!PY!" -u brain\backup.py backup --to drive --passphrase-stdin
exit /b 0
