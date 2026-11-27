# Ramalah UI ↔ Brain Protocol

Contract between the orb UI (component 2) and the brain backend (component 1).
Version 0.1.0. Transport 1 (HTTP) is implemented and used by the UI today;
transport 2 (WebSocket) is a documented hook point for later.

## Transport 1 — HTTP (implemented)

The UI calls its own route `POST /api/chat`. That route proxies to the brain
when `BRAIN_URL` is set, otherwise answers from the local mock.

**UI → Next.js route**

```http
POST /api/chat
Content-Type: application/json

{ "message": "what time is it?", "lang": "en" }
```

- `message`: string, max 2000 chars, required (empty → HTTP 400).
- `lang`: `"en"` or `"ar"` (Egyptian Arabic). Defaults to `"en"`.

**Brain endpoint** — the brain must accept the same body at `BRAIN_URL`
(e.g. `http://localhost:8000/chat`) and reply:

```json
{ "reply": "The time is ...", "state": "speaking" }
```

- `reply`: string — what Ramalah says (and reads aloud via TTS).
- `state` (optional): `"idle" | "listening" | "thinking" | "speaking"`.

**Next.js route → UI**

```json
{ "reply": "...", "mode": "live", "state": "speaking" }
```

- `mode`: `"live"` when the brain answered, `"demo"` when the mock did.
- If the brain is unreachable or returns non-2xx, the route falls back to
  the mock and returns `mode: "demo"` — the UI never pretends to be live.

## Transport 2 — WebSocket (hook point, not yet wired to the UI)

Default URL: `ws://localhost:3001`
Override in the browser build: `NEXT_PUBLIC_ZAKY_WS_URL`.
Client helper: `lib/zaky-client.js` (`connectZakyWs`, `wsSend`).

All messages are JSON with a `type` field:

```json
// UI -> brain
{ "type": "user_message", "message": "...", "lang": "en", "ts": 1730000000000 }
{ "type": "wake" }                       // wake-word detected / wake button
{ "type": "mute", "muted": true }

// brain -> UI
{ "type": "zaky_reply", "reply": "...", "lang": "en", "ts": 1730000001000 }
{ "type": "state", "state": "thinking" } // idle | listening | thinking | speaking
{ "type": "error", "error": "brain unavailable" }
```

Planned use: streaming replies (multiple `zaky_reply` chunks, last one
with `"done": true`) and push state changes (e.g. phone-call events from
component 5). Until the brain implements it, the UI uses HTTP only and
works fully in demo mode.

## UI state machine

```
idle -> listening (mic held / wake) -> thinking (message sent)
     -> speaking (reply received, TTS playing) -> idle
```

The orb colour follows this state: idle amber/blue, listening green,
thinking purple, speaking cyan.

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `BRAIN_URL` | _(unset → mock)_ | Brain HTTP chat endpoint, e.g. `http://localhost:8000/chat` |
| `NEXT_PUBLIC_ZAKY_WS_URL` | `ws://localhost:3001` | Brain WebSocket URL (future) |
| `NEXT_PUBLIC_PHONE_LINKED` | `false` | Phone-link status badge (component 5) |
