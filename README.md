# Ramalah (ذكي) — Karim Nasser's personal AI assistant

Ramalah is a full personal AI assistant in the style of Luke Cutting's
J.A.R.V.I.S.: the same glowing orb interface and the same surfaces —
brain, voice, phone control, phone calls, gestures, browser automation —
built to run on Karim's own Windows 11 laptop and his Nothing Phone (1).

**Cost: $0/month.** Every component is free and local except the Gemini
free-tier API for the brain. No payments, no credit card, no paid service
required. Two optional paid upgrades (ElevenLabs voice, Twilio calls) are
documented and never required.

> **Rename note (26 Nov 2026):** the system was first built as "Jarvis"
> and renamed to **Ramalah** on Karim's order. The identity is Ramalah
> everywhere — orb UI, Hermes persona, Telegram bot, greetings, docs.
> One legacy name survives for compatibility: the environment variable
> `JARVIS_BRAIN_MODULE` is still accepted as a fallback for
> `ZAKY_BRAIN_MODULE`. References to "Luke's Jarvis" in research docs
> mean Luke Cutting's system, not this one.

## The 7 surfaces

| # | Surface | Folder | What it is |
|---|---|---|---|
| 1 | Brain | `brain/` | Hermes Agent (free, open-source) + Gemini free tier + Telegram gateway + memory + skills |
| 2 | Orb UI | `orb-ui/` | Next.js app: glowing orb, waveform, chat panel, AR/EN with RTL, demo + live modes |
| 3 | Voice loop | `voice/` | Mic → faster-whisper STT → brain → Piper TTS → speaker (all local/free; AR + EN) |
| 4 | Phone control | `phone-control/` | Python + ADB: screen, apps, tap/swipe/type, screenshots, notifications; 1–3 phones |
| 5 | Calls | `calls/` | Calls go through Karim's own phone (Phone Link + VB-Cable); PC does only STT/LLM/TTS |
| 6 | Gestures | `gestures/` | MediaPipe hand tracking via webcam (free alternative to AirTouch): wave/pinch/fist/point |
| 7 | Browser automation | `browser-automation/` | Playwright + Chromium: open/read/screenshot/fill forms, with hard safety rules |

## Quick start

Read **[SETUP.md](SETUP.md)** — it has the full guide in Arabic + English,
including the 3 keys Karim pastes himself and the verification checklist.

```powershell
.\install.ps1          # automatic installer (Windows 11)
# then paste the 3 keys into brain\.env and follow SETUP.md
```

## Architecture

```
You ──Telegram──▶ Hermes brain (Gemini free) ──▶ skills
You ──voice──────▶ mic → Whisper STT → brain → Piper TTS → speaker
You ──orb UI─────▶ Next.js page (localhost:3000) → brain API
Brain ──skills───▶ phone-control (ADB) · calls (Phone Link + VB-Cable)
                    · gestures (MediaPipe) · browser (Playwright)
Phone ──calls────▶ YOUR number, YOUR minutes — the PC only does STT/LLM/TTS
```

## Status — what was tested vs what needs Karim's laptop

Tested in this Linux VM on 26 Nov 2026 (see each component's `STATUS.md`):

- ✅ Orb UI: `npm install` + `npm run build` pass; page serves HTTP 200 with orb/chat/status markup; demo chat works in EN + AR.
- ✅ Voice loop: full `--test` end-to-end in AR + EN (Whisper base transcribes, Piper synthesises); both voices downloaded.
- ✅ Phone control: 17/17 mock tests pass; safety denylists enforced.
- ✅ Calls: full simulated calls pass in AR + EN (greeting → take-a-message → goodbye); real faster-whisper STT smoke-tested.
- ✅ Gestures: classifier 5/5 on synthetic landmarks; real open-palm photo detected (confidence 0.95); video mode 90/90 frames.
- ✅ Brain: configs parse; install command + Gemini model verified against official docs; no secrets anywhere.
- ✅ Browser automation: code compiles; Playwright import is lazy with a clean install message.

Still needs Karim's laptop + phone (nothing here is faked as done):

- Paste the 3 keys (Gemini, Telegram token, Telegram user ID) and run Hermes.
- Orb UI in a real browser (mic permission, RTL eyeball check).
- Voice `--loop` with a real mic; phone-control against the real Nothing Phone 1 (USB debugging + RSA prompt).
- Phone Link pairing + VB-Cable install + first live AI call.
- Gestures with the real webcam (only open-palm proven on a real hand so far).
- Browser automation first live run (`open https://example.com`).

## Safety rules

- No money, ever — no payments, orders, or subscriptions.
- No passwords in files — keys live only in `brain/.env`, which is gitignored.
- No dialling or messaging without Karim's confirmation.
- Everything runs on Karim's own laptop and phone.
