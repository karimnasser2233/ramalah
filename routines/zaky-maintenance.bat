@echo off
REM Ramalah Weekly Maintenance - disk cleanup, temp purge, Windows Update
REM status, driver check, battery health, services-alive check.
REM Registered by the installer as a Weekly schtasks task
REM "Ramalah Weekly Maintenance" pointing at this .bat. This script does
REM NOT register the task itself - the installer does that.
REM No pause: it runs from a scheduled task, so it must exit on its own.
REM Free / local only. No payments, no accounts, no keys in this file.
REM
REM FIX 2026-11-26 (applies to every .bat in this tree): the install
REM folder name can contain parentheses, which cmd.exe mis-parses
REM inside ( ) blocks - so this file uses delayed expansion (!VAR!)
REM and goto labels and contains NO ( ) blocks around paths.
REM Do NOT reintroduce them.
REM
REM Fail LOUDLY (v3c #143): if the Python step fails, print a plain
REM Arabic error naming the failed step and exit non-zero - never
REM close silently.
setlocal EnableDelayedExpansion
set "D=%~dp0"

REM cd to the jarvis root: this .bat lives in routines\, so root is one up.
cd /d "!D!.."

REM Use the jarvis venv python when present, else plain python on PATH.
if exist "!D!..\.venv\Scripts\python.exe" goto :venv
python -u routines\zaky_maintenance.py --brief
if errorlevel 1 goto :failed
goto :done
:venv
"!D!..\.venv\Scripts\python.exe" -u routines\zaky_maintenance.py --brief
if errorlevel 1 goto :failed
goto :done
:failed
echo [FAIL] Weekly maintenance FAILED - see routines\maintenance_report.md and the last error line above
exit /b 1
:done
exit /b 0
