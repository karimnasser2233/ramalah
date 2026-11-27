@echo off
REM Ramalah gestures - one-click webcam test. Double-click and wait for the install,
REM then a camera window opens. Wave / pinch / fist / point at the camera.
REM FIX: path-relative (%~dp0) - the .bat lives in gestures\, so D IS the gestures dir.
setlocal EnableDelayedExpansion
set "D=%~dp0"
cd /d "!D!"
if not exist ".venv\Scripts\python.exe" python -m venv .venv
.venv\Scripts\python.exe -m pip install -q -r requirements.txt
.venv\Scripts\python.exe gesture_control.py --camera 0 --show
pause
