# Ramalah — Brain (Component 1 of 7)

The brain of Karim's Luke-style personal assistant: **Hermes Agent**
(free, open-source, Nous Research) running on his Windows 11 laptop,
thinking with **Gemini free tier** (Google AI Studio), talking to him on
**Telegram**. Everything here is free — no payments, no credit card, no
paid signup anywhere.

> **Where to run this:** on Karim's Windows 11 laptop. This folder was
> built in a Linux VM and could NOT be executed on Windows there — see
> `STATUS.md` for exactly what was verified here and what must run on
> the laptop.

## Quick start (on the laptop, in order)

```powershell
# 1. Install Hermes (official installer + verification)
.\hermes-install.ps1

# 2. Gemini key — free tier, you paste it yourself:
#    https://aistudio.google.com/apikey  -> Create API key (no billing)
#    Copy .env.example to %LOCALAPPDATA%\hermes\.env and paste the key.

# 3. Config
Copy-Item config\config.yaml "$env:LOCALAPPDATA\hermes\config.yaml"

# 4. Memory + persona + skills
Copy-Item memory\MEMORY.md, memory\USER.md, memory\SOUL.md "$env:LOCALAPPDATA\hermes\memory\" -Force
Copy-Item skills\* "$env:LOCALAPPDATA\hermes\skills\" -Recurse -Force
#    (If Hermes keeps memory/skills somewhere else on your install,
#     `hermes doctor` will say so — use the path it reports.)

# 5. First chat — if it answers, the brain is live:
hermes

# 6. Telegram gateway (full steps in telegram-setup.md):
hermes gateway setup
hermes gateway start
```

## What's in this folder

| File | What it is |
|---|---|
| `hermes-install.ps1` | Installs Hermes on Windows (official installer), verifies with `hermes --version` + `hermes doctor`, prints next steps. Desktop-app alternative noted in comments. |
| `.env.example` | Template only — the 3 secrets Karim pastes himself (Gemini key, Telegram token, his Telegram user ID). No real values, ever. |
| `.gitignore` | Keeps the real `.env` out of git. |
| `config/config.yaml` | Hermes config: model `gemini-3.8-flash` (Gemini free tier, tool use), Telegram gateway on, memory on, skills dir. |
| `memory/MEMORY.md` | Long-term memory starter (Karim, Easy Solution, devices, rules). |
| `memory/USER.md` | Who Karim is (languages, timezone, preferences). |
| `memory/SOUL.md` | Ramalah persona: direct, written replies, Egyptian Arabic when spoken to in Arabic. |
| `telegram-setup.md` | Telegram gateway, step-by-step, Arabic + English. |
| `skills/phone-call.md` | Calls via component 2: `call_agent.py --live` (Phone Link + VB-Cable); verbatim scripts in `calls/call-flow.md`. |
| `skills/phone-control.md` | Phone control via component 3: `zaky_phones.py` (ADB); WhatsApp send is an open → screenshot → tap → type → send sequence. |
| `skills/README.md` | The interface each skill expects from its component. |
| `STATUS.md` | What was built, what was verified in the VM, what still needs the laptop. |

## Key decisions (verified 2026-11-26)
- **Model is `gemini-3.8-flash`, NOT `gemini-2.0-flash`.** 2.0 Flash was
  retired (June 2026); Google's official pricing page lists 3.8 Flash as
  free tier ("Free of charge", engineered for autonomous agents, supports
  function calling). Fallback: `gemini-3.5-flash-lite` (also free).
- **Hermes install (Windows):** official PowerShell installer from the
  Hermes installation guide (hermes-agent.nousresearch.com). Desktop
  alternative: Microsoft Store / `.appinstaller` (Win 11 22H2+).
- **Keys:** Hermes reads `GOOGLE_API_KEY` (or `GEMINI_API_KEY`) from
  `%LOCALAPPDATA%\hermes\.env`; native provider `gemini`, base URL
  `https://generativelanguage.googleapis.com/v1beta`, native model IDs
  with no `google/` prefix.
- **Calls go through Karim's own phone** (his number/minutes) — Twilio
  has no Egyptian numbers and needs a card after trial credit, so the
  calls component (2) must not use it.

## The other 6 components (not this folder — do not touch from here)
2 `../calls/` — phone calls via Karim's phone · 3 `../phone-control/` —
ADB control of the Nothing Phone (1) · 4 `../voice/` — speech ·
5 `../orb-ui/` — orb interface · 6 `../gestures/` — gestures ·
7 scheduling/memory glue (coordinator's scope).
