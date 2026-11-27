@echo off
REM Ramalah brain server - double-click to start the live backend for the orb UI.
REM Keep this window open while using the orb.
REM FIX: path-relative (%~dp0) + doctor health check on launch (v3c #151).
REM The doctor runs first and reports green/red per component; a red
REM check never blocks the server start - it is a report, not a gate.
setlocal EnableDelayedExpansion
set "D=%~dp0"
cd /d "!D!.."
if exist "!D!..\.venv\Scripts\python.exe" goto :venv
echo [doctor] running health check...
python brain\doctor.py
echo [brain] starting server on http://127.0.0.1:8000 ...
python brain\zaky_brain_server.py
goto :done
:venv
echo [doctor] running health check...
"!D!..\.venv\Scripts\python.exe" brain\doctor.py
echo [brain] starting server on http://127.0.0.1:8000 ...
"!D!..\.venv\Scripts\python.exe" brain\zaky_brain_server.py
:done
pause
