# Ramalah — Master Setup / دليل الإعداد الكامل

**Ramalah (ذكي)** is Karim Nasser's personal AI assistant, built in the style
of Luke Cutting's J.A.R.V.I.S.: the same orb interface, the same surfaces
(brain, voice, phone control, calls, gestures, browser automation) —
running on Karim's own Windows 11 laptop and his Nothing Phone (1).

Everything is **free**. No payments, no credit card, no paid API required.
The only things that cost money in this whole project are two *optional*
upgrades that are documented but never required: ElevenLabs voice and
Twilio calls. Ramalah works without either.

---

## 1. What you need / اللي محتاجه

| Item | Notes |
|---|---|
| Windows 11 laptop | Ramalah runs here, always on when you want him listening |
| Nothing Phone (1) | Android, for phone control + calls + Telegram |
| Python 3.12+ | From python.org (tick "Add to PATH") |
| Node.js 20+ | From nodejs.org (for the orb UI) |
| Google account | karimchat2233@gmail.com — for the free Gemini key |
| Telegram | For talking to Ramalah from your phone |

## 2. The 3 keys you paste yourself / المفاتيح اللي انت بتحطها بنفسك

Ramalah never stores passwords or keys in the project files. You paste these
three values into `brain/.env` (created from `.env.example` — never share
that file):

1. **`GOOGLE_API_KEY`** — free Gemini key from Google AI Studio
   (https://aistudio.google.com/apikey). Free tier, no card. This is Ramalah's brain.
2. **`TELEGRAM_BOT_TOKEN`** — from @BotFather on Telegram (send `/newbot`,
   name it **Ramalah**, copy the token).
3. **`TELEGRAM_ALLOWED_USER_ID`** — your own Telegram ID from @userinfobot.
   Only you may talk to Zaky.

That is all. No other accounts, no other keys.

## 3. Install order / ترتيب الإعداد

Run the automatic installer first, then the short manual steps:

```powershell
# From the project folder, in PowerShell:
.\install.ps1
```

It installs Hermes, creates the Python environments, installs the orb UI,
and copies the configs. Then, in order:

| # | Step | Guide |
|---|---|---|
| 1 | Paste the 3 keys into `brain/.env` | `brain/.env.example` shows the format |
| 2 | Start Hermes + Telegram | `brain/README.md` + `brain/telegram-setup.md` |
| 3 | Talk to Ramalah on Telegram | Send him a message — he should answer |
| 4 | Open the orb UI | `orb-ui/README.md` — `npm run dev`, open http://localhost:3000 |
| 5 | Voice loop test | `voice/README.md` — `python voice_loop.py --test`, then `--loop` with the mic |
| 6 | Phone control | `phone-control/WINDOWS_SETUP.md` — enable USB debugging, connect the phone, run `list` |
| 7 | Calls (Phone Link) | `calls/phone-link-setup.md` then `calls/audio-routing.md` — pair Phone Link, install VB-Cable, test a call |
| 8 | Gestures | `gestures/README.md` — webcam test |
| 9 | Browser automation | `browser-automation/README.md` — `python -m playwright install chromium`, test `open https://example.com` |

## 4. How the pieces fit / إزاي الأجزاء بتتوصل ببعض

```
You ──Telegram──▶ Hermes brain (Gemini free) ──▶ skills
You ──voice──────▶ mic → Whisper STT → brain → Piper TTS → speaker
You ──orb UI─────▶ Next.js page (localhost:3000) → brain API
Brain ──skills───▶ phone-control (ADB) · calls (Phone Link + VB-Cable)
                    · gestures (MediaPipe) · browser (Playwright)
Phone ──calls────▶ YOUR number, YOUR minutes — the PC only does STT/LLM/TTS
```

The brain hook for the voice loop and the call agent is one environment
variable: `ZAKY_BRAIN_MODULE` (a module exposing `respond(text, ...)`).
If it is not set, both components run in mock mode and say so honestly.

## 5. Verification checklist / قائمة التأكد

- [ ] `hermes --version` prints a version
- [ ] Ramalah answers on Telegram
- [ ] Orb page opens at http://localhost:3000, orb animates, DEMO badge shows
- [ ] `voice_loop.py --test` transcribes both samples and writes reply wavs
- [ ] `zaky_phones.py --mock list` shows phone1 (mock), then real `list` shows the Nothing Phone
- [ ] Phone Link: a manual call from the PC works before trying the AI call
- [ ] `zaky_browser.py open https://example.com` prints the page title
- [ ] Wave at the webcam → orb wakes (gestures)

## 6. Costs / التكلفة

| Item | Cost |
|---|---|
| Hermes Agent | $0 (open source) |
| Gemini free tier (brain) | $0 |
| Whisper STT (local) | $0 |
| Piper TTS (local) | $0 |
| Playwright + Chromium | $0 |
| MediaPipe gestures | $0 |
| Phone Link + VB-Cable | $0 |
| Calls through your phone | your normal mobile minutes (Twilio NOT used) |
| **Total** | **$0 / month** |
| Optional: ElevenLabs voice | from ~$5/mo — documented in `voice/elevenlabs-upgrade.md`, never required |
| Optional fallback: Twilio | $0.209/min to Egyptian mobiles + card after $15 trial — documented in `calls/twilio-fallback.md`, not the default |

## 7. Troubleshooting / حل المشاكل

- **Hermes says quota errors** → Gemini free tier is per-day; wait, or
  switch the fallback model in `brain/config/config.yaml`
  (`gemini-3.5-flash-lite`). Never enable billing.
- **Telegram bot doesn't answer** → check the token in `brain/.env` and
  that `TELEGRAM_ALLOWED_USER_ID` is your ID (from @userinfobot).
- **Orb page won't open** → `cd orb-ui; npm install; npm run dev` and
  check port 3000 is free.
- **Mic doesn't work in the voice loop** → check Windows microphone
  permission for the terminal; test `--test` first (no mic needed).
- **Phone not listed by ADB** → re-check USB debugging + the RSA prompt
  on the phone; try another cable/port; see `phone-control/WINDOWS_SETUP.md`.
- **Phone Link call has no audio** → check the VB-Cable devices in
  Windows Sound settings per `calls/audio-routing.md`; test each leg alone.
- **Gestures don't fire** → good light on your face, hand 30–60 cm from
  the webcam; see `gestures/README.md` for thresholds.

## 8. Safety rules Ramalah lives by / قواعد أمان

- Never sends money, pays, orders, or subscribes — anything with money
  needs Karim to do it himself.
- Never shares passwords, wallet details, or personal data.
- Never dials a number or sends a message without Karim's confirmation.
- Everything runs on Karim's own laptop and phone — nothing is uploaded
  anywhere except the Gemini API calls for the brain.
