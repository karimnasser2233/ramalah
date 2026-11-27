@echo off
REM Ramalah AI Receptionist - watches Karim's phone for incoming calls,
REM answers, takes a message, notifies Karim on Telegram.
REM Double-click to run; keep the window open while you want Ramalah
REM answering calls. Ctrl+C stops it.
REM
REM FIX 2026-11-26: the install folder is "zaky-source (2)" - its name
REM contains parentheses. cmd.exe mis-parses a ) inside a parenthesised
REM ( ) block, so the old if-exist blocks died with
REM  "\jarvis\calls\..\.venv\Scripts\python.exe was unexpected at this time."
REM This file therefore uses delayed expansion (!VAR!) and goto labels
REM and contains NO ( ) blocks around paths. Do NOT reintroduce them.
setlocal EnableDelayedExpansion
set "D=%~dp0"
set "J=!D!.."
set ZAKY_BRAIN_MODULE=zaky_brain
set "PY1=!J!\.venv\Scripts\python.exe"
set "PY2=!J!\phone-control\.venv\Scripts\python.exe"
if exist "!PY1!" goto :venv
if exist "!PY2!" goto :phonevenv
echo [receptionist] using python from PATH
python "!D!zaky_receptionist.py"
goto :done
:venv
echo [receptionist] using python: !PY1!
"!PY1!" "!D!zaky_receptionist.py"
goto :done
:phonevenv
echo [receptionist] using python: !PY2!
"!PY2!" "!D!zaky_receptionist.py"
goto :done
:done
pause
