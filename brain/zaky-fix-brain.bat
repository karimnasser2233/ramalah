@echo off
REM Ramalah brain server - one-click fix. Double-click this file and leave the window open.
REM It copies the server file into place if needed, checks everything, then starts the server.
REM FIX: path-relative (%~dp0) - no hardcoded install path.
setlocal EnableDelayedExpansion
set "D=%~dp0"
cd /d "!D!.."
if exist "%USERPROFILE%\Downloads\zaky_brain_server.py" copy /Y "%USERPROFILE%\Downloads\zaky_brain_server.py" "brain\zaky_brain_server.py" >nul
if not exist "brain\zaky_brain_server.py" echo ERROR: zaky_brain_server.py is missing from Downloads and from jarvis\brain & pause & exit /b 1
if not exist "calls\zaky_brain.py" echo ERROR: calls\zaky_brain.py is missing & pause & exit /b 1
echo Starting Ramalah brain server on http://127.0.0.1:8000 ...
if exist "!D!..\.venv\Scripts\python.exe" goto :venv
python brain\zaky_brain_server.py
goto :done
:venv
"!D!..\.venv\Scripts\python.exe" brain\zaky_brain_server.py
:done
pause
