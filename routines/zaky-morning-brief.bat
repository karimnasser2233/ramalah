@echo off
REM Ramalah Morning Brief - daily 06:00 brief for Karim (Telegram + spoken).
REM Registered by the installer as a Daily 06:00 schtasks task
REM "Ramalah Morning Brief" pointing at this .bat. This script does NOT
REM register the task itself - the installer does that.
REM Free / local only. No payments, no accounts, no keys in this file.
REM
REM FIX 2026-11-26: the install folder is "zaky-source (2)" - its name
REM contains parentheses. cmd.exe mis-parses a ) inside a parenthesised
REM ( ) block, so the old if-exist block died with
REM  "\jarvis\...\python.exe was unexpected at this time."
REM This file therefore uses delayed expansion (!VAR!) and goto labels
REM and contains NO ( ) blocks around paths. Do NOT reintroduce them.
setlocal EnableDelayedExpansion
set "D=%~dp0"

REM cd to the jarvis root: this .bat lives in routines\, so root is one up.
cd /d "!D!.."

REM Use the jarvis venv python when present, else plain python on PATH.
if exist "!D!..\.venv\Scripts\python.exe" goto :venv
python -u routines\morning_brief.py
goto :done
:venv
"!D!..\.venv\Scripts\python.exe" -u routines\morning_brief.py
:done
pause
