@echo off
REM ============================================================
REM  Ramalah - Rollback (zaky-rollback.bat)
REM  Restores a previous version from the Version Vault, then
REM  checks the brain is healthy.
REM  Usage: zaky-rollback.bat [version | last-good | previous]
REM  version  e.g. 3  (restores versions\v0003)
REM  last-good restores the version marked last-good
REM  previous  restores the version before the latest one
REM  With no argument it defaults to "previous".
REM  User data (.env, memory.json, history.json, messages.json)
REM  is NEVER touched by a rollback.
REM
REM  FIX 2026-11-26: the install folder is "zaky-source (2)" - its
REM  name contains parentheses. cmd.exe mis-parses a ) inside a
REM  parenthesised ( ) block, so the old if-exist block died with
REM  "\jarvis\...\python.exe was unexpected at this time."
REM  This file therefore uses delayed expansion (!VAR!) and goto
REM  labels and contains NO ( ) blocks around paths.
REM  Do NOT reintroduce them.
REM ============================================================
setlocal EnableDelayedExpansion
set "J=%~dp0"
if "!J:~-1!"=="\" set "J=!J:~0,-1!"
set "VER=%~1"
if "!VER!"=="" set "VER=previous"

echo.
echo ===== Ramalah Rollback =====
echo Version: !VER!
echo.

set "PY=!J!\.venv\Scripts\python.exe"
if exist "!PY!" goto :venv
python "!J!\versions\rollback.py" "!VER!"
goto :done
:venv
"!PY!" "!J!\versions\rollback.py" "!VER!"
:done

echo.
pause
