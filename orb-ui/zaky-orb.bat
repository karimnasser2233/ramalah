@echo off
REM Ramalah orb UI - double-click to start the orb with the live brain connected.
REM Keep this window open while using the orb.
REM FIX: path-relative + PRODUCTION build (npm start), not `npm run dev`.
REM `npm run dev` is a development server (slow, unoptimised, noisier);
REM daily use runs the production build. First run builds it once.
setlocal EnableDelayedExpansion
set "D=%~dp0"
cd /d "!D!"
set BRAIN_URL=http://localhost:8000/chat
if not exist ".next" goto :build
npm.cmd run start
goto :done
:build
echo [orb] first run - building the production bundle (one time)...
npm.cmd run build
if errorlevel 1 echo [orb] build failed - falling back to dev server & npm.cmd run dev & goto :done
npm.cmd run start
:done
pause
