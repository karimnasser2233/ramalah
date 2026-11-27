# Orb UI — Status (Component 2 of 7)

## What was built

Working Next.js 14 (App Router, plain JavaScript — no TypeScript, to keep the
build light on low-RAM machines) app in `~/workspace/zaky/orb-ui/`, dark
full-screen, fully offline in demo mode. No API keys, no passwords, no paid
services anywhere.

- **Orb** (`components/Orb.js`) — CSS-animated glowing orb, pulsing rings,
  colour by state: idle amber/blue, listening green, thinking purple,
  speaking cyan.
- **Waveform** (`components/Waveform.js`) — canvas bars; live from the mic
  via WebAudio AnalyserNode when permission is granted (labelled `MIC LIVE`),
  otherwise simulated (labelled `SIMULATED`).
- **Chat panel** (`components/ChatPanel.js`) — history with timestamps and
  per-message DEMO/LIVE badges, text input, hold-to-talk mic button (Web
  Speech API recognition where supported), TTS read-aloud of Ramalah replies
  unless muted.
- **Status bar** (`components/StatusBar.js`) — model, voice engine, phone
  link status (`Not linked` until component 5), live clock, DEMO/LIVE badge.
- **Language toggle** — EN / عربي; Arabic switches the whole page to RTL
  (`dir="rtl"` on `<html>`), all strings bilingual (`lib/i18n.js`).
- **Control bar** — wake/sleep, mute/unmute, clear chat.
- **Backend hook** — `POST /api/chat` (`app/api/chat/route.js`): proxies to
  `BRAIN_URL` when set (mode `live`), otherwise the built-in mock responder
  (`lib/mock.js`, mode `demo`, falls back honestly if the brain is
  unreachable). WebSocket hook point in `lib/zaky-client.js`
  (`ws://localhost:3001`, `NEXT_PUBLIC_ZAKY_WS_URL`). Full JSON contract
  in `PROTOCOL.md`.
- **Docs** — `README.md` (run instructions, demo vs live, brain hookup),
  `PROTOCOL.md` (HTTP + WebSocket contract, env vars), this file.
- `.gitignore` covers `node_modules/` and `.next/`. `jsconfig.json` defines
  the `@/` path alias.

## Verification (this VM: Node v24.22.1, npm 10.9.4, ~400 MB free RAM)

Commands run (all from `~/workspace/zaky/orb-ui/`):

1. `NEXT_TELEMETRY_DISABLED=1 npm install --no-audit --no-fund`
   → **PASS** — `added 21 packages`, exit 0. (npm warned Next 14.2.5 has a
   security vulnerability — see fix in step 4.)
2. `NEXT_TELEMETRY_DISABLED=1 NODE_OPTIONS=--max-old-space-size=1024 npm run build`
   → **FAIL first run** — `@/` alias unresolved (`Can't resolve
   '@/components/Orb'` etc.). Root cause: no `jsconfig.json`.
   **Fix:** added `jsconfig.json` with `baseUrl` + `@/*` paths.
   Re-run → **PASS** — `✓ Compiled successfully`, 5/5 static pages,
   `/` 5.13 kB / 92.2 kB first load, `/api/chat` dynamic route present.
3. Production server smoke test: `npx next start -p 3000`, then
   - `curl http://localhost:3000/` → **HTTP 200**; page HTML contains
     `orb-wrap`, `orb-core`, `waveform`, `chat-panel`, `status-bar`,
     `DEMO MODE`.
   - `POST /api/chat {"message":"hello","lang":"en"}` → **PASS** —
     `{"reply":"Hello Karim, Zaky here. Ready when you are — this is still demo mode.","mode":"demo","state":"speaking"}`.
   - `POST /api/chat {"message":"الوقت","lang":"ar"}` → **PASS** — Arabic
     mock reply with current time, `mode: "demo"`.
   - Server killed afterwards (PID kill; port 3000 confirmed closed).
4. Security patch: `npm install next@14.2.35` (latest patched 14.2.x) →
   **PASS**, `npm ls next` → `next@14.2.35`; rebuild → **PASS**;
   re-ran server smoke test on 14.2.35 → page **HTTP 200**,
   `/api/chat` `who are you` → correct demo reply; server killed, port
   3000 confirmed closed (connection refused).

No screenshot was taken: this VM has no headless-browser screenshot tool
wired for this task, and the brief was to keep the dev-server test short
under tight RAM. The curl checks above prove the page renders (HTTP 200 +
orb/chat/status markup in the HTML) and the API works in both languages.

## What still needs Karim's laptop

- `npm install` + `npm run dev` on Windows 11, open http://localhost:3000,
  and eyeball the orb/waveform in a real browser (colours, animation,
  RTL layout).
- Grant mic permission in the browser and confirm the waveform flips to
  `MIC LIVE` and hold-to-talk transcribes (Chrome/Edge support Web Speech
  API; other browsers fall back to simulated waveform).
- Confirm TTS voice sounds right in Arabic vs English, and pick a
  preferred voice if the default is wrong.
- Set `BRAIN_URL` once component 1 (brain) is ready to flip to LIVE MODE;
  set `NEXT_PUBLIC_PHONE_LINKED=true` once component 5 (phone control)
  exists.
