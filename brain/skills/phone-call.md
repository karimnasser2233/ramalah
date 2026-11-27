---
name: phone-call
description: >
  Make or answer a real phone call on Karim's behalf through his own
  phone. Trigger when Karim asks Ramalah to call someone ("اتصل بـ…",
  "call X", "كلم فلان") or when a call comes in and Karim asked Ramalah
  to answer it. Calls go through Karim's Nothing Phone (1) via Microsoft
  Phone Link on his laptop — his number, his minutes; the laptop only
  does speech-to-text / reasoning / text-to-speech. Never dials on its
  own initiative.
version: 0.2.0
status: wired to component 2 — uses calls/call_agent.py --live (Phone Link + VB-Cable)
---

# phone-call skill

## Purpose
Let Karim say "call X" to Ramalah on Telegram and have the call go out
from **his phone, his number, his minutes** — the computer only does
STT / reasoning / TTS. Same for incoming calls Karim asks Ramalah to take.
This is the model Karim chose for the whole Ramalah build. Full call
behaviour (word-for-word scripts, what Ramalah may never say) lives in
`~/workspace/zaky/calls/call-flow.md` — this skill follows it exactly.

## When to trigger
- Karim asks for an outgoing call: "اتصل بمحمد", "call Eman",
  "كلم صاحب الشقة وقول له…".
- An incoming call arrives and Karim asked Ramalah to answer it.
- A scheduled task says a call is due (component 7 will drive this later).
- Do NOT trigger for: sending a WhatsApp message (use phone-control),
  looking up a number (use contacts/memory first), or any call Karim
  did not ask for. **Ramalah never calls anyone on its own initiative.**

## Inputs the skill needs (ask if missing — never guess)
| Field | Meaning | Example |
|---|---|---|
| `contact` | Who to call — name as Karim said it | "محمد أسواني" / "Eman" |
| `number` | Phone number, resolved from contacts or from Karim | `+20 1...` (E.164, with country code) |
| `purpose` | One line: why the call, in Karim's words | "يسأل عن سعر الشقة" |
| `message` | Exact words to deliver (outgoing), Karim's wording, don't rewrite | "قول له السعر النهائي كام" |
| `language` | Arabic (Egyptian) or English | `ar` / `en` |
| `confirm` | Karim confirmed the call (yes/no) | must be `yes` before dialling |

**Confirmation is mandatory.** Ramalah must read back name + number +
purpose/message and get an explicit "yes / تمام / اتصل" before any dial.
No silent calls, ever. No calls after 22:00 Egypt time unless Karim
explicitly says so.

## How it works (real interface — component 2, already built)
Component 2 is `~/workspace/zaky/calls/` — `call_agent.py` plus
`call-flow.md`, `audio-routing.md`, `phone-link-setup.md`.

**Outgoing call — two steps:**
1. **Dial (Phone Link):** place the call from the laptop through
   Microsoft Phone Link (Phone Link app → dial the number) or, if Phone
   Link dialling is unavailable, via the phone-control skill
   (`zaky_phones.py --device phone1 open-app com.phone` + taps).
   `call_agent.py` itself NEVER dials — it only handles the conversation
   once the call is connected.
2. **Talk (call agent, live mode):** once connected, run from
   `~/workspace/zaky/calls/` (venv active, VB-Cable installed):
   ```bash
   python call_agent.py --live --lang ar --caller-name "<name>"
   ```
   Audio path (free VB-Cable, see `calls/audio-routing.md`):
   caller voice comes in on "CABLE Output", Ramalah speaks out on
   "CABLE Input" into Phone Link. Requires the laptop + phone + VB-Cable;
   not testable in a Linux VM (no PortAudio).

**Incoming call:** Phone Link shows it on the laptop. If Karim doesn't
pick up (or asked Ramalah to answer), run the same `--live` command and
follow `call-flow.md` §3 scripts verbatim — greeting first:
"أهلاً، ده ذكي، مساعد كريم الشخصي. مين معايا؟"

**Brain:** reply generation is the pluggable `respond(text, state)` in
`call_agent.py`. Default is a built-in mock (rule-based, Arabic +
English) that follows `call-flow.md`. To plug the Hermes brain in, set:
```bash
ZAKY_BRAIN_MODULE=<module with respond(text, state) -> str> python call_agent.py --live
```
Until that bridge module exists, the mock brain answers from the
call-flow scripts — the call never crashes because the brain is missing.

**Testing without hardware:** `python call_agent.py --simulate
--caller-lines caller_script.txt --out-wav replies.wav` runs the whole
conversation logic end-to-end (see `calls/call_agent.py` header).

**Logs:** text transcripts only, in `calls/logs/`. Never record call audio.

## Safety rules (from calls/call-flow.md §4 — never break these)
- Always identify as Ramalah, Karim's assistant, in the first sentence.
  Never pretend to be Karim.
- Never promise payment or a money transfer; never share a wallet
  address, bank details, home address, another person's number, email,
  or any password — for Karim or anyone else.
- Never confirm an appointment, price, or commitment on Karim's behalf —
  say "هرجع لكريم" ("I'll check with Karim") instead.
- If the caller asks for Karim directly: take a message (name + number
  if shown + full message + time), confirm "سجّلت رسالتك وهبلّغها لكريم",
  tell Karim immediately. Never promise a callback time.
- Never use Twilio by default (no Egyptian numbers; needs a card after
  trial credit). Twilio is a documented fallback only — see
  `calls/twilio-fallback.md`. Never pay for a call service.
- If the other side is abusive: one calm apology, offer to take a
  message, then end the call politely and log it.
