# Voicebox's Tauri app — patterns for the v4 shell (Batch C2, item 167)

> **Voice side only.** This note is a study reference for the v4
> shell step (Batch: shell). Nothing here builds the shell.

Voicebox (github.com/jamiepine/voicebox, MIT) is a shipped Tauri +
local-AI app — the strongest proof that Ramalah's planned v4 Tauri
shell can work on Windows. Patterns worth copying when the shell is
built:

## Architecture: Tauri shell + Python sidecar

- **Tauri (Rust) binary** = the window, tray, updater. The frontend
  is React/TypeScript. Tiny binary, low RAM, no Electron.
- **FastAPI Python sidecar** = the heavy ML work (PyTorch,
  transformers, Whisper, TTS engines). It serves a real HTTP API on
  `127.0.0.1:17493` — any local process (including Ramalah's brain) can
  call it. The sidecar pattern matters: heavy ML dependencies are
  isolated from the desktop app, and the API is a real HTTP service.
- Ramalah already mirrors this shape: the Node brain + Python voice
  loop are separate processes talking over localhost.

## Tray + floating orb/pill

- **System tray**: the app lives in the tray; the main window is
  opened/closed from there. Ramalah's orb should do the same — tray
  icon = mute/unmute + open dashboard + quit.
- **Floating pill**: when Voicebox speaks (or dictates), a small
  on-screen pill shows the voice name + an elapsed timer for the
  whole duration, so the user always sees what is coming out of the
  machine. Ramalah's orb should show the same while TTS plays
  (speaking state + voice name + elapsed), and hide on silence.
- The backend broadcasts `speak-start` / `speak-end` events on
  `GET /events/speak` (SSE); the pill subscribes to that stream.
  Ramalah's equivalent: the voice loop's `TTS_PLAYING` flag exposed
  over the brain server / dashboard SSE.

## Updater

- Tauri's built-in updater plugin: the app checks a release feed,
  downloads the update, and installs on restart. The v4 shell
  should wire the same flow (Flux, scan #29, shows the updater +
  license-key gating wired together — pattern only, tiny repo).
- First release ships unsigned (Karim approved open-source/MIT, so
  the free SignPath signing applies from the second release).

## API-first design (why Ramalah can consume it)

- REST API + built-in MCP server on the same port (`/mcp`,
  Streamable HTTP, tool `voicebox_speak`). Any MCP-aware agent
  (Claude Code, Cursor, Cline) speaks in a cloned voice with one
  tool call; any script uses `POST /speak` / `POST /generate`.
- Per-client voice binding: the `X-Voicebox-Client-Id` header lets
  each client have its own default voice (Ramalah sends `zaky`).
  Voice resolution order: explicit arg → per-client binding →
  `capture_settings.default_playback_voice_id`.
- Full API surface is self-documenting at
  `http://127.0.0.1:17493/docs` (FastAPI Swagger) when Voicebox
  is running — check there before assuming an endpoint shape.

## What NOT to copy

- Voicebox is maintained by an AI agent crew ("Capy") — the
  process is interesting, the code is the reference, not the team.
- Do not bundle Voicebox's engines into Ramalah's EXE: call the
  sidecar (small) instead of bundling the engines (medium-big).
