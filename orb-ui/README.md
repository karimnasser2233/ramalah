# Ramalah — Orb UI (Component 2 of 7)

Dark full-screen interface for Karim Nasser's Luke-style Ramalah assistant:
a glowing animated orb, voice waveform, bilingual (EN / عربي RTL) chat panel,
status readouts, and wake / mute / clear controls.

Runs **fully offline** in demo mode. No accounts, no API keys, no payments,
no external services.

## Run it (Windows 11 laptop — Karim's machine)

```powershell
cd zaky\orb-ui
npm install
npm run dev
```

Then open **http://localhost:3000** in the browser.

Production build (optional):

```powershell
npm run build
npm run start
```

Requirements: Node.js 18+ (tested with Node v24.22.1 / npm 10.9.4).

## What you see

- **Orb** — pulsing rings, colour by state: idle amber/blue, listening green,
  thinking purple, speaking cyan.
- **Waveform** — animated bars. Live from the microphone via the WebAudio
  analyser when mic permission is granted (labelled `MIC LIVE`); otherwise a
  simulated waveform (labelled `SIMULATED`).
- **Chat panel** — conversation history with timestamps, text input, and a
  mic button (hold to talk; uses the Web Speech API where the browser
  supports it, otherwise hold = listening indicator). Ramalah replies are read
  aloud via speech synthesis unless muted.
- **Status row** — model, voice engine, phone link status, time, and a
  `DEMO MODE` / `LIVE MODE` badge.
- **Language toggle** — EN / عربي; Arabic switches the whole page to RTL.
- **Control bar** — wake/sleep, mute/unmute, clear chat.

## Demo mode vs live mode

- **Demo mode (default):** no backend needed. `/api/chat` answers with the
  built-in mock responder (`lib/mock.js`) — short bilingual replies, clearly
  labelled `DEMO MODE` on every Ramalah message and in the status bar.
- **Live mode:** set the `BRAIN_URL` environment variable to the brain
  component's chat endpoint (see `PROTOCOL.md`) and restart:

  ```powershell
  $env:BRAIN_URL="http://localhost:8000/chat"
  npm run dev
  ```

  When the brain answers, the badge flips to `LIVE MODE`. If the brain is
  unreachable, the UI falls back to the mock and stays honest about it.

  Optional WebSocket streaming: set `NEXT_PUBLIC_ZAKY_WS_URL`
  (default `ws://localhost:3001`) — see `lib/zaky-client.js` and
  `PROTOCOL.md`. The UI works fine without it.

## How the brain (component 1) connects later

The brain only needs to implement **one** of these (details in `PROTOCOL.md`):

1. **HTTP (easiest):** `POST {BRAIN_URL}` with `{ message, lang }`,
   reply `{ reply, state }`.
2. **WebSocket:** `ws://localhost:3001`, JSON envelopes
   `user_message` / `zaky_reply` / `state` / `wake`.

No changes to the UI are needed — just point `BRAIN_URL` at the brain.

## Phone link status

Shows `Not linked` until component 5 (phone control) exists. To flip it,
build with `NEXT_PUBLIC_PHONE_LINKED=true`.

## Project layout

```
app/
  layout.js          Root layout + metadata
  page.js            Main screen (state machine: idle/listening/thinking/speaking)
  globals.css        All styling (dark theme, orb animations)
  api/chat/route.js  /api/chat — proxies to BRAIN_URL or mock responder
components/
  Orb.js             Glowing orb (CSS animation, state colours)
  Waveform.js        Canvas waveform (live mic analyser or simulated)
  ChatPanel.js       History + input + hold-to-talk mic
  StatusBar.js       Model / voice / phone / time / mode badge
lib/
  i18n.js            EN + AR strings
  mock.js            Demo-mode responder
  zaky-client.js   fetch + WebSocket hook points
PROTOCOL.md          JSON protocol for the brain backend
```

## Notes / limits

- Microphone + speech recognition need a browser that supports them
  (Chrome/Edge on Windows do); on unsupported browsers the waveform is
  simulated and the mic button is a listening indicator.
- The orb and waveform are pure CSS/canvas — no external assets, so the
  page works with no internet at all.
