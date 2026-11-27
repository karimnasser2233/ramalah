@echo off
REM Ramalah voice loop - live mic test with the REAL brain. Talk to Ramalah, Ctrl+C to stop.
REM FIX: path-relative (%~dp0) - the old file hardcoded C:\Users\naser\Downloads\zaky-source (2)\jarvis.
setlocal EnableDelayedExpansion
set "D=%~dp0"
set "J=!D!.."
cd /d "!J!"
set "PYTHONPATH=!J!\calls"
set RAMALAH_BRAIN_MODULE=zaky_brain_voice
if exist "!J!\.venv\Scripts\python.exe" goto :venv
python voice\voice_loop.py --loop
goto :done
:venv
"!J!\.venv\Scripts\python.exe" voice\voice_loop.py --loop
:done
pause
