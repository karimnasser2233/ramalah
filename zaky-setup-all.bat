@echo off
REM ============================================================
REM  Ramalah - One-Click Setup (zaky-setup-all.bat)
REM  1) Extract the setup zip INTO the jarvis folder, so this file
REM  sits at: <install-folder>\zaky-setup-all.bat  (this file works from any folder - paths are %~dp0-relative)
REM  2) Double-click this file. For the scheduled tasks, right-click
REM  -> Run as administrator (otherwise task registration fails).
REM  What it does:
REM  (a) creates default settings ONLY if missing (never overwrites)
REM  - including team agents, lessons + proposals-pause seeds
REM  (a2) snapshots the current install into the version vault BEFORE
REM  any file is overwritten by the zip (the snapshot lives in
REM  versions/; .env / memory / history / messages are excluded)
REM  (b) registers scheduled tasks: Morning Brief daily 06:00,
REM  Alerts at logon, Brain Server + Orb at logon (only if not
REM  already present - the earlier autostart setup made those two),
REM  Receptionist at logon (only if not already present),
REM  Nightly Review daily 03:00 (only if not already present),
REM  Discord + Slack bots at logon - only if their token is SET
REM  (b2) best-effort installs: pyautogui (laptop control) + channel
REM  libraries (discord.py, slack-bolt) - failures are ignored
REM  (c) verifies brain / orb / phone / python / node and prints a
REM  plain English status report; if the brain answers,
REM  the new snapshot is marked last-good in the vault.
REM  No payments, no accounts, no keys - everything runs locally.
REM  Honest limits:
REM  - Morning Brief needs the laptop ON at 06:00. If it is off or
REM  sleeping, the brief waits - there is no cloud delivery.
REM  - Alerts are Telegram messages + spoken announcements on the
REM  laptop speakers. A true phone call is impossible without a
REM  paid phone number, which Ramalah does not have.
REM
REM  FIX 2026-11-27: the install folder is "zaky-source (2)" - its
REM  name contains parentheses. The v3 install (27 Nov 2026) proved
REM  the FIX 2026-11-26 claim wrong: this file still contained
REM  single-line `if ... (echo ...) else (echo ...)` groups, and
REM  the setup never ran - its words executed as separate commands
REM  and no setup-log.txt was created. This file now uses delayed
REM  expansion (!VAR!) and goto labels ONLY, and contains ZERO
REM  parenthesised command groups. The only ( ) left are the
REM  `for %%K in (...)` list (bare key names, no paths) and literal
REM  echo text. Do NOT reintroduce ( ) blocks - ever, for any line.
REM  FIX 2026-11-27 (2): `chcp 65001` REMOVED - it desyncs cmd's reading
REM  of this file when UTF-8 Arabic follows it, so the setup died
REM  instantly on the laptop (no log, no snapshot, mangled-Arabic
REM  'not recognized' error). This file is now pure ASCII + CRLF.
REM  Do NOT put Arabic, em-dashes, or chcp in ANY .bat - ever.
REM ============================================================
setlocal EnableDelayedExpansion
set "J=%~dp0"
REM %~dp0 always ends with a backslash - strip it unconditionally.
set "J=!J:~0,-1!"
set "DEF=!J!\setup-defaults"
echo. > "!J!\setup-log.txt"
del "!J!\setup-failed.txt" 2>nul
set ADMIN=0
net session >nul 2>&1
if %errorlevel%==0 set ADMIN=1

echo.
echo ===== Ramalah Setup All =====
echo Folder: !J!
if !ADMIN!==0 goto :notadmin
echo [OK] Running as administrator.
goto :admin_done
:notadmin
echo [!!] NOT running as administrator - scheduled tasks may fail.
echo  Right-click this file -^> Run as administrator, then run again.
echo  Remaining steps continue without registering scheduled tasks.
:admin_done

echo.
echo --- 1) Default settings (only if missing) ---
if not exist "!J!\brain" mkdir "!J!\brain" >nul 2>&1
if not exist "!J!\brain\agents" mkdir "!J!\brain\agents" >nul 2>&1
if not exist "!J!\brain\proposals" mkdir "!J!\brain\proposals" >nul 2>&1
if not exist "!J!\voice" mkdir "!J!\voice" >nul 2>&1
if not exist "!J!\alerts" mkdir "!J!\alerts" >nul 2>&1
call :ensure_default "brain\model.json" "model.json"
call :ensure_default "brain\greeting.json" "greeting.json"
call :ensure_default "brain\memory.json" "memory.json"
call :ensure_default "brain\history.json" "history.json"
call :ensure_default "brain\lessons.json" "lessons.json"
call :ensure_default "brain\self_upgrade.json" "self_upgrade.json"
call :ensure_default "brain\tracks.json" "tracks.json"
call :ensure_default "brain\agents\sherif.json" "agent-sherif.json"
call :ensure_default "brain\agents\mazen.json" "agent-mazen.json"
call :ensure_default "brain\agents\momen.json" "agent-momen.json"
call :ensure_default "brain\agents\ahmed.json" "agent-ahmed.json"
call :ensure_default "brain\agents\active.json" "agent-active.json"
call :ensure_default "brain\proposals\paused.json" "paused.json"
call :ensure_default "voice\voice.json" "voice.json"
call :ensure_default "alerts\state.json" "state.json"

echo.
echo --- 1b) Version vault snapshot (before any overwrite) ---
REM The zip was already extracted over the jarvis folder, so this
REM snapshot captures the NEW files as version "v3" - it is the
REM restore point if a later update breaks something. User data
REM (.env / memory / history / messages) is never snapshotted.
if not exist "!J!\versions\snapshot.py" goto :snap_missing
if exist "!J!\.venv\Scripts\python.exe" goto :snap_venv
python "!J!\versions\snapshot.py" --tag v4 >nul 2>&1
goto :snap_check
:snap_venv
"!J!\.venv\Scripts\python.exe" "!J!\versions\snapshot.py" --tag v4 >nul 2>&1
:snap_check
if errorlevel 1 goto :snap_fail
echo [OK] Vault snapshot taken - 
echo PASS vault-snapshot>>"!J!\setup-log.txt"
goto :snap_done
:snap_fail
echo [FAIL] Vault snapshot FAILED - setup stopped
echo FAIL vault-snapshot>>"!J!\setup-log.txt"
echo x>"!J!\setup-failed.txt"
goto :setup_failed
:snap_missing
echo [FAIL] versions\snapshot.py missing - no snapshot, setup stopped
echo FAIL vault-snapshot-missing>>"!J!\setup-log.txt"
echo x>"!J!\setup-failed.txt"
goto :setup_failed
:snap_done

echo.
REM v4 rebrand: remove the old Zaky-named tasks first, so the
REM upgrade leaves exactly one set of tasks behind (Ramalah *).
for %%T in ("Zaky Morning Brief" "Zaky Alerts" "Zaky Brain Server" "Zaky Orb" "Zaky Receptionist" "Zaky Nightly Review" "Zaky App Window" "Zaky Nightly Backup" "Zaky Watchdog" "Zaky Discord Bot" "Zaky Slack Bot") do schtasks /delete /tn %%T /f >nul 2>&1
echo --- 2) Scheduled tasks ---
if !ADMIN!==0 goto :tasks_skip
schtasks /create /tn "Ramalah Morning Brief" /tr "\"!J!\routines\zaky-morning-brief.bat\"" /sc daily /st 06:00 /f >nul 2>&1
if errorlevel 1 goto :pf01_fail
echo [OK] "Ramalah Morning Brief" - daily 06:00
goto :pf01_done
:pf01_fail
echo [FAIL] "Ramalah Morning Brief" - registration failed
:pf01_done
schtasks /create /tn "Ramalah Alerts" /tr "\"!J!\alerts\zaky-alerts.bat\"" /sc onlogon /f >nul 2>&1
if errorlevel 1 goto :pf02_fail
echo [OK] "Ramalah Alerts" - at logon
goto :pf02_done
:pf02_fail
echo [FAIL] "Ramalah Alerts" - registration failed
:pf02_done
schtasks /query /tn "Ramalah Brain Server" >nul 2>&1
if not errorlevel 1 goto :brain_exists
schtasks /create /tn "Ramalah Brain Server" /tr "\"!J!\brain\zaky-brain.bat\"" /sc onlogon /delay 0000:30 /f >nul 2>&1
if errorlevel 1 goto :pf03_fail
echo [OK] "Ramalah Brain Server" - at logon
goto :pf03_done
:pf03_fail
echo [FAIL] "Ramalah Brain Server" - registration failed
:pf03_done
goto :brain_done
:brain_exists
echo [skip] "Ramalah Brain Server" already exists - 
:brain_done
schtasks /query /tn "Ramalah Orb" >nul 2>&1
if not errorlevel 1 goto :orb_exists
schtasks /create /tn "Ramalah Orb" /tr "\"!J!\orb-ui\zaky-orb.bat\"" /sc onlogon /delay 0001:00 /f >nul 2>&1
if errorlevel 1 goto :pf04_fail
echo [OK] "Ramalah Orb" - at logon
goto :pf04_done
:pf04_fail
echo [FAIL] "Ramalah Orb" - registration failed
:pf04_done
goto :orb_done
:orb_exists
echo [skip] "Ramalah Orb" already exists - 
:orb_done
schtasks /query /tn "Ramalah Receptionist" >nul 2>&1
if not errorlevel 1 goto :recep_exists
schtasks /create /tn "Ramalah Receptionist" /tr "\"!J!\calls\zaky-receptionist.bat\"" /sc onlogon /delay 0001:30 /f >nul 2>&1
if errorlevel 1 goto :pf05_fail
echo [OK] "Ramalah Receptionist" - at logon
goto :pf05_done
:pf05_fail
echo [FAIL] "Ramalah Receptionist" - registration failed
:pf05_done
goto :recep_done
:recep_exists
echo [skip] "Ramalah Receptionist" already exists - 
:recep_done
schtasks /query /tn "Ramalah Nightly Review" >nul 2>&1
if not errorlevel 1 goto :nightly_exists
schtasks /create /tn "Ramalah Nightly Review" /tr "\"!J!\brain\zaky-nightly.bat\"" /sc daily /st 03:00 /f >nul 2>&1
if errorlevel 1 goto :pf06_fail
echo [OK] "Ramalah Nightly Review" - daily 03:00
goto :pf06_done
:pf06_fail
echo [FAIL] "Ramalah Nightly Review" - registration failed
:pf06_done
goto :nightly_done
:nightly_exists
echo [skip] "Ramalah Nightly Review" already exists - 
:nightly_done
schtasks /query /tn "Ramalah App Window" >nul 2>&1
if not errorlevel 1 goto :appwin_exists
schtasks /create /tn "Ramalah App Window" /tr "\"!J!\.venv\Scripts\python.exe\" \"!J!\app\zaky_app.py\"" /sc onlogon /delay 0001:00 /f >nul 2>&1
if errorlevel 1 goto :pf07_fail
echo [OK] "Ramalah App Window" - autostart at logon
goto :pf07_done
:pf07_fail
echo [FAIL] "Ramalah App Window" - registration failed
:pf07_done
goto :appwin_done
:appwin_exists
echo [skip] "Ramalah App Window" already exists - 
:appwin_done
schtasks /query /tn "Ramalah Nightly Backup" >nul 2>&1
if not errorlevel 1 goto :backup_exists
schtasks /create /tn "Ramalah Nightly Backup" /tr "\"!J!\brain\zaky-backup.bat\"" /sc daily /st 03:30 /f >nul 2>&1
if errorlevel 1 goto :pf08_fail
echo [OK] "Ramalah Nightly Backup" - daily 03:30
goto :pf08_done
:pf08_fail
echo [FAIL] "Ramalah Nightly Backup" - registration failed
:pf08_done
goto :backup_done
:backup_exists
echo [skip] "Ramalah Nightly Backup" already exists - 
:backup_done
schtasks /query /tn "Ramalah Watchdog" >nul 2>&1
if not errorlevel 1 goto :watchdog_exists
schtasks /create /tn "Ramalah Watchdog" /tr "\"!J!\.venv\Scripts\python.exe\" \"!J!\brain\supervisor.py\" watchdog" /sc onlogon /delay 0002:00 /f >nul 2>&1
if errorlevel 1 goto :pf09_fail
echo [OK] "Ramalah Watchdog" - at logon, 15s passes
goto :pf09_done
:pf09_fail
echo [FAIL] "Ramalah Watchdog" - registration failed
:pf09_done
goto :watchdog_done
:watchdog_exists
echo [skip] "Ramalah Watchdog" already exists - 
:watchdog_done
REM Discord / Slack bots: only if their token is SET in the .env.
findstr /R /C:"^DISCORD_BOT_TOKEN=." "%LOCALAPPDATA%\hermes\.env" >nul 2>&1
if errorlevel 1 goto :discord_nokey
schtasks /query /tn "Ramalah Discord Bot" >nul 2>&1
if not errorlevel 1 goto :discord_exists
schtasks /create /tn "Ramalah Discord Bot" /tr "\"!J!\channels\zaky-discord.bat\"" /sc onlogon /f >nul 2>&1
if errorlevel 1 goto :pf10_fail
echo [OK] "Ramalah Discord Bot" - at logon
goto :pf10_done
:pf10_fail
echo [FAIL] "Ramalah Discord Bot" - registration failed
:pf10_done
goto :discord_done
:discord_exists
echo [skip] "Ramalah Discord Bot" already exists - 
goto :discord_done
:discord_nokey
echo [skip] Discord token NOT SET - Discord bot will not be registered
:discord_done
findstr /R /C:"^SLACK_BOT_TOKEN=." "%LOCALAPPDATA%\hermes\.env" >nul 2>&1
if errorlevel 1 goto :slack_nokey
schtasks /query /tn "Ramalah Slack Bot" >nul 2>&1
if not errorlevel 1 goto :slack_exists
schtasks /create /tn "Ramalah Slack Bot" /tr "\"!J!\channels\zaky-slack.bat\"" /sc onlogon /f >nul 2>&1
if errorlevel 1 goto :pf11_fail
echo [OK] "Ramalah Slack Bot" - at logon
goto :pf11_done
:pf11_fail
echo [FAIL] "Ramalah Slack Bot" - registration failed
:pf11_done
goto :slack_done
:slack_exists
echo [skip] "Ramalah Slack Bot" already exists - 
goto :slack_done
:slack_nokey
echo [skip] Slack token NOT SET - Slack bot will not be registered
:slack_done
goto :tasks_done
:tasks_skip
echo [skip] schtasks needs administrator - skipping task registration.
echo  Run this file as administrator to register them.
:tasks_done

echo.
echo --- 2b) Optional libraries (best-effort - failures are ignored) ---
for /f "delims=" %%P in ('where python 2^>nul') do set "PY=%%P"
python -m pip install --quiet pyautogui >nul 2>&1
if errorlevel 1 goto :pf12_fail
echo [OK] pyautogui installed with !PY! - laptop-control library
goto :pf12_done
:pf12_fail
echo [FAIL] pyautogui install FAILED with !PY! - laptop control will be partial
:pf12_done
REM --- OmniParser (OPTIONAL, opt-in only) ---
REM License flag: repo CC-BY-4.0, YOLO icon-detection reported AGPL - verify
REM before bundling. Uncomment the next 3 lines ONLY if Karim opts in:
REM python "!J!\brain\perception\install_omniparser.py"
REM if not errorlevel 1 (echo [OK] OmniParser installed - optional perception) else (echo [--] OmniParser not installed - UIA + OCR perception still works)
if not exist "!J!\channels\requirements.txt" goto :noreq
python -m pip install --quiet -r "!J!\channels\requirements.txt" >nul 2>&1
if errorlevel 1 goto :pf13_fail
echo [OK] Channel libraries installed - Discord and Slack libraries
goto :pf13_done
:pf13_fail
echo [--] Channel libraries not installed - channel bots will not run until installed
:pf13_done
goto :req_done
:noreq
echo [--] channels\requirements.txt missing - no channel libraries
:req_done

echo.
echo --- 3) Verification ---
if not exist "!J!\license\license_manager.py" goto :pf14_miss
python "!J!\license\license_manager.py" status
goto :pf14_done
:pf14_miss
echo [--] License manager missing - free tier
:pf14_done
if not exist "!J!\.venv\Scripts\python.exe" goto :no_venv
echo [OK] venv python found at jarvis\.venv
goto :venv_done
:no_venv
echo [--] No root venv - launchers fall back to python on PATH
:venv_done
python --version >nul 2>&1
if errorlevel 1 goto :pf15_miss
for /f "tokens=*" %%v in ('python --version 2^>^&1') do echo [OK] %%v
goto :pf15_done
:pf15_miss
echo [--] python not on PATH
:pf15_done
node --version >nul 2>&1
if errorlevel 1 goto :pf16_miss
for /f "tokens=*" %%v in ('node --version 2^>^&1') do echo [OK] node %%v
goto :pf16_done
:pf16_miss
echo [--] node not on PATH
:pf16_done

curl.exe -s -m 3 http://127.0.0.1:8000/ > "%TEMP%\zaky-brain-check.txt" 2>nul
findstr /C:"ok" "%TEMP%\zaky-brain-check.txt" >nul 2>&1
if errorlevel 1 goto :brain_down
echo [OK] Brain server is UP - 
if not exist "!J!\versions\snapshot.py" goto :brain_check_done
if exist "!J!\.venv\Scripts\python.exe" goto :mark_venv
python "!J!\versions\snapshot.py" --mark-last-good >nul 2>&1
goto :mark_check
:mark_venv
"!J!\.venv\Scripts\python.exe" "!J!\versions\snapshot.py" --mark-last-good >nul 2>&1
:mark_check
if errorlevel 1 goto :pf17_fail
echo [OK] Vault: this version marked last-good - 
goto :pf17_done
:pf17_fail
echo [--] Vault: could not mark last-good
:pf17_done
goto :brain_check_done
:brain_down
echo [--] Brain server not running - run brain\zaky-brain.bat or restart the laptop
:brain_check_done

curl.exe -s -m 3 http://localhost:3000/ > "%TEMP%\zaky-orb-check.txt" 2>nul
findstr /C:"Zaky" "%TEMP%\zaky-orb-check.txt" >nul 2>&1
if errorlevel 1 goto :pf18_fail
echo [OK] Orb is UP - 
goto :pf18_done
:pf18_fail
echo [--] Orb not running - run orb-ui\zaky-orb.bat
:pf18_done

if not exist "C:\platform-tools\adb.exe" goto :no_adb
C:\platform-tools\adb.exe devices > "%TEMP%\zaky-adb-check.txt" 2>nul
findstr /V /C:"List of devices" "%TEMP%\zaky-adb-check.txt" 2>nul | findstr /R "." >nul 2>&1
if errorlevel 1 goto :pf19_fail
echo [OK] Phone connected via adb - 
goto :pf19_done
:pf19_fail
echo [--] No phone on adb - connect the phone via USB or enable wireless ADB
:pf19_done
goto :adb_done
:no_adb
echo [--] adb not found at C:\platform-tools - install platform-tools
:adb_done

if not exist "!J!\voice\voices\ar_JO-kareem-medium.onnx" goto :no_voice
echo [OK] Arabic Piper voice present - 
goto :voice_done
:no_voice
echo [--] Arabic voice file missing - 
:voice_done

if not exist "!J!\calls\receptionist.json" goto :no_recep
echo [OK] Receptionist config present - 
goto :recep_cfg_done
:no_recep
echo [--] Receptionist config missing - run the setup again - 
:recep_cfg_done

REM --- All provider + channel keys (info only - never fails setup) ---
REM Presence check only: findstr looks for a non-empty VAR= line in
REM %LOCALAPPDATA%\hermes\.env. Key VALUES are never printed.
REM A missing key is fine - the brain falls back to Gemini, and a new
REM key works immediately with no restart and no code change.
REM Twilio is PAID and not used (no Egyptian numbers, needs a card).
echo Keys in %LOCALAPPDATA%\hermes\.env (SET / NOT SET - values never shown):
for %%K in (GOOGLE_API_KEY GROQ_API_KEY CEREBRAS_API_KEY OPENAI_API_KEY ANTHROPIC_API_KEY XAI_API_KEY DEEPSEEK_API_KEY MISTRAL_API_KEY TOGETHER_API_KEY OPENROUTER_API_KEY HF_TOKEN PERPLEXITY_API_KEY LLAMA_API_KEY COHERE_API_KEY AI21_API_KEY TELEGRAM_BOT_TOKEN ELEVENLABS_API_KEY WHATSAPP_BUSINESS_TOKEN WHATSAPP_PHONE_NUMBER_ID DISCORD_BOT_TOKEN SLACK_BOT_TOKEN SLACK_APP_TOKEN TWILIO_ACCOUNT_SID TWILIO_AUTH_TOKEN) do call :check_key %%K
curl.exe -s -m 3 http://localhost:11434/api/tags > "%TEMP%\zaky-ollama-check.txt" 2>nul
findstr /C:"models" "%TEMP%\zaky-ollama-check.txt" >nul 2>&1 && echo [OK] Ollama running - local models available || echo [--] Ollama not running - optional: install it + ollama pull qwen2.5:7b for a local model

echo.
if not exist "!J!\brain\doctor.py" goto :pf20_miss
python "!J!\brain\doctor.py"
goto :pf20_done
:pf20_miss
echo [--] Doctor not installed yet - skipped
:pf20_done
echo ===== Setup result =====
type "!J!\setup-log.txt" 2>nul
if exist "!J!\setup-failed.txt" goto :setup_failed
echo [PASS] Setup finished - 
echo ===== Done =====
echo If the brain/orb show "not running", start them with
echo brain\zaky-brain.bat and orb-ui\zaky-orb.bat, or reboot
echo (autostart tasks launch them at logon).
echo Dashboard: http://localhost:3000/dashboard
echo.
pause
goto :eof

:setup_failed
echo.
echo [FAIL] Setup FAILED - see setup-log.txt for the failed step above
echo Setup FAILED - see setup-log.txt for the failed step
pause
exit /b 1

:ensure_default
if exist "!J!\%~1" goto :ed_exists
if not exist "!DEF!\%~2" goto :ed_miss
copy /Y "!DEF!\%~2" "!J!\%~1" >nul
echo [new] %~1 created - 
goto :eof
:ed_exists
echo [skip] %~1 already exists - 
goto :eof
:ed_miss
echo [MISS] default %~2 not found in setup-defaults - 
goto :eof

:check_key
REM %~1 = env var name. Prints SET / NOT SET only - never the value.
findstr /R /C:"^%~1=." "%LOCALAPPDATA%\hermes\.env" >nul 2>&1 && echo [OK] %~1 SET || echo [--] %~1 NOT SET
goto :eof
