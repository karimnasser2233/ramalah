@echo off
REM Ramalah Discord Bot - answers DMs + mentions on Discord via the brain.
REM Double-click to run; keep the window open while you want Ramalah
REM answering on Discord. Ctrl+C stops it.
REM Needs DISCORD_BOT_TOKEN in %LOCALAPPDATA%\hermes\.env (dashboard Keys).
REM
REM FIX 2026-11-26: the install folder is "zaky-source (2)" - its name
REM contains parentheses. cmd.exe mis-parses a ) inside a parenthesised
REM ( ) block, so the old if-exist blocks died with
REM  "\jarvis\...\python.exe was unexpected at this time."
REM This file therefore uses delayed expansion (!VAR!) and goto labels
REM and contains NO ( ) blocks around paths. Do NOT reintroduce them.
setlocal EnableDelayedExpansion
set "D=%~dp0"
set "J=!D!.."
set "PY1=!J!\.venv\Scripts\python.exe"
if exist "!PY1!" goto :venv
echo [discord] using python from PATH
python "!D!discord_bot.py"
goto :done
:venv
echo [discord] using python: !PY1!
"!PY1!" "!D!discord_bot.py"
goto :done
:done
pause
