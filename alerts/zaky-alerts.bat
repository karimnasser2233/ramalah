@echo off
REM Ramalah Proactive Alerts - watches battery / missed calls / brain / orb
REM and alerts Karim via Telegram + spoken announcement on the speakers.
REM NOTE: no true phone calls - Ramalah has no phone number of his own;
REM alerts go out as an instant Telegram message + spoken announcement.
REM Runs forever (checks every 5 minutes). Keep this window open, or
REM run it at startup. Free / local only. No payments, no accounts.
REM
REM FIX 2026-11-26: the install folder is "zaky-source (2)" - its name
REM contains parentheses. cmd.exe mis-parses a ) inside a parenthesised
REM ( ) block, so the old if-exist block died with
REM  "\jarvis\...\python.exe was unexpected at this time."
REM This file therefore uses delayed expansion (!VAR!) and goto labels
REM and contains NO ( ) blocks around paths. Do NOT reintroduce them.
setlocal EnableDelayedExpansion
set "D=%~dp0"

REM cd to the jarvis root: this .bat lives in alerts\, so root is one up.
cd /d "!D!.."

REM Use the jarvis venv python when present, else plain python on PATH.
if exist "!D!..\.venv\Scripts\python.exe" goto :venv
python -u alerts\zaky_alerts.py
goto :done
:venv
"!D!..\.venv\Scripts\python.exe" -u alerts\zaky_alerts.py
:done
pause
