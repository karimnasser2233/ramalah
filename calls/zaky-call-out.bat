@echo off
REM Ramalah outbound call - dials a number from Karim's own phone and
REM delivers a message / asks something, via the call agent.
REM Usage: zaky-call-out.bat <number> "<purpose>"
REM  %1 = phone number to dial (e.g. 01012345678 or +201012345678)
REM  %2 = purpose of the call, may contain spaces - keep it quoted.
REM The call goes out from Karim's own number; the other side hears a
REM synthetic voice introduced as Ramalah, Karim's assistant.
REM The phone must be connected to the laptop (USB or wireless ADB)
REM with Phone Link audio active, same as inbound calls.
REM Double-clicking without arguments just shows usage. Ctrl+C stops it.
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
if "%~1"=="" goto :usage
set "PY1=!J!\.venv\Scripts\python.exe"
set "PY2=!J!\phone-control\.venv\Scripts\python.exe"
if exist "!PY1!" goto :venv
if exist "!PY2!" goto :phonevenv
echo [call-out] using python from PATH
python "!D!call_out.py" "%~1" "%~2"
goto :done
:venv
echo [call-out] using python: !PY1!
"!PY1!" "!D!call_out.py" "%~1" "%~2"
goto :done
:phonevenv
echo [call-out] using python: !PY2!
"!PY2!" "!D!call_out.py" "%~1" "%~2"
goto :done
:usage
echo Usage: zaky-call-out.bat ^<number^> "^<purpose^>"
echo Example: zaky-call-out.bat 01012345678 "confirm viewing appointment"
pause
exit /b 1
:done
pause
