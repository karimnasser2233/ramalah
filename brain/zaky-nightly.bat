@echo off
REM Ramalah Nightly Review - runs the nightly self-review, then the
REM self-upgrade pass. Registered by the installer as a Daily 03:00
REM schtasks task "Ramalah Nightly Review" pointing at this .bat. This
REM script does NOT register the task itself - the installer does that.
REM No pause: it runs from a scheduled task, so it must exit on its own.
REM Free / local only. No payments, no accounts, no keys in this file.
REM
REM FIX 2026-11-26: the install folder is "zaky-source (2)" - its name
REM contains parentheses. cmd.exe mis-parses a ) inside a parenthesised
REM ( ) block, so the old if-exist block died with
REM  "\jarvis\...\python.exe was unexpected at this time."
REM This file therefore uses delayed expansion (!VAR!) and contains
REM NO ( ) blocks around paths. Do NOT reintroduce them.
setlocal EnableDelayedExpansion
set "D=%~dp0"

REM cd to the jarvis root: this .bat lives in brain\, so root is one up.
cd /d "!D!.."

REM Use the jarvis venv python when present, else plain python on PATH.
set "PY=python"
if exist "!D!..\.venv\Scripts\python.exe" set "PY=!D!..\.venv\Scripts\python.exe"

"!PY!" -u brain\nightly_review.py
REM v3c #102 FIX: self_upgrade.py MUST be called WITH --cycle - the
REM old call without it printed a usage error and the nightly
REM self-upgrade never ran at all.
"!PY!" -u brain\self_upgrade.py --cycle
exit /b 0
