# Ramalah Control Panel — Deploy to the laptop

The dashboard lives in the orb (Next.js) app. Copy the files below from
`Downloads` into the working copy, then restart the orb. No new accounts,
no keys, no payments — everything runs locally.

Working copy on the laptop:

```
C:\Users\naser\Downloads\zaky-source (2)\jarvis
```

## 1. Download the files

Save every file from Ramalah's message into your `Downloads` folder, keeping
the names exactly as sent (the API files are named `route-<name>.js` so
they don't overwrite each other in Downloads — they are renamed to
`route.js` by the copy commands below).

## 2. Copy them into place (PowerShell)

Run this whole block in PowerShell. It creates the new folders, copies
every file, and lists what changed:

```powershell
$J = "C:\Users\naser\Downloads\zaky-source (2)\jarvis"
$D = "$env:USERPROFILE\Downloads"
New-Item -ItemType Directory -Force "$J\orb-ui\app\dashboard" | Out-Null
New-Item -ItemType Directory -Force "$J\orb-ui\app\api\status" | Out-Null
New-Item -ItemType Directory -Force "$J\orb-ui\app\api\model" | Out-Null
New-Item -ItemType Directory -Force "$J\orb-ui\app\api\phone" | Out-Null
New-Item -ItemType Directory -Force "$J\orb-ui\app\api\control" | Out-Null
New-Item -ItemType Directory -Force "$J\orb-ui\app\api\greeting" | Out-Null
New-Item -ItemType Directory -Force "$J\orb-ui\app\api\voice" | Out-Null
New-Item -ItemType Directory -Force "$J\orb-ui\app\api\keys" | Out-Null

# Dashboard page (new)
Copy-Item "$D\page-dashboard.js" "$J\orb-ui\app\dashboard\page.js" -Force
# API routes (new) — renamed to route.js on copy
Copy-Item "$D\route-status.js"   "$J\orb-ui\app\api\status\route.js" -Force
Copy-Item "$D\route-model.js"    "$J\orb-ui\app\api\model\route.js" -Force
Copy-Item "$D\route-phone.js"    "$J\orb-ui\app\api\phone\route.js" -Force
Copy-Item "$D\route-control.js"  "$J\orb-ui\app\api\control\route.js" -Force
Copy-Item "$D\route-greeting.js" "$J\orb-ui\app\api\greeting\route.js" -Force
Copy-Item "$D\route-voice.js"    "$J\orb-ui\app\api\voice\route.js" -Force
Copy-Item "$D\route-keys.js"     "$J\orb-ui\app\api\keys\route.js" -Force
# Shared server helpers (new)
Copy-Item "$D\dashboard-server.js" "$J\orb-ui\lib\dashboard-server.js" -Force
# Orb home page + styles (changed — adds the Dashboard button + dashboard CSS)
Copy-Item "$D\page.js" "$J\orb-ui\app\page.js" -Force
Copy-Item "$D\globals.css" "$J\orb-ui\app\globals.css" -Force
# Brain: model + greeting from the dashboard (changed)
Copy-Item "$D\zaky_brain.py" "$J\calls\zaky_brain.py" -Force
# Voice loop: reads voice.json (changed)
Copy-Item "$D\voice_loop.py" "$J\voice\voice_loop.py" -Force
# Call agent: Piper voice fallback from voice.json (changed)
Copy-Item "$D\call_agent.py" "$J\calls\call_agent.py" -Force
# Default settings (new — the dashboard overwrites these when you save)
Copy-Item "$D\model.json" "$J\brain\model.json" -Force
Copy-Item "$D\greeting.json" "$J\brain\greeting.json" -Force
Copy-Item "$D\voice.json" "$J\voice\voice.json" -Force
```

## 3. Restart the orb

In the orb window press `Ctrl+C`, then double-click `zaky-orb.bat` again
(the brain server can keep running — no restart needed for it).

## 4. Open the dashboard

http://localhost:3000/dashboard — or click the **⚙ Dashboard** button on
the orb home page.

## What changed (every file)

| File | What it does |
|---|---|
| `orb-ui/app/dashboard/page.js` | The dashboard UI: status cards, model picker, phone panel, API keys, voice settings, greeting |
| `orb-ui/app/api/status/route.js` | GET probes: brain (port 8000), phone (`adb devices`), Ollama; honest statuses only |
| `orb-ui/app/api/model/route.js` | GET/POST `brain/model.json` — free Gemini models only, or a detected local Ollama model |
| `orb-ui/app/api/phone/route.js` | POST runs `zaky_phones.py` (battery, screenshot, lock, unlock, screen on/off, open app, tap, key) |
| `orb-ui/app/api/control/route.js` | POST starts a component's `.bat` (brain, voice, gestures, calls) in its own window |
| `orb-ui/app/api/greeting/route.js` | GET/POST `brain/greeting.json` |
| `orb-ui/app/api/voice/route.js` | GET/POST `voice/voice.json` (Piper voices found in `voice/voices/`) |
| `orb-ui/app/api/keys/route.js` | GET reports only SET / NOT SET for `GOOGLE_API_KEY` + `TELEGRAM_BOT_TOKEN` — values never leave the file |
| `orb-ui/lib/dashboard-server.js` | Shared path/JSON/exec helpers for the routes |
| `orb-ui/app/page.js` | Adds the ⚙ Dashboard button to the orb home page |
| `orb-ui/app/globals.css` | Dashboard styles (same dark theme as the orb) |
| `calls/zaky_brain.py` | Reads `brain/model.json` + `brain/greeting.json` on every reply; Ollama provider routes to local Ollama |
| `voice/voice_loop.py` | Reads `voice/voice.json` (+ `ZAKY_PIPER_VOICE` env override) for Piper voices |
| `calls/call_agent.py` | Piper voice falls back to `voice/voice.json` when `ZAKY_PIPER_VOICE` is unset |
| `brain/model.json` | Default: `gemini-3.5-flash-lite` |
| `brain/greeting.json` | Default greeting line |
| `voice/voice.json` | Default: Arabic `ar_JO-kareem-medium`, English `en_US-lessac-medium` |

## Notes

- **Model changes apply on the next reply** — no restart. Voice changes
  need the voice loop restarted (`zaky-voice.bat`).
- **Telegram status is "unknown" by design**: the dashboard cannot probe
  Telegram from here — check `@ZakyKarimBot` in Telegram itself.
- **Ollama is optional**: if Ollama isn't installed, that section just says
  so. Install from https://ollama.com, pull a model (`ollama pull llama3.2`),
  and it appears in the picker automatically.
- **`/api/chat` is untouched** — the orb keeps working exactly as before.
