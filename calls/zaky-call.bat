@echo off
REM Ramalah live call agent - double-click during an active Phone Link call.
REM FIX: path-relative (%~dp0) - no hardcoded install path.
setlocal EnableDelayedExpansion
set "D=%~dp0"
cd /d "!D!.."
set "ZAKY_PIPER_VOICE=!D!..\voice\voices\ar_JO-kareem-medium.onnx"
set ZAKY_BRAIN_MODULE=zaky_brain
if exist "!D!..\.venv\Scripts\python.exe" goto :venv
python calls\call_agent.py --live --input-device "CABLE Output" --output-device "CABLE Input"
goto :done
:venv
"!D!..\.venv\Scripts\python.exe" calls\call_agent.py --live --input-device "CABLE Output" --output-device "CABLE Input"
:done
pause
