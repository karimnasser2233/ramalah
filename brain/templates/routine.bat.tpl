@echo off
REM Zaky routine {{NAME}} — generated from brain/templates/routine.py.tpl.
REM Runs the routine with the jarvis venv python when present, else
REM plain python on PATH. No pause: it runs from a scheduled task.
REM Free / local only. No payments, no accounts, no keys in this file.
REM
REM FIX 2026-11-26 (applies to every .bat in this tree): the install
REM folder name can contain parentheses, which cmd.exe mis-parses
REM inside ( ) blocks — so this file uses delayed expansion (!VAR!)
REM and contains NO ( ) blocks around paths. Do NOT reintroduce them.
setlocal EnableDelayedExpansion
set "D=%~dp0"

REM cd to the jarvis root: this .bat lives in routines\, so root is one up.
cd /d "!D!.."

REM Use the jarvis venv python when present, else plain python on PATH.
set "PY=python"
if exist "!D!..\.venv\Scripts\python.exe" set "PY=!D!..\.venv\Scripts\python.exe"

"!PY!" -u routines\{{NAME}}.py
exit /b %ERRORLEVEL%
